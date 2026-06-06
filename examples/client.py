"""Client examples for the mm-mcp Moomoo MCP server.

This module demonstrates how to connect to the mm-mcp server and call
tools with effective filtering to keep payloads manageable.

Usage:
    python -m examples.client
"""
from __future__ import annotations

import json

# ---------------------------------------------------------------------------
# Connecting to the server
# ---------------------------------------------------------------------------
# You can connect over stdio (subprocess) or SSE (HTTP).
#
# stdio is simpler for local use — the MCP Python SDK provides a helper:
#
#     async with stdio_client(server_process) as (read, write):
#         async with ClientSession(read, write) as session:
#             ...
#
# SSE requires an HTTP endpoint:
#
#     async with sse_client(url="http://127.0.0.1:8080/sse") as (read, write):
#         async with ClientSession(read, write) as session:
#             ...
#
# The examples below use a mock request/response pattern for illustration.

# ═══════════════════════════════════════════════════════════════════════════
# Example 1: get_market_snapshot  —  batch multiple symbols in one call
# ═══════════════════════════════════════════════════════════════════════════
#
# Keep the list small to avoid large payloads.
# The response grows linearly with symbol count.

MARKET_SNAPSHOT_EXAMPLE = {
    "name": "get_market_snapshot",
    "arguments": {
        # Each symbol adds one snapshot object to the response.
        "symbols": ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA"],
    },
}

# After receiving the response, extract only the fields you need with Python:

_PARSING_EXAMPLE_SNAPSHOT = """
# Raw response is data[]. Pick the fields you care about:
snapshots = result["data"]
for s in snapshots:
    print(
        s.get("code"),
        s.get("last_price"),
        s.get("change_rate"),
    )
"""

# ═══════════════════════════════════════════════════════════════════════════
# Example 2: get_stock_quote  —  same batching advice, one object per symbol
# ═══════════════════════════════════════════════════════════════════════════

STOCK_QUOTE_EXAMPLE = {
    "name": "get_stock_quote",
    "arguments": {
        "symbols": ["AAPL"],  # Request only symbols you actively need
    },
}

# ═══════════════════════════════════════════════════════════════════════════
# Example 3: get_order_book  —  control depth (default 10, max useful ~20)
# ═══════════════════════════════════════════════════════════════════════════

ORDER_BOOK_EXAMPLE = {
    "name": "get_order_book",
    "arguments": {
        "symbol": "AAPL",
        "depth": 5,  # Fewer levels = smaller response; 5 is often enough
    },
}

# ═══════════════════════════════════════════════════════════════════════════
# Example 4: get_historical_candles  —  use ktype + limit + date range
# ═══════════════════════════════════════════════════════════════════════════
# The biggest lever is ktype — daily bars over a year are ~250 rows,
# while 1-minute bars over the same period would be ~78,000 rows.

HISTORICAL_CANDLES_EXAMPLE_DAILY = {
    "name": "get_historical_candles",
    "arguments": {
        "symbol": "AAPL",
        "ktype": "K_DAY",  # Daily bars — compact
        "start": "2026-01-01",  # Bound the range explicitly
        "end": "2026-03-31",
        "limit": 100,  # Cap rows returned
        "adjusted": "qfq",  # Forward-adjusted (default)
    },
}

# For intraday analysis, keep the date range narrow:
HISTORICAL_CANDLES_EXAMPLE_INTRADAY = {
    "name": "get_historical_candles",
    "arguments": {
        "symbol": "AAPL",
        "ktype": "K_5M",  # 5-minute bars
        "start": "2026-06-05",  # Single day only
        "end": "2026-06-05",
        "limit": 200,
    },
}

# Parse efficiently — extract only what you need:
_PARSING_EXAMPLE_CANDLES = """
candles = result["data"]
closes = [c["close"] for c in candles]       # just closing prices
highs = [c["high"] for c in candles]          # just highs
# Or use pandas for bulk analysis:
import pandas as pd
df = pd.DataFrame(candles)
print(df.describe())
"""

# ═══════════════════════════════════════════════════════════════════════════
# Example 5: get_option_chain  —  filter by type, moneyness, expiration, Greeks
# ═══════════════════════════════════════════════════════════════════════════
# Option chains can be very large. Always narrow with at least one filter.

OPTION_CHAIN_EXAMPLE_NARROW = {
    "name": "get_option_chain",
    "arguments": {
        "underlying": "AAPL",
        "option_type": "CALL",  # Skip puts
        "option_cond_type": "WITHIN",  # ITM only (or OUTSIDE for OTM)
        "start": "2026-06-12",  # Single expiration date
        "end": "2026-06-12",
        "filters": {
            "delta_min": 0.3,
            "delta_max": 0.7,
            "open_interest_min": 100,  # Only liquid contracts
        },
    },
}

# Step 1 — find available expiration dates:
OPTION_EXPIRATIONS_EXAMPLE = {
    "name": "get_option_expirations",
    "arguments": {
        "underlying": "AAPL",
    },
}

# Step 2 — pick the closest expiry and get a narrow chain:
# (Combine the results manually)
_PARSING_EXAMPLE_OPTIONS = """
# After getting the chain, extract only useful columns:
contracts = result["data"]
for c in contracts:
    print(
        c.get("code"),
        c.get("strike_price"),
        c.get("implied_volatility"),
        c.get("delta"),
    )
"""

# ═══════════════════════════════════════════════════════════════════════════
# Example 6: get_option_volatility  —  use hv_time_period to limit data
# ═══════════════════════════════════════════════════════════════════════════

OPTION_VOLATILITY_EXAMPLE = {
    "name": "get_option_volatility",
    "arguments": {
        "option_code": "US.AAPL250618C00220000",
        "query_time_period": "30D",  # Shorter period = less data
        "hv_time_period": "HV_30D",  # Single HV period
    },
}

# ═══════════════════════════════════════════════════════════════════════════
# Example 7: Account tools  —  scope by trd_env, acc_id, and symbol
# ═══════════════════════════════════════════════════════════════════════════
# Use trd_env='SIMULATE' first to explore, then switch to 'REAL' when ready.

GET_POSITIONS_EXAMPLE = {
    "name": "get_positions",
    "arguments": {
        "trd_env": "SIMULATE",  # Paper-trading first
        "symbol": "AAPL",  # Filter to one symbol when possible
    },
}

GET_OPEN_ORDERS_EXAMPLE = {
    "name": "get_open_orders",
    "arguments": {
        "trd_env": "SIMULATE",
        "acc_id": None,  # Omit to use default account
        "symbol": "AAPL",  # Narrow by symbol
    },
}

# For historical queries, always set start/end:
GET_HISTORICAL_ORDERS_EXAMPLE = {
    "name": "get_historical_orders",
    "arguments": {
        "trd_env": "SIMULATE",
        "start": "2026-05-01",  # Required — bound the range
        "end": "2026-06-01",
        "symbol": "AAPL",  # Optional filter
    },
}

# ═══════════════════════════════════════════════════════════════════════════
# Example 8: get_buying_power  —  pre-trade check
# ═══════════════════════════════════════════════════════════════════════════

BUYING_POWER_EXAMPLE = {
    "name": "get_buying_power",
    "arguments": {
        "symbol": "AAPL",
        "price": 180.0,
        "order_type": "NORMAL",
        "trd_env": "SIMULATE",
    },
}


# ═══════════════════════════════════════════════════════════════════════════
# Applying filters programmatically
# ═══════════════════════════════════════════════════════════════════════════
# When you don't know the exact parameters upfront, build them incrementally:


def build_candle_request(
    symbol: str,
    *,
    days: int = 30,
    ktype: str = "K_DAY",
) -> dict:
    """Build a conservative candle request from a human-friendly spec."""
    from datetime import datetime, timedelta

    end = datetime.now()
    start = end - timedelta(days=days)
    return {
        "name": "get_historical_candles",
        "arguments": {
            "symbol": symbol,
            "ktype": ktype,
            "start": start.strftime("%Y-%m-%d"),
            "end": end.strftime("%Y-%m-%d"),
            "limit": 500,
        },
    }


def build_narrow_option_request(
    underlying: str,
    *,
    call_or_put: str = "CALL",
    min_delta: float = 0.3,
    max_delta: float = 0.7,
) -> dict:
    """Build a narrow option chain request for near-the-money contracts."""
    return {
        "name": "get_option_chain",
        "arguments": {
            "underlying": underlying,
            "option_type": call_or_put,
            "option_cond_type": "WITHIN",
            "filters": {
                "delta_min": min_delta,
                "delta_max": max_delta,
            },
        },
    }


# ═══════════════════════════════════════════════════════════════════════════
# CLI demo (self-contained, no live server needed)
# ═══════════════════════════════════════════════════════════════════════════


def _show(example: dict) -> None:
    """Pretty-print a tool call example."""
    print(f"  {example['name']}({json.dumps(example['arguments'], indent=4)})")
    print()


def main() -> None:
    examples = {
        "1. snapshot": MARKET_SNAPSHOT_EXAMPLE,
        "2. quote": STOCK_QUOTE_EXAMPLE,
        "3. order_book": ORDER_BOOK_EXAMPLE,
        "4a. candles_daily": HISTORICAL_CANDLES_EXAMPLE_DAILY,
        "4b. candles_intraday": HISTORICAL_CANDLES_EXAMPLE_INTRADAY,
        "5a. option_expirations": OPTION_EXPIRATIONS_EXAMPLE,
        "5b. option_chain": OPTION_CHAIN_EXAMPLE_NARROW,
        "6. option_volatility": OPTION_VOLATILITY_EXAMPLE,
        "7a. positions": GET_POSITIONS_EXAMPLE,
        "7b. open_orders": GET_OPEN_ORDERS_EXAMPLE,
        "7c. historical_orders": GET_HISTORICAL_ORDERS_EXAMPLE,
        "8. buying_power": BUYING_POWER_EXAMPLE,
    }

    print("mm-mcp Client Examples\n")
    print("Each example shows a well-scoped tool call. "
          "Use the narrowing parameters to keep payloads manageable.\n")

    for name, example in examples.items():
        print(f"── {name} ──")
        _show(example)


if __name__ == "__main__":
    main()
