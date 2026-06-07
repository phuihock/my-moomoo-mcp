"""Integration-style tests using MCP Python SDK test helpers.

These tests use a mocked MoomooService to verify the full tool lifecycle
via FastMCP's ``call_tool`` and ``list_tools`` APIs.
"""

from __future__ import annotations

import asyncio
from typing import ClassVar

import pytest

from mm_mcp.config import Settings
from mm_mcp.server import create_server

# ════════════════════════════════════════════════════════════════════
# Mock service
# ════════════════════════════════════════════════════════════════════


class MockMoomooService:
    """Mocks MoomooService with configurable return values."""

    def __init__(self) -> None:
        self.return_values: dict[str, dict] = {}
        self.default_return = {"ok": True, "data": [], "error": None}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def _rsp(self, name: str) -> dict:
        return self.return_values.get(name, self.default_return)

    def get_market_snapshot(self, symbols):
        return self._rsp("get_market_snapshot")

    def get_stock_quote(self, symbols):
        return self._rsp("get_stock_quote")

    def get_order_book(self, symbol, depth=10):
        return self._rsp("get_order_book")

    def get_historical_candles(self, symbol, **kwargs):
        return self._rsp("get_historical_candles")

    def get_option_expirations(self, underlying):
        return self._rsp("get_option_expirations")

    def get_option_chain(self, underlying, **kwargs):
        return self._rsp("get_option_chain")

    def get_option_volatility(self, option_code, **kwargs):
        return self._rsp("get_option_volatility")

    def get_option_exercise_probability(self, option_code):
        return self._rsp("get_option_exercise_probability")

    def list_accounts(self):
        return self._rsp("list_accounts")

    def get_account_info(self, trd_env="SIMULATE", acc_id=None):
        return self._rsp("get_account_info")

    def get_positions(self, trd_env="SIMULATE", acc_id=None, symbol=None):
        return self._rsp("get_positions")

    def get_open_orders(self, trd_env="SIMULATE", acc_id=None, symbol=None):
        return self._rsp("get_open_orders")

    def get_order_fills(self, trd_env="SIMULATE", acc_id=None, symbol=None):
        return self._rsp("get_order_fills")

    def get_historical_orders(
        self, trd_env="SIMULATE", acc_id=None, symbol=None, start=None, end=None
    ):
        return self._rsp("get_historical_orders")

    def get_historical_fills(
        self, trd_env="SIMULATE", acc_id=None, symbol=None, start=None, end=None
    ):
        return self._rsp("get_historical_fills")

    def get_buying_power(self, symbol, price, order_type="NORMAL", trd_env="SIMULATE", acc_id=None):
        return self._rsp("get_buying_power")


@pytest.fixture
def mock_service():
    return MockMoomooService()


@pytest.fixture
def server(mock_service):
    settings = Settings(
        server_name="int-test",
        transport="stdio",
        log_level="INFO",
    )
    return create_server(settings=settings, service=mock_service)


TOOL_NAMES = [
    "status",
    "get_market_snapshot",
    "get_stock_quote",
    "get_order_book",
    "get_historical_candles",
    "get_option_expirations",
    "get_option_chain",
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


def _nullable_enum(schema: dict) -> list:
    """Extract the enum list from a schema that may be wrapped in anyOf (nullable)."""
    if "anyOf" in schema:
        return schema["anyOf"][0].get("enum", [])
    return schema.get("enum", [])


class TestListTools:
    def test_list_tools_returns_all_17(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        names = {t.name for t in tools}
        for expected in TOOL_NAMES:
            assert expected in names, f"Missing tool: {expected}"
        assert len(tools) == 17

    def test_each_tool_schema_validates_expected_inputs(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        tool_map = {t.name: t for t in tools}

        # status takes no params
        status_tool = tool_map["status"]
        assert status_tool.inputSchema is not None

        # get_market_snapshot requires symbols list
        snap_tool = tool_map["get_market_snapshot"]
        props = snap_tool.inputSchema.get("properties", {})
        assert "symbols" in props

        # get_order_book requires symbol string
        ob_tool = tool_map["get_order_book"]
        props = ob_tool.inputSchema.get("properties", {})
        assert "symbol" in props
        assert "depth" in props

        # get_historical_candles
        candle_tool = tool_map["get_historical_candles"]
        props = candle_tool.inputSchema.get("properties", {})
        assert "symbol" in props
        assert "ktype" in props
        ktype_schema = props["ktype"]
        assert "enum" in ktype_schema
        assert "K_DAY" in ktype_schema["enum"]
        assert "K_1M" in ktype_schema["enum"]
        assert "K_WEEK" in ktype_schema["enum"]

        # adjusted has enum constraint (nullable → anyOf wrapping)
        adj_schema = props["adjusted"]
        adj_enum = _nullable_enum(adj_schema)
        assert "qfq" in adj_enum
        assert "hfq" in adj_enum
        assert "None" in adj_enum

        # get_option_chain has enum on option_type and option_cond_type (nullable)
        opt_tool = tool_map["get_option_chain"]
        opt_props = opt_tool.inputSchema.get("properties", {})
        ot_schema = opt_props["option_type"]
        ot_enum = _nullable_enum(ot_schema)
        assert "ALL" in ot_enum
        assert "CALL" in ot_enum
        assert "PUT" in ot_enum
        ct_schema = opt_props["option_cond_type"]
        ct_enum = _nullable_enum(ct_schema)
        assert "ALL" in ct_enum
        assert "OUTSIDE" in ct_enum
        assert "WITHIN" in ct_enum

        # account tools have trd_env with enum
        acc_tool = tool_map["get_account_info"]
        props = acc_tool.inputSchema.get("properties", {})
        assert "trd_env" in props
        trd_schema = props["trd_env"]
        assert "enum" in trd_schema
        assert trd_schema["enum"] == ["SIMULATE", "REAL"]

        # get_buying_power has order_type enum
        bp_tool = tool_map["get_buying_power"]
        bp_props = bp_tool.inputSchema.get("properties", {})
        ot_bp_schema = bp_props["order_type"]
        assert "enum" in ot_bp_schema
        assert "NORMAL" in ot_bp_schema["enum"]
        assert "MARKET" in ot_bp_schema["enum"]


class TestSuccessfulToolCall:
    def test_successful_tool_call_returns_ok_true(self, server, mock_service) -> None:
        expected_data = [{"code": "US.AAPL", "price": 150.0}]
        mock_service.return_values["get_market_snapshot"] = {
            "ok": True,
            "data": expected_data,
            "error": None,
        }

        payload = _call_tool(server, "get_market_snapshot", {"symbols": ["AAPL"]})
        assert payload["ok"] is True
        assert payload["data"] == expected_data


class TestSdkErrorMapping:
    def test_sdk_error_maps_to_ok_false(self, server, mock_service) -> None:
        mock_service.return_values["get_market_snapshot"] = {
            "ok": False,
            "data": None,
            "error": {"code": "MOOMOO_OPEND_UNREACHABLE", "message": "Connection refused"},
        }

        payload = _call_tool(server, "get_market_snapshot", {"symbols": ["AAPL"]})
        assert payload["ok"] is False
        assert payload["error"]["code"] == "MOOMOO_OPEND_UNREACHABLE"


class TestGetOptionChainResource:
    """Tests for the resource-backed get_option_chain tool."""

    def test_success(self, server, mock_service) -> None:
        expected_data = [
            {"code": "US.AAPL250621C150000", "option_type": "CALL", "strike_price": 150.0}
        ]
        mock_service.return_values["get_option_chain"] = {
            "ok": True,
            "data": expected_data,
            "error": None,
        }

        result = asyncio.run(server.call_tool(
            "get_option_chain",
            {"underlying": "AAPL", "option_type": "CALL"},
        ))
        assert result.isError is False
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is True
        assert sc["data"]["resource_uri"].startswith("mm://option-chain/")
        assert sc["data"]["format"] == "csv"
        assert sc["data"]["row_count"] == 1
        assert sc["data"]["columns"] == ["code", "option_type", "strike_price"]
        assert sc["data"]["underlying"] == "US.AAPL"
        assert sc["data"]["option_type"] == "CALL"
        assert sc["error"] is None
        assert sc["isError"] is False

        # Check content has text + resource_link
        assert len(result.content) == 2
        assert result.content[0].type == "text"
        assert result.content[1].type == "resource_link"
        rl = result.content[1]
        assert str(rl.uri).startswith("mm://option-chain/")
        assert rl.name == "option-chain_result"
        assert rl.mimeType == "text/csv"
        assert rl.size > 0

    def test_sdk_error(self, server, mock_service) -> None:
        mock_service.return_values["get_option_chain"] = {
            "ok": False,
            "data": None,
            "error": {"code": "MOOMOO_OPEND_UNREACHABLE", "message": "Connection refused"},
        }

        result = asyncio.run(server.call_tool(
            "get_option_chain",
            {"underlying": "AAPL"},
        ))
        assert result.isError is True
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is False
        assert sc["data"] is None
        assert sc["error"]["code"] == "MOOMOO_OPEND_UNREACHABLE"
        assert sc["isError"] is True

        # On error, only TextContent should be present
        assert len(result.content) == 1
        assert result.content[0].type == "text"

    def test_invalid_symbol(self, server) -> None:
        result = asyncio.run(server.call_tool(
            "get_option_chain",
            {"underlying": "HK.0001"},
        ))
        assert result.isError is True
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is False
        assert sc["error"]["code"] == "INVALID_ARGUMENT"


class TestHeavyToolResourceResults:
    """Verify that all 6 newly-converted heavy endpoints return resource-backed results."""

    @pytest.mark.parametrize("tool_name,service_key,args,resource_prefix", [
        (
            "get_historical_candles", "get_historical_candles",
            {"symbol": "AAPL", "ktype": "K_DAY"},
            "historical-candles",
        ),
        (
            "get_positions", "get_positions",
            {"trd_env": "SIMULATE"},
            "positions",
        ),
        (
            "get_open_orders", "get_open_orders",
            {"trd_env": "SIMULATE"},
            "open-orders",
        ),
        (
            "get_order_fills", "get_order_fills",
            {"trd_env": "SIMULATE"},
            "order-fills",
        ),
        (
            "get_historical_orders", "get_historical_orders",
            {"trd_env": "SIMULATE", "start": "2024-01-01"},
            "historical-orders",
        ),
        (
            "get_historical_fills", "get_historical_fills",
            {"trd_env": "SIMULATE", "start": "2024-01-01"},
            "historical-fills",
        ),
    ])
    def test_resource_result(
        self, server, mock_service, tool_name, service_key, args, resource_prefix,
    ) -> None:
        expected_data = [{"code": "US.AAPL", "value": 100.0}]
        mock_service.return_values[service_key] = {
            "ok": True,
            "data": expected_data,
            "error": None,
        }

        result = asyncio.run(server.call_tool(tool_name, args))
        assert result.isError is False
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is True
        assert sc["data"]["resource_uri"].startswith(f"mm://{resource_prefix}/")
        assert sc["data"]["format"] == "csv"
        assert sc["data"]["row_count"] == 1
        assert sc["data"]["columns"] == ["code", "value"]
        assert sc["error"] is None
        assert sc["isError"] is False
        # Check content has text + resource_link
        assert len(result.content) == 2
        assert result.content[0].type == "text"
        assert result.content[1].type == "resource_link"
        rl = result.content[1]
        assert str(rl.uri).startswith(f"mm://{resource_prefix}/")
        assert rl.mimeType == "text/csv"
        assert rl.size > 0

    @pytest.mark.parametrize("tool_name,service_key,args", [
        ("get_historical_candles", "get_historical_candles", {"symbol": "AAPL"}),
        ("get_positions", "get_positions", {"trd_env": "SIMULATE"}),
        ("get_open_orders", "get_open_orders", {"trd_env": "SIMULATE"}),
        ("get_order_fills", "get_order_fills", {"trd_env": "SIMULATE"}),
        ("get_historical_orders", "get_historical_orders", {"trd_env": "SIMULATE"}),
        ("get_historical_fills", "get_historical_fills", {"trd_env": "SIMULATE"}),
    ])
    def test_sdk_error(self, server, mock_service, tool_name, service_key, args) -> None:
        mock_service.return_values[service_key] = {
            "ok": False,
            "data": None,
            "error": {"code": "MOOMOO_OPEND_UNREACHABLE", "message": "Connection refused"},
        }

        result = asyncio.run(server.call_tool(tool_name, args))
        assert result.isError is True
        assert result.structuredContent is not None
        sc = result.structuredContent
        assert sc["ok"] is False
        assert sc["data"] is None
        assert sc["error"]["code"] == "MOOMOO_OPEND_UNREACHABLE"
        assert sc["isError"] is True
        # On error, only TextContent should be present
        assert len(result.content) == 1
        assert result.content[0].type == "text"


class TestInvalidInputs:
    def test_non_us_symbol_rejected(self, server) -> None:
        payload = _call_tool(server, "get_market_snapshot", {"symbols": ["HK.0001"]})
        assert payload["ok"] is False
        assert payload["error"]["code"] == "INVALID_ARGUMENT"

    def test_empty_symbol_list(self, server, mock_service) -> None:
        mock_service.return_values["get_market_snapshot"] = {"ok": True, "data": [], "error": None}
        payload = _call_tool(server, "get_market_snapshot", {"symbols": []})
        assert payload["ok"] is True

    def test_buying_power_invalid_symbol(self, server) -> None:
        payload = _call_tool(server, "get_buying_power", {"symbol": "HK.0001", "price": 100.0})
        assert payload["ok"] is False
        assert payload["error"]["code"] == "INVALID_ARGUMENT"


class TestToolDescriptionsContainHints:
    """verify that heavy tools have payload-size / narrowing hints in their descriptions."""

    # Map of heavy tools → substring that must appear in the tool-level description.
    # Adding a new heavy tool? Add an entry here. Missing entries produce a clear error.
    HEAVY_TOOL_HINTS: ClassVar[dict[str, str]] = {
        "get_market_snapshot": "grow",
        "get_stock_quote": "adds one object",
        "get_historical_candles": "5,000",
        "get_option_chain": "Always filter",
        "get_option_volatility": "time-series",
        "get_positions": "many items",
        "get_open_orders": "return many entries",
        "get_order_fills": "list can be long",
        "get_historical_orders": "hundreds of orders",
        "get_historical_fills": "many fills",
    }

    def test_heavy_tools_contain_hints(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        tool_map = {t.name: t for t in tools}

        # Ensure every heavy tool has an entry (catches renames / new additions)
        heavy_tools = {
            "get_market_snapshot",
            "get_stock_quote",
            "get_historical_candles",
            "get_option_chain",
            "get_option_volatility",
            "get_positions",
            "get_open_orders",
            "get_order_fills",
            "get_historical_orders",
            "get_historical_fills",
        }
        covered = set(self.HEAVY_TOOL_HINTS)
        assert covered == heavy_tools, (
            f"Heavy tool coverage mismatch. "
            f"Missing from assertions: {heavy_tools - covered}. "
            f"Extra in assertions: {covered - heavy_tools}."
        )

        for tool_name, substring in self.HEAVY_TOOL_HINTS.items():
            desc = tool_map[tool_name].description
            assert substring in desc, (
                f"Expected '{tool_name}' description to contain '{substring}', "
                f"got: {desc[:120]!r}..."
            )

    def test_light_tool_no_heavy_hint(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        tool_map = {t.name: t for t in tools}
        light_tools = [
            "get_order_book",
            "get_option_expirations",
            "get_option_exercise_probability",
            "list_accounts",
            "status",
            "get_buying_power",
        ]
        triggers = ["payload", "warning", "reduce", "narrow"]
        for name in light_tools:
            desc = tool_map[name].description
            for trigger in triggers:
                assert trigger not in desc, (
                    f"Light tool '{name}' contains '{trigger}', "
                    f"likely a heavy-tool hint leaking: {desc!r}"
                )


class TestResourceBackedToolDescriptions:
    """Verify resource-backed tools mention 'Resource-backed' in their descriptions."""

    RESOURCE_BACKED_TOOLS: ClassVar[set[str]] = {
        "get_historical_candles",
        "get_option_chain",
        "get_positions",
        "get_open_orders",
        "get_order_fills",
        "get_historical_orders",
        "get_historical_fills",
    }

    def test_resource_backed_tools_mention_resource_backed(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        tool_map = {t.name: t for t in tools}
        for name in self.RESOURCE_BACKED_TOOLS:
            desc = tool_map[name].description
            assert "Resource-backed" in desc, (
                f"Expected resource-backed tool '{name}' to contain "
                f"'Resource-backed' in description, got: {desc!r}"
            )

    def test_non_resource_backed_tools_do_not_mention_resource_backed(self, server) -> None:
        tools = asyncio.run(server.list_tools())
        tool_map = {t.name: t for t in tools}
        non_resource = set(tool_map) - self.RESOURCE_BACKED_TOOLS
        for name in non_resource:
            desc = tool_map[name].description
            assert "Resource-backed" not in desc, (
                f"Non-resource-backed tool '{name}' unexpectedly "
                f"contains 'Resource-backed': {desc!r}"
            )


def _call_tool(server, tool_name: str, arguments: dict) -> dict:
    result = asyncio.run(server.call_tool(tool_name, arguments))
    import json

    if hasattr(result, "content"):
        # CallToolResult — iterate over its .content list
        for item in result.content:
            if hasattr(item, "text"):
                return json.loads(item.text)
    else:
        # tuple (list[TextContent], isError) — result[0] is the content list
        if result and isinstance(result[0], (list, tuple)):
            for item in result[0]:
                if hasattr(item, "text"):
                    return json.loads(item.text)
    return {"ok": False, "error": {"code": "PARSE_ERROR", "message": str(result)}}
