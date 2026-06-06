"""Long-lived Moomoo SDK context manager.

Provides a thin wrapper around ``OpenQuoteContext`` and
``OpenSecTradeContext`` so that tools can use a single shared
set of connections per worker process.
"""

from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from moomoo import OpenQuoteContext, OpenSecTradeContext

from mm_mcp.serialization import (
    _classify_sdk_error,
    paginated_sdk_response_to_json,
    sdk_response_to_json,
)


class MoomooService:
    """Manages a single ``OpenQuoteContext`` and ``OpenSecTradeContext``.

    Usage::

        async with MoomooService(host="127.0.0.1", port=11111) as svc:
            result = svc.get_stock_quote(["US.AAPL"])
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 11111) -> None:
        self._host = host
        self._port = port
        self._quote_ctx: OpenQuoteContext | None = None
        self._trade_ctx: OpenSecTradeContext | None = None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> MoomooService:
        import moomoo as ft
        from moomoo import OpenQuoteContext, OpenSecTradeContext

        self._quote_ctx = OpenQuoteContext(host=self._host, port=self._port)
        self._trade_ctx = OpenSecTradeContext(
            filter_trdmarket=ft.TrdMarket.US,
            host=self._host,
            port=self._port,
        )
        return self

    async def __aexit__(self, *exc_args: Any) -> None:
        if self._quote_ctx is not None:
            with suppress(Exception):
                self._quote_ctx.stop()
            with suppress(Exception):
                self._quote_ctx.close()
            self._quote_ctx = None
        if self._trade_ctx is not None:
            with suppress(Exception):
                self._trade_ctx.close()
            self._trade_ctx = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _quote(self) -> OpenQuoteContext:
        if self._quote_ctx is None:
            raise RuntimeError("Quote context not initialised (forgot to enter async context?)")
        return self._quote_ctx

    def _trade(self) -> OpenSecTradeContext:
        if self._trade_ctx is None:
            raise RuntimeError("Trade context not initialised (forgot to enter async context?)")
        return self._trade_ctx

    # ------------------------------------------------------------------
    # Market data wrappers
    # ------------------------------------------------------------------

    def get_market_snapshot(self, symbols: list[str]) -> dict[str, Any]:
        return self._call(self._quote().get_market_snapshot, symbols)

    def get_stock_quote(self, symbols: list[str]) -> dict[str, Any]:
        return self._call(self._quote().get_stock_quote, symbols)

    def get_order_book(self, symbol: str, depth: int = 10) -> dict[str, Any]:
        return self._call(self._quote().get_order_book, symbol, depth)

    def get_historical_candles(
        self,
        symbol: str,
        ktype: str = "K_DAY",  # typed as KLineType in tools.py
        start: str | None = None,
        end: str | None = None,
        limit: int | None = None,
        adjusted: str | None = None,  # typed as RehabType in tools.py
    ) -> dict[str, Any]:
        autype = adjusted or "qfq"
        max_count = limit or 1000
        return paginated_sdk_response_to_json(
            self._quote().request_history_kline(
                symbol, start=start, end=end, ktype=ktype, autype=autype, max_count=max_count
            )
        )

    # ------------------------------------------------------------------
    # Option wrappers
    # ------------------------------------------------------------------

    def get_option_expirations(self, underlying: str) -> dict[str, Any]:
        return self._call(self._quote().get_option_expiration_date, underlying)

    def get_option_chain(
        self,
        underlying: str,
        start: str | None = None,
        end: str | None = None,
        option_type: str | None = None,  # typed as OptionTypeChoice in tools.py
        option_cond_type: str | None = None,  # typed as OptionCondTypeChoice in tools.py
        data_filter: Any = None,
    ) -> dict[str, Any]:
        import moomoo as ft

        opt_type = (
            getattr(ft.OptionType, option_type, ft.OptionType.ALL)
            if option_type
            else ft.OptionType.ALL
        )
        cond_type = (
            getattr(ft.OptionCondType, option_cond_type, ft.OptionCondType.ALL)
            if option_cond_type
            else ft.OptionCondType.ALL
        )

        # Build an OptionDataFilter if a dict was passed
        resolved_filter = None
        if data_filter is not None and isinstance(data_filter, dict):
            resolved_filter = ft.OptionDataFilter()
            for field, value in data_filter.items():
                setattr(resolved_filter, field, value)

        return self._call(
            self._quote().get_option_chain,
            underlying,
            start=start,
            end=end,
            option_type=opt_type,
            option_cond_type=cond_type,
            data_filter=resolved_filter,
        )

    def get_option_volatility(
        self,
        option_code: str,
        query_time_period: str | None = None,
        hv_time_period: str | None = None,  # typed as HVPeriodChoice in tools.py
    ) -> dict[str, Any]:
        import moomoo as ft
        hv = getattr(ft.OptionHVPeriod, hv_time_period, None) if hv_time_period else None
        return self._call(self._quote().get_option_volatility, option_code, query_time_period, hv)

    def get_option_exercise_probability(self, option_code: str) -> dict[str, Any]:
        return self._call(self._quote().get_option_exercise_probability, option_code)

    # ------------------------------------------------------------------
    # Account / order wrappers
    # ------------------------------------------------------------------

    def list_accounts(self) -> dict[str, Any]:
        return self._call(self._trade().get_acc_list)

    def get_account_info(
        self,
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        return self._call(self._trade().accinfo_query, trd_env=env, acc_id=acc_id or 0)

    def get_positions(
        self,
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
        symbol: str | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        return self._call(
            self._trade().position_list_query,
            code=symbol or "",
            trd_env=env,
            acc_id=acc_id or 0,
        )

    def get_open_orders(
        self,
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
        symbol: str | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        return self._call(
            self._trade().order_list_query,
            code=symbol or "",
            trd_env=env,
            acc_id=acc_id or 0,
        )

    def get_order_fills(
        self,
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
        symbol: str | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        return self._call(
            self._trade().deal_list_query,
            code=symbol or "",
            trd_env=env,
            acc_id=acc_id or 0,
        )

    def get_historical_orders(
        self,
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
        symbol: str | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        return self._call(
            self._trade().history_order_list_query,
            code=symbol or "",
            start=start or "",
            end=end or "",
            trd_env=env,
            acc_id=acc_id or 0,
        )

    def get_historical_fills(
        self,
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
        symbol: str | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        return self._call(
            self._trade().history_deal_list_query,
            code=symbol or "",
            start=start or "",
            end=end or "",
            trd_env=env,
            acc_id=acc_id or 0,
        )

    def get_buying_power(
        self,
        symbol: str,
        price: float,
        order_type: str = "NORMAL",  # typed as OrderTypeChoice in tools.py
        trd_env: str = "SIMULATE",  # typed as TrdEnvChoice in tools.py
        acc_id: int | None = None,
    ) -> dict[str, Any]:
        import moomoo as ft
        env = getattr(ft.TrdEnv, trd_env, ft.TrdEnv.SIMULATE)
        otype = getattr(ft.OrderType, order_type, ft.OrderType.NORMAL)
        return self._call(
            self._trade().acctradinginfo_query,
            order_type=otype,
            code=symbol,
            price=price,
            trd_env=env,
            acc_id=acc_id or 0,
        )

    # ------------------------------------------------------------------
    # Internal: call SDK method, wrap result
    # ------------------------------------------------------------------

    @staticmethod
    def _call(method, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Call a SDK method and wrap the result."""
        try:
            result = method(*args, **kwargs)
            return sdk_response_to_json(result)
        except Exception as exc:
            return {
                "ok": False,
                "data": None,
                "error": {
                    "code": _classify_exception(exc),
                    "message": str(exc),
                },
            }


def _classify_exception(exc: Exception) -> str:
    return _classify_sdk_error(str(exc))
