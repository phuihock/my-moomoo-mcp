"""MCP tool definitions for the mm-mcp server.

Each tool wraps a ``MoomooService`` method, normalises symbols where
appropriate, and returns a standardised JSON response ``{ok, data, error}``.
"""

from __future__ import annotations

import csv
import io
from typing import Annotated, Any, Literal

from mcp.types import CallToolResult, ResourceLink, TextContent
from pydantic import Field

from mm_mcp.config import Settings
from mm_mcp.moomoo_service import MoomooService
from mm_mcp.option_chain_store import put
from mm_mcp.symbols import normalize_symbol, normalize_symbols

# ── Enum type aliases ────────────────────────────────────────────
# These expose the valid string values in the JSON Schema so that
# LLMs see them as enum choices instead of free-form text fields.

KLineType = Literal[
    "K_1M",
    "K_3M",
    "K_5M",
    "K_10M",
    "K_15M",
    "K_30M",
    "K_60M",
    "K_120M",
    "K_180M",
    "K_240M",
    "K_DAY",
    "K_WEEK",
    "K_MON",
    "K_QUARTER",
    "K_YEAR",
]
RehabType = Literal["qfq", "hfq", "None"]
OptionTypeChoice = Literal["CALL", "PUT", "ALL"]
OptionCondTypeChoice = Literal["WITHIN", "OUTSIDE", "ALL"]
TrdEnvChoice = Literal["SIMULATE", "REAL"]
OrderTypeChoice = Literal[
    "NORMAL",
    "MARKET",
    "ABSOLUTE_LIMIT",
]
HVPeriodChoice = Literal["HV_30D", "HV_60D", "HV_90D", "HV_120D", "HV_365D"]

OptionalAccountId = Annotated[
    int | None,
    Field(description="Account ID returned by list_accounts. Omit to use the default account."),
]


def register_tools(mcp: Any, service: MoomooService, settings: Settings) -> None:  # noqa: C901  # 18 decorator blocks, zero branching logic
    """Register all 18 MCP tools on the provided FastMCP instance."""

    # ── status ──────────────────────────────────────────────────────

    @mcp.tool(name="status", description="Return server, transport, and Moomoo connection status.")
    def status() -> dict[str, Any]:
        return {
            "ok": True,
            "data": {
                "server_name": settings.server_name,
                "transport": settings.transport,
                "moomoo_host": service._host,
                "moomoo_port": service._port,
            },
            "error": None,
        }

    # ── Market data ─────────────────────────────────────────────────

    @mcp.tool(
        name="get_market_snapshot",
        description=(
            "Get a market-data snapshot (last price, open, high, low, volume, "
            "change rate, turnover, amplitude, etc.) for one or more symbols. "
            "Does not require data subscription. "
            "Responses grow linearly with symbol count — keep the list small "
            "to avoid large payloads. "
            "Items in data[] contain: code, name, last_price, open_price, "
            "high_price, low_price, volume, turnover. "
            "Use a code tool to filter/extract fields — the raw JSON "
            "is dense and will consume context quickly."
        ),
    )
    def get_market_snapshot(
        symbols: Annotated[
            list[str],
            Field(
                description=(
                    "Stock symbols to query. Each symbol adds a full "
                    "snapshot to the response — keep the list small "
                    "to manage response size."
                ),
            ),
        ],
    ) -> dict[str, Any]:
        try:
            result = normalize_symbols(symbols)
            if result.errors:
                return _error("INVALID_ARGUMENT", "; ".join(result.errors))
            return service.get_market_snapshot(result.codes)
        except Exception as exc:
            # Safety net for unexpected bugs (normalize_symbols never raises;
            # MoomooService._call catches all SDK exceptions internally).
            return _exception_response(exc)

    @mcp.tool(
        name="get_stock_quote",
        description=(
            "Get real-time quote data (bid, ask, last, volume, turnover) for "
            "one or more symbols. **Warning:** this endpoint requires prior "
            "subscription to Basic Data for the symbol — if it fails with a "
            "subscription error, use `get_market_snapshot` instead (no "
            "subscription needed, returns same `last_price`). "
            "Bulk queries can return large payloads — each symbol adds one "
            "object to the data array, so request only the symbols you need. "
            "Items in data[] contain: code, name, last_price, volume, turnover. "
            "Use a code tool to parse — don't ingest the full array directly."
        ),
    )
    def get_stock_quote(
        symbols: Annotated[
            list[str],
            Field(
                description=(
                    "Stock symbols to query. Each symbol adds a quote "
                    "object — request only the symbols you need."
                ),
            ),
        ],
    ) -> dict[str, Any]:
        try:
            result = normalize_symbols(symbols)
            if result.errors:
                return _error("INVALID_ARGUMENT", "; ".join(result.errors))
            return service.get_stock_quote(result.codes)
        except Exception as exc:
            # Safety net for unexpected bugs (normalize_symbols never raises;
            # MoomooService._call catches all SDK exceptions internally).
            return _exception_response(exc)

    @mcp.tool(
        name="get_order_book",
        description="Get the real-time order book (level 2 bid/ask depth) for a symbol. "
        "**Payload scales with depth:** default is 10 levels; use depth=5 for "
        "a lighter snapshot. Each level includes multiple bid/ask entries. "
        "Use a code tool to extract bid/ask arrays — the raw nested "
        "response is verbose for direct inspection.",
    )
    def get_order_book(
        symbol: Annotated[
            str,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ],
        depth: Annotated[
            int,
            Field(
                description="Number of price-level entries to return from the order book.",
                ge=1,
                le=100,
            ),
        ] = 10,
    ) -> dict[str, Any]:
        try:
            code = normalize_symbol(symbol)
            return service.get_order_book(code, depth)
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_historical_candles",
        description="Get historical candlestick (K-line) data for a symbol. "
        "**Payload can be large:** up to 5,000 candles. To reduce size: "
        "(a) use daily/weekly ktype instead of minute-level for long "
        "time ranges; (b) supply explicit start/end to bound the range; "
        "(c) set a conservative limit. Items in data[] contain: time_key, "
        "open, close, high, low, volume, turnover. "
        "Use a code tool to process candle arrays — iterating over "
        "thousands of rows in-context is inefficient.",
    )
    def get_historical_candles(
        symbol: Annotated[
            str,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ],
        ktype: Annotated[
            KLineType,
            Field(
                description=(
                    "Candlestick interval. Minute-level types (K_1M, "
                    "K_5M, etc.) produce many candles — prefer K_DAY "
                    "or K_WEEK for broad date ranges."
                ),
            ),
        ] = "K_DAY",
        start: Annotated[
            str | None,
            Field(
                description=(
                    "Date in YYYY-MM-DD format. Use with `end` to constrain the date range "
                    "and limit the response size."
                ),
                min_length=1,
            ),
        ] = None,
        end: Annotated[
            str | None,
            Field(
                description=(
                    "Date in YYYY-MM-DD format. Use with `start` to constrain the date range "
                    "and limit the response size."
                ),
                min_length=1,
            ),
        ] = None,
        limit: Annotated[
            int | None,
            Field(
                description=(
                    "Maximum number of candlesticks to return. Set a conservative value to "
                    "keep the response manageable — the tool can return up to 5,000 candles."
                ),
                ge=1,
                le=5000,
            ),
        ] = None,
        adjusted: RehabType | None = None,
    ) -> dict[str, Any]:
        try:
            code = normalize_symbol(symbol)
            return service.get_historical_candles(
                symbol=code,
                ktype=ktype,
                start=start,
                end=end,
                limit=limit,
                adjusted=adjusted,
            )
        except Exception as exc:
            return _exception_response(exc)

    # ── Options ─────────────────────────────────────────────────────

    @mcp.tool(
        name="get_option_expirations",
        description="Get all available expiration dates for option chains on an underlying symbol. "
        "Returns a list of dates — typically fewer than 20 entries.",
    )
    def get_option_expirations(
        underlying: Annotated[
            str,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ],
    ) -> dict[str, Any]:
        try:
            code = normalize_symbol(underlying)
            return service.get_option_expirations(code)
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_option_chain",
        description="Get the option chain for an underlying symbol. "
        "**Warning:** requesting 'ALL' option types can return hundreds of contracts "
        "easily exceeding 50,000+ tokens. "
        "Always filter: (a) prefer 'CALL' or 'PUT' over 'ALL' for option_type; "
        "(b) filter by moneyness ('WITHIN' for ITM, 'OUTSIDE' for OTM); "
        "(c) restrict via start/end expiration dates; "
        "(d) use the filters dict to prune by Greeks/OI/vol thresholds "
        "(e.g. delta_min, delta_max, open_interest_min). "
        "Items in data[] contain: code, name, option_type, strike_price, "
        "strike_time, stock_owner, lot_size, stock_type, "
        "expiration_cycle, option_standard_type. "
        "Use a code tool to filter/sort the contracts — don't inspect "
        "the full chain in context.",
    )
    def get_option_chain(
        underlying: Annotated[
            str,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ],
        start: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
        end: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
        option_type: OptionTypeChoice | None = None,
        option_cond_type: OptionCondTypeChoice | None = None,
        filters: Annotated[
            dict | None,
            Field(
                description=(
                    "Optional filter dict with per-field min/max on: "
                    "implied_volatility, delta, gamma, vega, theta, rho, "
                    "open_interest, vol."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        try:
            code = normalize_symbol(underlying)
            return service.get_option_chain(
                underlying=code,
                start=start,
                end=end,
                option_type=option_type,
                option_cond_type=option_cond_type,
                data_filter=filters,
            )
        except Exception as exc:
            return _exception_response(exc)

    # ── Option chain POC (CSV store + resource-link) ──────────────

    @mcp.tool(
        name="get_option_chain_poc",
        description="POC: Get option chain and store results as CSV. "
        "Returns a resource link to retrieve CSV data. "
        "Same parameters as get_option_chain, but stores results "
        "in an in-memory store for retrieval via the resource link. "
        "Items in data[] contain: code, name, option_type, strike_price, "
        "strike_time, stock_owner, lot_size, stock_type, "
        "expiration_cycle, option_standard_type.",
    )
    def get_option_chain_poc(
        underlying: Annotated[
            str,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ],
        start: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
        end: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
        option_type: OptionTypeChoice | None = None,
        option_cond_type: OptionCondTypeChoice | None = None,
        filters: Annotated[
            dict | None,
            Field(
                description=(
                    "Optional filter dict with per-field min/max on: "
                    "implied_volatility, delta, gamma, vega, theta, rho, "
                    "open_interest, vol."
                )
            ),
        ] = None,
    ) -> CallToolResult:
        try:
            code = normalize_symbol(underlying)
            raw = service.get_option_chain(
                underlying=code,
                start=start,
                end=end,
                option_type=option_type,
                option_cond_type=option_cond_type,
                data_filter=filters,
            )
        except Exception as exc:
            return _poc_error_result(exc)

        if not raw.get("ok"):
            err = raw.get("error", {})
            structured = {
                "ok": False,
                "data": None,
                "error": {
                    "code": err.get("code", "UNKNOWN"),
                    "message": err.get("message", str(raw)),
                },
                "isError": True,
            }
            return CallToolResult(
                content=[TextContent(type="text", text="Option chain request failed.")],
                structuredContent=structured,
                isError=True,
            )

        rows = raw.get("data", [])
        metadata = put(
            rows=rows,
            underlying=code,
            option_type=option_type,
            option_cond_type=option_cond_type,
        )

        summary = (
            f"Stored {metadata['row_count']} option chain rows for {code} "
            f"as CSV (result_id={metadata['result_id']}). "
            f"Expires at {metadata['expires_at']:.0f}."
        )
        csv_text = _build_csv_text(rows)
        byte_count = len(csv_text.encode("utf-8"))

        structured = {
            "ok": True,
            "data": {
                "resource_uri": metadata["resource_uri"],
                "format": metadata["format"],
                "row_count": metadata["row_count"],
                "columns": metadata["columns"],
                "expires_at": metadata["expires_at"],
                "underlying": metadata["underlying"],
                "option_type": metadata["option_type"],
                "option_cond_type": metadata["option_cond_type"],
            },
            "error": None,
            "isError": False,
        }

        return CallToolResult(
            content=[
                TextContent(type="text", text=summary),
                ResourceLink(
                    type="resource_link",
                    uri=f"mm://option-chain/{metadata['result_id']}",
                    name="option_chain_result",
                    title="Option chain result",
                    mimeType="text/csv",
                    size=byte_count,
                ),
            ],
            structuredContent=structured,
            isError=False,
        )

    @mcp.tool(
        name="get_option_volatility",
        description="Get implied and historical volatility data for an option contract code. "
        "Returns time-series data — length depends on the option's listing duration. "
        "Pass hv_time_period (e.g. 'HV_30D') to limit the historical vol window. "
        "Items in data[] contain: timestamp, timestamp_str, implied_volatility, "
        "history_volatility, volatility_premium, average_impvol, impvol_status, analysis. "
        "Use a code tool to extract time-series arrays — the raw "
        "response is best parsed programmatically.",
    )
    def get_option_volatility(
        option_code: Annotated[
            str, Field(description="Option contract code (e.g., US.AAPL250618C00220000).")
        ],
        query_time_period: str | None = None,
        hv_time_period: Annotated[
            HVPeriodChoice | None,
            Field(
                description=(
                    "Historical volatility period, e.g. 'HV_30D'. Shorter periods return fewer "
                    "time-series data points, reducing the response size."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        try:
            return service.get_option_volatility(
                option_code=option_code,
                query_time_period=query_time_period,
                hv_time_period=hv_time_period,
            )
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_option_exercise_probability",
        description="Get the exercise probability for an option contract code.",
    )
    def get_option_exercise_probability(
        option_code: Annotated[
            str, Field(description="Option contract code (e.g., US.AAPL250618C00220000).")
        ],
    ) -> dict[str, Any]:
        try:
            return service.get_option_exercise_probability(option_code)
        except Exception as exc:
            return _exception_response(exc)

    # ── Account / Orders ────────────────────────────────────────────

    @mcp.tool(
        name="list_accounts",
        description="List all trading accounts available through the Moomoo OpenD connection.",
    )
    def list_accounts() -> dict[str, Any]:
        try:
            return service.list_accounts()
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_account_info",
        description="Get account financial information (cash, market value, buying power, etc.). "
        "trd_env: 'SIMULATE' (paper) or 'REAL'.",
    )
    def get_account_info(
        trd_env: TrdEnvChoice = "SIMULATE", acc_id: OptionalAccountId = None
    ) -> dict[str, Any]:
        try:
            return service.get_account_info(trd_env=trd_env, acc_id=acc_id)
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_positions",
        description="Get current positions / holdings for a trading account. "
        "May return many items for active accounts. To narrow: (a) filter by a specific symbol; "
        "(b) use trd_env='SIMULATE' first to preview. "
        "Each item in data[] contains: code, stock_name, qty, "
        "can_sell_qty, market_val, cost_price, cost_price_valid, "
        "pl_ratio, pl_val, today_buy_qty. "
        "Use a code tool to extract/summarise positions — the array "
        "can be long for active accounts.",
    )
    def get_positions(
        trd_env: TrdEnvChoice = "SIMULATE",
        acc_id: OptionalAccountId = None,
        symbol: Annotated[
            str | None,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ] = None,
    ) -> dict[str, Any]:
        try:
            return service.get_positions(trd_env=trd_env, acc_id=acc_id, symbol=symbol)
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_open_orders",
        description="Get open/pending orders for a trading account. "
        "For high-frequency accounts, this may return many entries. "
        "Narrow by: (a) filtering by symbol; (b) using trd_env='SIMULATE' "
        "first. Items in data[] contain: order_id, code, stock_name, "
        "dealt_qty, qty, order_status, order_type, price, create_time, "
        "updated_time, trd_side. "
        "Use a code tool to filter/review orders — parsing the full "
        "array manually is error-prone and consumes context.",
    )
    def get_open_orders(
        trd_env: TrdEnvChoice = "SIMULATE",
        acc_id: OptionalAccountId = None,
        symbol: Annotated[
            str | None,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ] = None,
    ) -> dict[str, Any]:
        try:
            return service.get_open_orders(trd_env=trd_env, acc_id=acc_id, symbol=symbol)
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_order_fills",
        description="Get today's executed fills/deals for a trading account. "
        "For active trading days the list can be long. Narrow by: (a) filtering by symbol; "
        "(b) using trd_env='SIMULATE' first. "
        "Each item in data[] contains fields like: deal_id, order_id, code, stock_name, qty, "
        "price, create_time, trd_side, status. "
        "Use a code tool to process the fills — the raw array "
        "can be verbose when many trades occur.",
    )
    def get_order_fills(
        trd_env: TrdEnvChoice = "SIMULATE",
        acc_id: OptionalAccountId = None,
        symbol: Annotated[
            str | None,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ] = None,
    ) -> dict[str, Any]:
        try:
            return service.get_order_fills(trd_env=trd_env, acc_id=acc_id, symbol=symbol)
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_historical_orders",
        description="Get historical order list for a trading account within a date range. "
        "Wide date ranges can return hundreds of orders. To narrow: (a) keep the date window tight "
        "(e.g. a single week); (b) filter by symbol; (c) use trd_env='SIMULATE' first. "
        "Each item in data[] contains fields like: order_id, code, stock_name, dealt_qty, qty, "
        "order_status, order_type, price, create_time, updated_time, trd_side. "
        "Use a code tool to filter/aggregate — don't pull the full "
        "list into context.",
    )
    def get_historical_orders(
        trd_env: TrdEnvChoice = "SIMULATE",
        acc_id: OptionalAccountId = None,
        symbol: Annotated[
            str | None,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ] = None,
        start: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
        end: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
    ) -> dict[str, Any]:
        try:
            return service.get_historical_orders(
                trd_env=trd_env, acc_id=acc_id, symbol=symbol, start=start, end=end
            )
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_historical_fills",
        description=(
            "Get historical executed fills/deals for a trading account within a date range. "
            "Wide date ranges can return many fills. To narrow: (a) keep the date window tight "
            "(e.g. a single week); (b) filter by symbol; (c) use trd_env='SIMULATE' first. "
            "Each item in data[] contains fields like: deal_id, order_id, code, stock_name, qty, "
            "price, create_time, trd_side, status. "
            "Use a code tool to summarise fills — the raw list is too "
            "large to inspect directly in context."
        ),
    )
    def get_historical_fills(
        trd_env: TrdEnvChoice = "SIMULATE",
        acc_id: OptionalAccountId = None,
        symbol: Annotated[
            str | None,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ] = None,
        start: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
        end: Annotated[
            str | None, Field(description="Date in YYYY-MM-DD format.", min_length=1)
        ] = None,
    ) -> dict[str, Any]:
        try:
            return service.get_historical_fills(
                trd_env=trd_env, acc_id=acc_id, symbol=symbol, start=start, end=end
            )
        except Exception as exc:
            return _exception_response(exc)

    @mcp.tool(
        name="get_buying_power",
        description="Get maximum tradable quantity (buying power check) for a symbol/price. "
        "order_type: 'NORMAL' (limit), 'MARKET', or 'ABSOLUTE_LIMIT'. "
        "trd_env: 'SIMULATE' or 'REAL'.",
    )
    def get_buying_power(
        symbol: Annotated[
            str,
            Field(description="Stock symbol (e.g., AAPL) or market-prefixed code (e.g., US.AAPL)."),
        ],
        price: Annotated[
            float, Field(description="Price per share to use for buying-power calculation.", gt=0)
        ],
        order_type: OrderTypeChoice = "NORMAL",
        trd_env: TrdEnvChoice = "SIMULATE",
        acc_id: OptionalAccountId = None,
    ) -> dict[str, Any]:
        try:
            code = normalize_symbol(symbol)
            return service.get_buying_power(
                symbol=code,
                price=price,
                order_type=order_type,
                trd_env=trd_env,
                acc_id=acc_id,
            )
        except Exception as exc:
            return _exception_response(exc)


# ── Response helpers ────────────────────────────────────────────────


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "data": None, "error": {"code": code, "message": message}}


def _exception_response(exc: Exception) -> dict[str, Any]:
    msg_lower = str(exc).lower()
    if "connect" in msg_lower or "refused" in msg_lower or "unreachable" in msg_lower:
        error_code = "MOOMOO_OPEND_UNREACHABLE"
    elif isinstance(exc, ValueError):
        error_code = "INVALID_ARGUMENT"
    else:
        error_code = "MOOMOO_REQUEST_FAILED"
    return {"ok": False, "data": None, "error": {"code": error_code, "message": str(exc)}}


# ── POC helpers ─────────────────────────────────────────────────────


def _build_csv_text(rows: list[dict[str, Any]]) -> str:
    """Convert a list of dicts to CSV text."""
    if not rows:
        return ""
    fieldnames = list(rows[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def _poc_error_result(exc: Exception) -> CallToolResult:
    """Build an error CallToolResult from an exception."""
    msg_lower = str(exc).lower()
    if "connect" in msg_lower or "refused" in msg_lower or "unreachable" in msg_lower:
        error_code = "MOOMOO_OPEND_UNREACHABLE"
    elif isinstance(exc, ValueError):
        error_code = "INVALID_ARGUMENT"
    else:
        error_code = "MOOMOO_REQUEST_FAILED"
    structured = {
        "ok": False,
        "data": None,
        "error": {"code": error_code, "message": str(exc)},
        "isError": True,
    }
    return CallToolResult(
        content=[TextContent(type="text", text=str(exc))],
        structuredContent=structured,
        isError=True,
    )
