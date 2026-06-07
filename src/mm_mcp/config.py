"""Environment-driven configuration for the MCP server."""

from __future__ import annotations

import os
import warnings
from collections.abc import Mapping
from dataclasses import dataclass

_DOTENV_BOOTSTRAP_ATTEMPTED = False

ENV_HOST = "MM_MCP_HOST"
ENV_LOG_LEVEL = "MM_MCP_LOG_LEVEL"
ENV_MESSAGE_PATH = "MM_MCP_MESSAGE_PATH"
ENV_MOOMOO_HOST = "MM_MCP_MOOMOO_HOST"
ENV_MOOMOO_PORT = "MM_MCP_MOOMOO_PORT"
ENV_BEARER_TOKEN = "MM_MCP_BEARER_TOKEN"
ENV_PUBLIC_BASE_URL = "MM_MCP_PUBLIC_BASE_URL"
ENV_MOUNT_PATH = "MM_MCP_MOUNT_PATH"
ENV_PORT = "MM_MCP_PORT"
ENV_SERVER_NAME = "MM_MCP_SERVER_NAME"
ENV_SSE_PATH = "MM_MCP_SSE_PATH"
ENV_STATELESS_HTTP = "MM_MCP_STATELESS_HTTP"
ENV_STREAMABLE_HTTP_PATH = "MM_MCP_STREAMABLE_HTTP_PATH"
ENV_TRANSPORT = "MM_MCP_TRANSPORT"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_SERVER_NAME = "my-moomoo"
DEFAULT_TRANSPORT = "stdio"
DEFAULT_MOOMOO_HOST = "127.0.0.1"
DEFAULT_MOOMOO_PORT = 11111
VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
VALID_TRANSPORTS = {"stdio", "sse", "streamable-http"}


@dataclass(frozen=True, slots=True)
class Settings:
    host: str = DEFAULT_HOST
    log_level: str = "INFO"
    message_path: str = "/messages/"
    moomoo_host: str = DEFAULT_MOOMOO_HOST
    moomoo_port: int = DEFAULT_MOOMOO_PORT
    bearer_token: str | None = None
    public_base_url: str | None = None
    mount_path: str = "/"
    port: int = DEFAULT_PORT
    server_name: str = DEFAULT_SERVER_NAME
    sse_path: str = "/sse"
    stateless_http: bool = True
    streamable_http_path: str = "/mcp"
    transport: str = "stdio"


def _empty_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _read_str(source: Mapping[str, str], key: str, default: str) -> str:
    value = source.get(key, default)
    return value.strip()


def _read_bool(source: Mapping[str, str], key: str, default: bool) -> bool:
    raw_value = source.get(key)
    if raw_value is None:
        return default

    value = raw_value.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{key} must be a boolean value")


def _bootstrap_dotenv() -> None:
    global _DOTENV_BOOTSTRAP_ATTEMPTED
    if _DOTENV_BOOTSTRAP_ATTEMPTED:
        return

    try:
        from dotenv import load_dotenv

        load_dotenv(override=False)
    except ImportError:
        warnings.warn(
            "python-dotenv is not installed; .env files will not be loaded. "
            "Install with: pip install python-dotenv",
            stacklevel=2,
        )
        return
    except Exception:
        warnings.warn(
            "python-dotenv is installed but broken; .env files will not be loaded. "
            "Try: pip install --upgrade python-dotenv",
            stacklevel=2,
        )
        return

    _DOTENV_BOOTSTRAP_ATTEMPTED = True


def _parse_port(raw_value: str) -> int:
    try:
        port = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{ENV_PORT} must be an integer between 1 and 65535") from exc
    if port < 1 or port > 65535:
        raise ValueError(f"{ENV_PORT} must be an integer between 1 and 65535, got {port}")
    return port


def _parse_moomoo_port(raw_value: str) -> int:
    try:
        port = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{ENV_MOOMOO_PORT} must be an integer between 1 and 65535") from exc
    if port < 1 or port > 65535:
        raise ValueError(f"{ENV_MOOMOO_PORT} must be an integer between 1 and 65535, got {port}")
    return port


def _validate_bearer_token(transport: str, bearer_token: str | None) -> None:
    """Raise ValueError if transport requires a bearer token and none is set."""
    if transport in ("sse", "streamable-http") and not bearer_token:
        raise ValueError(
            f"{ENV_BEARER_TOKEN} is required when transport is '{transport}'. "
            "Set it in .env or the environment."
        )


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        _bootstrap_dotenv()
        source = os.environ
    else:
        source = env

    server_name = _read_str(source, ENV_SERVER_NAME, DEFAULT_SERVER_NAME) or DEFAULT_SERVER_NAME

    transport = _read_str(source, ENV_TRANSPORT, "stdio").lower()
    if not transport:
        raise ValueError(f"{ENV_TRANSPORT} cannot be blank")
    if transport not in VALID_TRANSPORTS:
        raise ValueError(f"Unsupported transport: {transport}")

    log_level = _read_str(source, ENV_LOG_LEVEL, "INFO").upper()
    if not log_level:
        raise ValueError(f"{ENV_LOG_LEVEL} cannot be blank")
    if log_level not in VALID_LOG_LEVELS:
        raise ValueError(f"Unsupported log level: {log_level}")

    port_raw = source.get(ENV_PORT)
    if port_raw is None:
        port = DEFAULT_PORT
    else:
        port_raw = port_raw.strip()
        if not port_raw:
            raise ValueError(f"{ENV_PORT} cannot be blank")
        port = _parse_port(port_raw)

    moomoo_port_raw = source.get(ENV_MOOMOO_PORT)
    moomoo_port = (
        _parse_moomoo_port(moomoo_port_raw.strip())
        if moomoo_port_raw and moomoo_port_raw.strip()
        else DEFAULT_MOOMOO_PORT
    )

    host = _read_str(source, ENV_HOST, DEFAULT_HOST) or DEFAULT_HOST
    moomoo_host = _read_str(source, ENV_MOOMOO_HOST, DEFAULT_MOOMOO_HOST) or DEFAULT_MOOMOO_HOST
    mount_path = _read_str(source, ENV_MOUNT_PATH, "/") or "/"
    sse_path = _read_str(source, ENV_SSE_PATH, "/sse") or "/sse"
    stateless_http = _read_bool(source, ENV_STATELESS_HTTP, True)
    message_path = _read_str(source, ENV_MESSAGE_PATH, "/messages/") or "/messages/"
    streamable_http_path = _read_str(source, ENV_STREAMABLE_HTTP_PATH, "/mcp") or "/mcp"

    bearer_token = _empty_to_none(source.get(ENV_BEARER_TOKEN))
    public_base_url = _empty_to_none(source.get(ENV_PUBLIC_BASE_URL))

    _validate_bearer_token(transport, bearer_token)

    return Settings(
        host=host,
        log_level=log_level,
        message_path=message_path,
        moomoo_host=moomoo_host,
        moomoo_port=moomoo_port,
        bearer_token=bearer_token,
        public_base_url=public_base_url,
        mount_path=mount_path,
        port=port,
        server_name=server_name,
        sse_path=sse_path,
        stateless_http=stateless_http,
        streamable_http_path=streamable_http_path,
        transport=transport,
    )
