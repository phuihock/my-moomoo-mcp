"""Tests for tools.py — all 17 MCP tools, response contract, symbol normalisation."""

from __future__ import annotations

import asyncio

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from mm_mcp.config import Settings
from mm_mcp.serialization import dataframe_to_records, sdk_response_to_json
from mm_mcp.server import create_server
from mm_mcp.symbols import normalize_symbol, normalize_symbols

# ════════════════════════════════════════════════════════════════════
# Symbol normalisation
# ════════════════════════════════════════════════════════════════════


class TestNormalizeSymbol:
    def test_plain_symbol_gets_us_prefix(self) -> None:
        assert normalize_symbol("AAPL") == "US.AAPL"

    def test_lowercase_plain(self) -> None:
        assert normalize_symbol("aapl") == "US.AAPL"

    def test_already_us_code_preserved(self) -> None:
        assert normalize_symbol("US.AAPL") == "US.AAPL"

    def test_lowercase_us_code(self) -> None:
        assert normalize_symbol("us.aapl") == "US.AAPL"

    def test_hk_code_raises(self) -> None:
        with pytest.raises(ValueError, match="Unsupported market"):
            normalize_symbol("HK.0001")

    def test_empty_symbol_raises(self) -> None:
        with pytest.raises(ValueError, match="empty"):
            normalize_symbol("  ")


class TestNormalizeSymbols:
    def test_all_valid(self) -> None:
        result = normalize_symbols(["AAPL", "US.MSFT"])
        assert result.codes == ["US.AAPL", "US.MSFT"]
        assert result.errors == []

    def test_mixed_valid_and_invalid(self) -> None:
        result = normalize_symbols(["AAPL", "HK.0001"])
        assert result.codes == ["US.AAPL"]
        assert len(result.errors) == 1
        assert "Unsupported market" in result.errors[0]


# ════════════════════════════════════════════════════════════════════
# Serialization
# ════════════════════════════════════════════════════════════════════


class TestDataFrameToRecords:
    def test_empty_dataframe(self) -> None:
        import pandas as pd

        df = pd.DataFrame()
        assert dataframe_to_records(df) == []

    def test_none_input(self) -> None:
        assert dataframe_to_records(None) == []

    def test_basic_records(self) -> None:
        import pandas as pd

        df = pd.DataFrame({"code": ["US.AAPL"], "price": [150.0]})
        records = dataframe_to_records(df)
        assert records == [{"code": "US.AAPL", "price": 150.0}]

    def test_na_values_become_none(self) -> None:
        import pandas as pd

        df = pd.DataFrame({"code": ["US.AAPL"], "price": [float("nan")]})
        records = dataframe_to_records(df)
        assert records == [{"code": "US.AAPL", "price": None}]


class TestSdkResponseToJson:
    def test_success_with_dataframe(self) -> None:
        import pandas as pd

        df = pd.DataFrame({"code": ["US.AAPL"]})

        result = sdk_response_to_json((0, df))
        assert result["ok"] is True
        assert result["data"] == [{"code": "US.AAPL"}]
        assert result["error"] is None

    def test_success_with_scalar(self) -> None:
        result = sdk_response_to_json((0, "hello"))
        assert result["ok"] is True
        assert result["data"] == "hello"

    def test_error_response(self) -> None:
        result = sdk_response_to_json((-1, "connection refused"))
        assert result["ok"] is False
        assert result["data"] is None
        assert result["error"]["code"] == "MOOMOO_OPEND_UNREACHABLE"

    def test_error_with_unknown_message(self) -> None:
        result = sdk_response_to_json((-1, "some weird error"))
        assert result["ok"] is False
        assert result["error"]["code"] == "MOOMOO_REQUEST_FAILED"


# ════════════════════════════════════════════════════════════════════
# Tool registration & basic invocation
# ════════════════════════════════════════════════════════════════════


class FakeMoomooService:
    """A mock MoomooService that returns canned responses."""

    def __init__(self) -> None:
        self.opened = False
        self.closed = False
        self._host = "127.0.0.1"
        self._port = 11111

    async def __aenter__(self):
        self.opened = True
        return self

    async def __aexit__(self, *args):
        self.closed = True

    def _make_ok(self, data):
        return {"ok": True, "data": data, "error": None}

    def _make_err(self, code, msg):
        return {"ok": False, "data": None, "error": {"code": code, "message": msg}}

    def get_market_snapshot(self, symbols):
        return self._make_ok([{"code": symbols[0], "last_price": 150.0}])

    def get_stock_quote(self, symbols):
        return self._make_ok([{"code": symbols[0], "bid": 149.9, "ask": 150.1}])

    def get_order_book(self, symbol, depth=10):
        return self._make_ok({"symbol": symbol, "bids": [], "asks": []})

    def get_historical_candles(self, symbol, **kwargs):
        return self._make_ok([{"code": symbol, "time": "2024-01-01", "close": 150.0}])

    def get_option_expirations(self, underlying):
        return self._make_ok([{"strike_time": "2024-06-21"}])

    def get_option_chain(self, underlying, **kwargs):
        return self._make_ok([{"code": f"{underlying}C123", "option_type": "CALL"}])

    def get_option_volatility(self, option_code, **kwargs):
        return self._make_ok({"code": option_code, "iv": 0.25})

    def get_option_exercise_probability(self, option_code):
        return self._make_ok({"code": option_code, "probability": 0.45})

    def list_accounts(self):
        return self._make_ok([{"acc_id": 123, "name": "Paper"}])

    def get_account_info(self, trd_env="SIMULATE", acc_id=None):
        return self._make_ok({"total_assets": 100000.0})

    def get_positions(self, trd_env="SIMULATE", acc_id=None, symbol=None):
        return self._make_ok([{"code": "US.AAPL", "qty": 100}])

    def get_open_orders(self, trd_env="SIMULATE", acc_id=None, symbol=None):
        return self._make_ok([{"order_id": "123", "status": "SUBMITTED"}])

    def get_order_fills(self, trd_env="SIMULATE", acc_id=None, symbol=None):
        return self._make_ok([{"deal_id": "456", "qty": 10}])

    def get_historical_orders(
        self, trd_env="SIMULATE", acc_id=None, symbol=None, start=None, end=None
    ):
        return self._make_ok([{"order_id": "789", "status": "FILLED"}])

    def get_historical_fills(
        self, trd_env="SIMULATE", acc_id=None, symbol=None, start=None, end=None
    ):
        return self._make_ok([{"deal_id": "012", "qty": 5}])

    def get_buying_power(self, symbol, price, order_type="NORMAL", trd_env="SIMULATE", acc_id=None):
        return self._make_ok({"max_qty": 100, "max_share": 100})


@pytest.fixture
def fake_service():
    return FakeMoomooService()


@pytest.fixture
def server(fake_service):
    settings = Settings(
        server_name="test",
        transport="stdio",
        log_level="INFO",
    )
    return create_server(settings=settings, service=fake_service)


# 18 tools total: status + 17 market-data/account/POC tools
EXPECTED_TOOL_COUNT = 18

TOOL_NAMES = [
    "status",
    "get_market_snapshot",
    "get_stock_quote",
    "get_order_book",
    "get_historical_candles",
    "get_option_expirations",
    "get_option_chain",
    "get_option_chain_poc",
    "get_option_volatility",
    "get_option_exercise_probability",
    "list_accounts",
    "get_account_info",
    "get_positions",
    "get_open_orders",
    "get_order_fills",
    "get_historical_orders",
    "get_historical_fills",
    "get_buying_power",
]


class TestToolsRegistration:
    def test_all_tools_registered(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        names = [t.name for t in tools]
        for name in TOOL_NAMES:
            assert name in names, f"Missing tool: {name}"
        assert len(names) == EXPECTED_TOOL_COUNT

    def test_each_tool_has_description(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        for tool in tools:
            assert tool.description, f"Tool {tool.name} has no description"


class TestToolCalls:
    def test_status_returns_ok(self, server) -> None:
        result = asyncio.run(server.call_tool("status", {}))
        content = result[0][0].text if hasattr(result[0][0], "text") else str(result[0])
        import json

        payload = json.loads(content)
        assert payload["ok"] is True
        assert payload["data"]["server_name"] == "test"
        assert payload["data"]["transport"] == "stdio"
        assert payload["data"]["moomoo_host"] == "127.0.0.1"
        assert payload["data"]["moomoo_port"] == 11111

    def test_get_market_snapshot_success(self, server) -> None:
        payload = _call_tool(server, "get_market_snapshot", {"symbols": ["AAPL"]})
        assert payload["ok"] is True
        assert payload["data"][0]["code"] == "US.AAPL"

    def test_get_market_snapshot_invalid_symbol(self, server) -> None:
        payload = _call_tool(server, "get_market_snapshot", {"symbols": ["HK.0001"]})
        assert payload["ok"] is False
        assert payload["error"]["code"] == "INVALID_ARGUMENT"

    def test_get_stock_quote_success(self, server) -> None:
        payload = _call_tool(server, "get_stock_quote", {"symbols": ["MSFT"]})
        assert payload["ok"] is True

    def test_get_order_book_success(self, server) -> None:
        payload = _call_tool(server, "get_order_book", {"symbol": "AAPL"})
        assert payload["ok"] is True

    def test_get_historical_candles_success(self, server) -> None:
        payload = _call_tool(
            server, "get_historical_candles", {"symbol": "AAPL", "ktype": "K_DAY"}
        )
        assert payload["ok"] is True

    def test_get_option_expirations_success(self, server) -> None:
        payload = _call_tool(server, "get_option_expirations", {"underlying": "AAPL"})
        assert payload["ok"] is True

    def test_get_option_chain_success(self, server) -> None:
        payload = _call_tool(
            server, "get_option_chain", {"underlying": "AAPL", "option_type": "CALL"}
        )
        assert payload["ok"] is True

    def test_get_option_volatility_success(self, server) -> None:
        payload = _call_tool(
            server, "get_option_volatility", {"option_code": "US.AAPL240621C150000"}
        )
        assert payload["ok"] is True

    def test_get_option_exercise_probability_success(self, server) -> None:
        payload = _call_tool(
            server, "get_option_exercise_probability", {"option_code": "US.AAPL240621C150000"}
        )
        assert payload["ok"] is True

    def test_list_accounts_success(self, server) -> None:
        payload = _call_tool(server, "list_accounts", {})
        assert payload["ok"] is True

    def test_get_account_info_success(self, server) -> None:
        payload = _call_tool(server, "get_account_info", {"trd_env": "SIMULATE"})
        assert payload["ok"] is True

    def test_get_positions_success(self, server) -> None:
        payload = _call_tool(server, "get_positions", {"trd_env": "SIMULATE"})
        assert payload["ok"] is True

    def test_get_open_orders_success(self, server) -> None:
        payload = _call_tool(server, "get_open_orders", {"trd_env": "SIMULATE"})
        assert payload["ok"] is True

    def test_get_order_fills_success(self, server) -> None:
        payload = _call_tool(server, "get_order_fills", {"trd_env": "SIMULATE"})
        assert payload["ok"] is True

    def test_get_historical_orders_success(self, server) -> None:
        payload = _call_tool(
            server, "get_historical_orders", {"trd_env": "SIMULATE", "start": "2024-01-01"}
        )
        assert payload["ok"] is True

    def test_get_historical_fills_success(self, server) -> None:
        payload = _call_tool(
            server, "get_historical_fills", {"trd_env": "SIMULATE", "start": "2024-01-01"}
        )
        assert payload["ok"] is True

    def test_get_buying_power_success(self, server) -> None:
        payload = _call_tool(
            server, "get_buying_power", {"symbol": "AAPL", "price": 150.0}
        )
        assert payload["ok"] is True

    def test_get_buying_power_invalid_symbol(self, server) -> None:
        payload = _call_tool(
            server, "get_buying_power", {"symbol": "HK.0001", "price": 150.0}
        )
        assert payload["ok"] is False
        assert payload["error"]["code"] == "INVALID_ARGUMENT"


class TestInvalidEnumValues:
    """Verify that invalid Literal values are rejected by FastMCP's Pydantic validation.

    These errors surface as ToolError (before the tool function body) because
    Pydantic validates the input against the Literal type annotation.
    """

    def test_invalid_option_type(self, server) -> None:
        with pytest.raises(ToolError, match="option_type"):
            asyncio.run(server.call_tool(
                "get_option_chain",
                {"underlying": "AAPL", "option_type": "BAD"},
            ))

    def test_invalid_option_cond_type(self, server) -> None:
        with pytest.raises(ToolError, match="option_cond_type"):
            asyncio.run(server.call_tool(
                "get_option_chain",
                {"underlying": "AAPL", "option_cond_type": "BAD"},
            ))

    def test_invalid_trd_env(self, server) -> None:
        with pytest.raises(ToolError, match="trd_env"):
            asyncio.run(server.call_tool(
                "get_account_info",
                {"trd_env": "BAD"},
            ))

    def test_invalid_order_type(self, server) -> None:
        with pytest.raises(ToolError, match="order_type"):
            asyncio.run(server.call_tool(
                "get_buying_power",
                {"symbol": "AAPL", "price": 150.0, "order_type": "BAD"},
            ))

    def test_invalid_ktype(self, server) -> None:
        with pytest.raises(ToolError, match="ktype"):
            asyncio.run(server.call_tool(
                "get_historical_candles",
                {"symbol": "AAPL", "ktype": "BAD"},
            ))

    def test_invalid_adjusted(self, server) -> None:
        with pytest.raises(ToolError, match="adjusted"):
            asyncio.run(server.call_tool(
                "get_historical_candles",
                {"symbol": "AAPL", "adjusted": "BAD"},
            ))


class TestGetOptionChainPoc:
    """Tests for the get_option_chain_poc tool (returns CallToolResult)."""

    def test_success_no_filters(self, server) -> None:
        result = asyncio.run(server.call_tool(
            "get_option_chain_poc",
            {"underlying": "AAPL"},
        ))
        assert result.isError is False
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is True
        assert sc["data"]["resource_uri"].startswith("mm://option-chain/")
        assert sc["data"]["format"] == "csv"
        assert sc["data"]["row_count"] == 1
        assert sc["data"]["underlying"] == "US.AAPL"
        assert sc["error"] is None
        # Check that content has both TextContent and ResourceLink
        assert len(result.content) == 2
        assert result.content[0].type == "text"
        assert result.content[1].type == "resource_link"
        rl = result.content[1]
        assert str(rl.uri).startswith("mm://option-chain/")
        assert rl.name == "option_chain_result"
        assert rl.mimeType == "text/csv"
        assert rl.size > 0

    def test_invalid_symbol(self, server) -> None:
        result = asyncio.run(server.call_tool(
            "get_option_chain_poc",
            {"underlying": "HK.0001"},
        ))
        assert result.isError is True
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is False
        assert sc["data"] is None
        assert sc["error"]["code"] == "INVALID_ARGUMENT"
        assert sc["isError"] is True
        # On error, only TextContent should be present (no ResourceLink)
        assert len(result.content) == 1
        assert result.content[0].type == "text"

    def test_invalid_option_type(self, server) -> None:
        with pytest.raises(ToolError, match="option_type"):
            asyncio.run(server.call_tool(
                "get_option_chain_poc",
                {"underlying": "AAPL", "option_type": "BAD"},
            ))

    def test_invalid_option_cond_type(self, server) -> None:
        with pytest.raises(ToolError, match="option_cond_type"):
            asyncio.run(server.call_tool(
                "get_option_chain_poc",
                {"underlying": "AAPL", "option_cond_type": "BAD"},
            ))


def _call_tool(server, tool_name: str, arguments: dict):
    result = asyncio.run(server.call_tool(tool_name, arguments))
    # FastMCP returns a list of TextContent objects
    import json

    for content_list_item in result:
        if hasattr(content_list_item, "text"):
            return json.loads(content_list_item.text)
        # fallback for different response shape
    # Direct parse from result
    text = getattr(result[0][0], "text", str(result))
    if isinstance(text, str):
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            pass
    return {"ok": False, "error": {"code": "PARSE_ERROR", "message": str(result)}}
