"""Tests for config.py — env-var parsing, defaults, validation."""

import sys
from unittest.mock import MagicMock

import pytest

import mm_mcp.config as config
from mm_mcp.config import Settings, load_settings


@pytest.fixture(autouse=True)
def _reset_bootstrap_guard():
    """Reset the module-level guard before and after each test."""
    config._DOTENV_BOOTSTRAP_ATTEMPTED = False
    yield
    config._DOTENV_BOOTSTRAP_ATTEMPTED = False


def test_load_settings_normalizes_env() -> None:
    settings = load_settings(
        {
            "MM_MCP_HOST": " 0.0.0.0 ",
            "MM_MCP_LOG_LEVEL": " debug ",
            "MM_MCP_MESSAGE_PATH": " /custom/messages/ ",
            "MM_MCP_MOOMOO_HOST": " 192.168.1.1 ",
            "MM_MCP_MOOMOO_PORT": " 22222 ",
            "MM_MCP_BEARER_TOKEN": "  my-token  ",
            "MM_MCP_PUBLIC_BASE_URL": " https://example.com ",
            "MM_MCP_MOUNT_PATH": " /api ",
            "MM_MCP_PORT": "9090",
            "MM_MCP_SERVER_NAME": " demo ",
            "MM_MCP_SSE_PATH": " /custom/sse ",
            "MM_MCP_STATELESS_HTTP": " false ",
            "MM_MCP_STREAMABLE_HTTP_PATH": " /custom/mcp ",
            "MM_MCP_TRANSPORT": " stdio ",
        }
    )

    assert settings == Settings(
        host="0.0.0.0",
        log_level="DEBUG",
        message_path="/custom/messages/",
        moomoo_host="192.168.1.1",
        moomoo_port=22222,
        bearer_token="my-token",
        public_base_url="https://example.com",
        mount_path="/api",
        port=9090,
        server_name="demo",
        sse_path="/custom/sse",
        stateless_http=False,
        streamable_http_path="/custom/mcp",
        transport="stdio",
    )


def test_load_settings_defaults() -> None:
    settings = load_settings(
        {
            "MM_MCP_TRANSPORT": "sse",
            "MM_MCP_BEARER_TOKEN": "token",
        }
    )

    assert settings.moomoo_host == "127.0.0.1"
    assert settings.moomoo_port == 11111
    assert settings.bearer_token == "token"
    assert settings.public_base_url is None
    assert settings.stateless_http is True


def test_load_settings_blank_moomoo_port_falls_back_to_default() -> None:
    settings = load_settings(
        {
            "MM_MCP_TRANSPORT": "sse",
            "MM_MCP_MOOMOO_PORT": "   ",
            "MM_MCP_BEARER_TOKEN": "t",
        }
    )
    assert settings.moomoo_port == 11111


def test_load_settings_rejects_out_of_range_moomoo_port() -> None:
    with pytest.raises(ValueError, match="MM_MCP_MOOMOO_PORT must be an integer"):
        load_settings(
            {
                "MM_MCP_TRANSPORT": "sse",
                "MM_MCP_MOOMOO_PORT": "65536",
                "MM_MCP_BEARER_TOKEN": "t",
            }
        )


def test_load_settings_accepts_sse_transport() -> None:
    settings = load_settings({"MM_MCP_TRANSPORT": "sse", "MM_MCP_BEARER_TOKEN": "t"})
    assert settings.transport == "sse"


def test_load_settings_accepts_streamable_http_transport() -> None:
    settings = load_settings({"MM_MCP_TRANSPORT": "streamable-http", "MM_MCP_BEARER_TOKEN": "t"})
    assert settings.transport == "streamable-http"
    assert settings.stateless_http is True


def test_load_settings_allows_disabling_stateless_http() -> None:
    settings = load_settings(
        {
            "MM_MCP_TRANSPORT": "streamable-http",
            "MM_MCP_STATELESS_HTTP": "false",
            "MM_MCP_BEARER_TOKEN": "t",
        }
    )
    assert settings.stateless_http is False


def test_load_settings_rejects_invalid_stateless_http() -> None:
    with pytest.raises(ValueError, match="MM_MCP_STATELESS_HTTP must be a boolean value"):
        load_settings(
            {
                "MM_MCP_TRANSPORT": "streamable-http",
                "MM_MCP_STATELESS_HTTP": "maybe",
                "MM_MCP_BEARER_TOKEN": "t",
            }
        )


def test_load_settings_rejects_invalid_transport() -> None:
    with pytest.raises(ValueError, match="Unsupported transport"):
        load_settings({"MM_MCP_TRANSPORT": "http", "MM_MCP_BEARER_TOKEN": "t"})


def test_load_settings_rejects_blank_transport() -> None:
    with pytest.raises(ValueError, match="MM_MCP_TRANSPORT cannot be blank"):
        load_settings({"MM_MCP_TRANSPORT": "   ", "MM_MCP_BEARER_TOKEN": "t"})


def test_load_settings_rejects_blank_port() -> None:
    with pytest.raises(ValueError, match="MM_MCP_PORT cannot be blank"):
        load_settings({"MM_MCP_TRANSPORT": "sse", "MM_MCP_PORT": "   ", "MM_MCP_BEARER_TOKEN": "t"})


def test_load_settings_rejects_invalid_port_string() -> None:
    with pytest.raises(ValueError, match="MM_MCP_PORT must be an integer"):
        load_settings({"MM_MCP_TRANSPORT": "sse", "MM_MCP_PORT": "abc", "MM_MCP_BEARER_TOKEN": "t"})


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_load_settings_rejects_port_out_of_range(port: str) -> None:
    with pytest.raises(ValueError, match="MM_MCP_PORT must be an integer between 1 and 65535"):
        load_settings({"MM_MCP_TRANSPORT": "sse", "MM_MCP_PORT": port, "MM_MCP_BEARER_TOKEN": "t"})


def test_load_settings_rejects_invalid_log_level() -> None:
    with pytest.raises(ValueError, match="Unsupported log level"):
        load_settings({"MM_MCP_LOG_LEVEL": "TRACE", "MM_MCP_BEARER_TOKEN": "t"})


def test_load_settings_rejects_blank_log_level() -> None:
    with pytest.raises(ValueError, match="MM_MCP_LOG_LEVEL cannot be blank"):
        load_settings({"MM_MCP_LOG_LEVEL": "   ", "MM_MCP_BEARER_TOKEN": "t"})


def test_load_settings_uses_dotenv_when_env_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "MM_MCP_HOST",
        "MM_MCP_LOG_LEVEL",
        "MM_MCP_MESSAGE_PATH",
        "MM_MCP_MOOMOO_HOST",
        "MM_MCP_MOOMOO_PORT",
        "MM_MCP_BEARER_TOKEN",
        "MM_MCP_PUBLIC_BASE_URL",
        "MM_MCP_MOUNT_PATH",
        "MM_MCP_PORT",
        "MM_MCP_SERVER_NAME",
        "MM_MCP_SSE_PATH",
        "MM_MCP_STATELESS_HTTP",
        "MM_MCP_STREAMABLE_HTTP_PATH",
        "MM_MCP_TRANSPORT",
    ):
        monkeypatch.delenv(key, raising=False)

    fake_dotenv = MagicMock()
    fake_dotenv.load_dotenv.return_value = True
    monkeypatch.setitem(sys.modules, "dotenv", fake_dotenv)

    settings = load_settings()

    assert settings.server_name == "my-moomoo"
    fake_dotenv.load_dotenv.assert_called_once_with(override=False)
    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is True


def test_load_settings_explicit_env_bypasses_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    bootstrap = MagicMock()
    monkeypatch.setattr(config, "_bootstrap_dotenv", bootstrap)

    settings = load_settings({"MM_MCP_TRANSPORT": "stdio", "MM_MCP_BEARER_TOKEN": "t"})

    assert settings.transport == "stdio"
    bootstrap.assert_not_called()


def test_load_settings_rejects_missing_bearer_token_for_sse() -> None:
    with pytest.raises(ValueError, match="MM_MCP_BEARER_TOKEN is required when transport is 'sse'"):
        load_settings({"MM_MCP_TRANSPORT": "sse"})


def test_load_settings_rejects_missing_bearer_token_for_streamable_http() -> None:
    with pytest.raises(
        ValueError,
        match=("MM_MCP_BEARER_TOKEN is required when transport is "
               "'streamable-http'"),
    ):
        load_settings({"MM_MCP_TRANSPORT": "streamable-http"})


def test_load_settings_allows_missing_bearer_token_for_stdio() -> None:
    settings = load_settings({"MM_MCP_TRANSPORT": "stdio"})
    assert settings.bearer_token is None


def test_missing_python_dotenv_does_not_break_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "dotenv", None)
    monkeypatch.setenv("MM_MCP_TRANSPORT", "stdio")
    monkeypatch.delenv("MM_MCP_BEARER_TOKEN", raising=False)

    with pytest.warns(UserWarning, match="python-dotenv is not installed"):
        settings = load_settings()

    assert settings.server_name == "my-moomoo"
    # Guard must remain False after ImportError so a retry can succeed
    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is False


def test_missing_dotenv_retry_after_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "dotenv", None)
    monkeypatch.setenv("MM_MCP_TRANSPORT", "stdio")
    monkeypatch.delenv("MM_MCP_BEARER_TOKEN", raising=False)

    with pytest.warns(UserWarning, match="python-dotenv is not installed"):
        load_settings()

    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is False

    # Now simulate dotenv being available
    fake_dotenv = MagicMock()
    monkeypatch.setitem(sys.modules, "dotenv", fake_dotenv)

    load_settings()

    fake_dotenv.load_dotenv.assert_called_once_with(override=False)
    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is True


def test_broken_dotenv_retry_after_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenDotenv:
        @staticmethod
        def load_dotenv(*args, **kwargs):
            raise RuntimeError("something went wrong")

    monkeypatch.setitem(sys.modules, "dotenv", BrokenDotenv)
    monkeypatch.setenv("MM_MCP_TRANSPORT", "stdio")
    monkeypatch.delenv("MM_MCP_BEARER_TOKEN", raising=False)

    with pytest.warns(UserWarning, match="python-dotenv is installed but broken"):
        load_settings()

    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is False

    # Now simulate the fix
    fake_dotenv = MagicMock()
    monkeypatch.setitem(sys.modules, "dotenv", fake_dotenv)

    load_settings()

    fake_dotenv.load_dotenv.assert_called_once_with(override=False)
    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is True


def test_existing_env_wins_over_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MM_MCP_SERVER_NAME", "process")
    monkeypatch.setenv("MM_MCP_TRANSPORT", "stdio")
    monkeypatch.setenv("MM_MCP_LOG_LEVEL", "INFO")

    fake_dotenv = MagicMock()
    fake_dotenv.load_dotenv.return_value = True
    monkeypatch.setitem(sys.modules, "dotenv", fake_dotenv)

    settings = load_settings()

    assert settings.server_name == "process"
    fake_dotenv.load_dotenv.assert_called_once_with(override=False)


def test_bootstrap_only_attempted_once(monkeypatch: pytest.MonkeyPatch) -> None:
    call_count = 0

    def counting_load_dotenv(*args, **kwargs):
        nonlocal call_count
        call_count += 1

    fake_dotenv = MagicMock()
    fake_dotenv.load_dotenv = counting_load_dotenv
    monkeypatch.setitem(sys.modules, "dotenv", fake_dotenv)
    monkeypatch.setenv("MM_MCP_TRANSPORT", "stdio")
    monkeypatch.delenv("MM_MCP_BEARER_TOKEN", raising=False)

    load_settings()
    assert call_count == 1
    assert config._DOTENV_BOOTSTRAP_ATTEMPTED is True

    load_settings()
    assert call_count == 1
