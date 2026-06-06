"""Utility functions for converting Moomoo SDK responses to JSON-safe dicts."""

from typing import Any


def dataframe_to_records(df) -> list[dict[str, Any]]:
    """Convert a pandas DataFrame to a list of dicts.

    Handles the Moomoo SDK's common pattern of returning DataFrames with
    mixed-type columns. NaN/NaT values are converted to None.
    """
    if df is None or (hasattr(df, "empty") and df.empty):
        return []

    try:

        records = df.to_dict(orient="records")
        cleaned = []
        for record in records:
            cleaned.append({k: _sanitize(v) for k, v in record.items()})
        return cleaned
    except Exception:
        return []


def _sanitize(value: Any) -> Any:
    """Replace pandas NA/NaN/NaT with None; pass everything else through."""
    if value is None:
        return None
    try:
        import pandas as pd

        if pd.isna(value) and not isinstance(value, bool):
            return None
    except Exception:
        pass
    return value


def sdk_response_to_json(result: tuple) -> dict[str, Any]:
    """Convert ``(ret_code, data)`` tuple from a Moomoo SDK call into a response dict.

    Returns ``{ok: bool, data: Any, error: dict | None}``.

    * ``result[0] == 0`` → success.
    * Otherwise → error with message from ``result[1]``.
    """

    ret_code, data = result

    if ret_code == 0:
        if hasattr(data, "to_dict") and callable(getattr(data, "to_dict", None)):
            return {"ok": True, "data": dataframe_to_records(data), "error": None}
        return {"ok": True, "data": data, "error": None}

    message = str(data) if data else "Unknown SDK error"
    error_code = _classify_sdk_error(message)
    return {
        "ok": False,
        "data": None,
        "error": {"code": error_code, "message": message},
    }


def paginated_sdk_response_to_json(result: tuple) -> dict[str, Any]:
    """Convert a paginated SDK response into a JSON response.

    Paginated responses from the Moomoo SDK (e.g. ``request_history_kline``)
    return ``(ret, data, page_req_key, has_more)``.
    """

    ret_code = result[0]
    data = result[1]

    if ret_code == 0:
        payload = {"ok": True, "error": None}

        if hasattr(data, "to_dict") and callable(getattr(data, "to_dict", None)):
            payload["data"] = dataframe_to_records(data)
        else:
            payload["data"] = data

        if len(result) >= 4:
            payload["meta"] = {
                "has_more": bool(result[3]),
                "next_key": result[2] if len(result) > 2 else None,
            }
        return payload

    message = str(data) if data else "Unknown SDK error"
    error_code = _classify_sdk_error(message)
    return {
        "ok": False,
        "data": None,
        "error": {"code": error_code, "message": message},
    }


def _classify_sdk_error(message: str) -> str:
    """Map common SDK error messages to stable error codes."""
    msg_lower = message.lower()
    if "connect" in msg_lower or "unreachable" in msg_lower or "refused" in msg_lower:
        return "MOOMOO_OPEND_UNREACHABLE"
    if "unlock" in msg_lower:
        return "TRADE_CONTEXT_LOCKED"
    if "invalid" in msg_lower or "argument" in msg_lower:
        return "INVALID_ARGUMENT"
    if "market" in msg_lower or "unsupport" in msg_lower:
        return "UNSUPPORTED_MARKET"
    if "auth" in msg_lower or "permission" in msg_lower or "forbidden" in msg_lower:
        return "AUTH_REQUIRED"
    if "timeout" in msg_lower:
        return "MOOMOO_OPEND_UNREACHABLE"
    return "MOOMOO_REQUEST_FAILED"
