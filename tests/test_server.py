"""Tests for server.py — lifespan, auth middleware, CORS patching, tool count."""

from __future__ import annotations

import asyncio

import pytest

from mm_mcp import server as server_module
from mm_mcp.config import Settings
from mm_mcp.server import create_server

# ════════════════════════════════════════════════════════════════════
# Helpers
# ════════════════════════════════════════════════════════════════════


class FakeMoomooService:
    """Minimal mock that tracks open/close."""

    def __init__(self) -> None:
        self.opened = False
        self.closed = False

    async def __aenter__(self):
        self.opened = True
        return self

    async def __aexit__(self, *args):
        self.closed = True

    def _make_ok(self, data):
        return {"ok": True, "data": data, "error": None}


async def _run_lifespan(server) -> None:
    async with server._mcp_server.lifespan(server._mcp_server):
        pass


# ════════════════════════════════════════════════════════════════════
# create_server tests
# ════════════════════════════════════════════════════════════════════


def test_create_server_registers_17_tools() -> None:
    settings = Settings(
        server_name="demo",
        transport="stdio",
        log_level="INFO",
    )
    service = FakeMoomooService()
    server = create_server(settings=settings, service=service)
    tools = asyncio.run(server.list_tools())
    assert len(tools) == 17


def test_create_server_passes_host_port_paths_to_fastmcp(monkeypatch) -> None:
    init_kwargs = {}

    class FakeFastMCP:
        def __init__(self, *args, **kwargs):
            nonlocal init_kwargs
            init_kwargs = kwargs

        def list_tools(self):
            return []

        def resource(self, uri_pattern, **kwargs):
            """Fake decorator that returns a no-op decorator."""
            def decorator(fn):
                return fn
            return decorator

    monkeypatch.setattr(server_module, "FastMCP", FakeFastMCP)
    monkeypatch.setattr(
        server_module,
        "register_tools",
        lambda *args, **kwargs: None,
    )

    settings = Settings(
        server_name="custom",
        transport="sse",
        log_level="INFO",
        host="0.0.0.0",
        port=9090,
        mount_path="/api",
        sse_path="/events",
        message_path="/msg/",
        stateless_http=False,
        streamable_http_path="/mcp",
    )
    create_server(settings=settings)

    assert init_kwargs["host"] == "0.0.0.0"
    assert init_kwargs["port"] == 9090
    assert init_kwargs["mount_path"] == "/api"
    assert init_kwargs["sse_path"] == "/events"
    assert init_kwargs["message_path"] == "/msg/"
    assert init_kwargs["stateless_http"] is False
    assert init_kwargs["streamable_http_path"] == "/mcp"


def test_create_server_opens_service_on_lifespan() -> None:
    service = FakeMoomooService()
    server = create_server(
        settings=Settings(server_name="demo", transport="stdio", log_level="INFO"),
        service=service,
    )
    assert service.opened is False
    asyncio.run(_run_lifespan(server))
    assert service.opened is True
    assert service.closed is True


# ════════════════════════════════════════════════════════════════════
# run_server test
# ════════════════════════════════════════════════════════════════════


def test_run_server_invokes_server_run(monkeypatch) -> None:
    class FakeServer:
        def __init__(self) -> None:
            self.run_calls = []

        def run(self, *, transport: str, mount_path: str = "/") -> None:
            self.run_calls.append((transport, mount_path))

    fake_server = FakeServer()

    def fake_create(settings=None, service=None):
        return fake_server

    monkeypatch.setattr(
        server_module,
        "load_settings",
        lambda: Settings(server_name="demo", transport="stdio", log_level="INFO"),
    )
    monkeypatch.setattr(server_module, "create_server", fake_create)
    monkeypatch.setattr(server_module, "_configure_logging", lambda settings: None)

    server_module.run_server()

    assert fake_server.run_calls == [("stdio", "/")]


def test_run_server_logs_warning_when_sse_auth_is_disabled(monkeypatch, caplog) -> None:
    class FakeServer:
        def run(self, *, transport: str, mount_path: str = "/") -> None:
            return None

    monkeypatch.setattr(server_module, "create_server", lambda settings=None, service=None: FakeServer())
    monkeypatch.setattr(server_module, "_configure_logging", lambda settings: None)
    caplog.set_level("WARNING", logger="mm_mcp.server")

    server_module.run_server(
        Settings(server_name="demo", transport="sse", log_level="INFO", bearer_token=None)
    )

    assert (
        "sse transport is starting without MM_MCP_BEARER_TOKEN; unauthenticated access is allowed."
        in caplog.text
    )


def test_run_server_logs_warning_when_streamable_http_auth_is_disabled(
    monkeypatch, caplog
) -> None:
    class FakeServer:
        def __init__(self) -> None:
            self.streamable_http_app = object()

        def run(self, *, transport: str, mount_path: str = "/") -> None:
            return None

    monkeypatch.setattr(server_module, "create_server", lambda settings=None, service=None: FakeServer())
    monkeypatch.setattr(server_module, "_build_streamable_http_app", lambda server: server)
    monkeypatch.setattr(server_module, "_configure_logging", lambda settings: None)
    caplog.set_level("WARNING", logger="mm_mcp.server")

    server_module.run_server(
        Settings(
            server_name="demo",
            transport="streamable-http",
            log_level="INFO",
            bearer_token=None,
        )
    )

    assert (
        "streamable-http transport is starting without MM_MCP_BEARER_TOKEN; "
        "unauthenticated access is allowed."
    ) in caplog.text


def test_run_server_does_not_log_warning_when_auth_is_configured(monkeypatch, caplog) -> None:
    class FakeServer:
        def __init__(self) -> None:
            self.streamable_http_app = object()

        def run(self, *, transport: str, mount_path: str = "/") -> None:
            return None

    monkeypatch.setattr(server_module, "create_server", lambda settings=None, service=None: FakeServer())
    monkeypatch.setattr(server_module, "_build_streamable_http_app", lambda server: server)
    monkeypatch.setattr(server_module, "_configure_logging", lambda settings: None)
    caplog.set_level("WARNING", logger="mm_mcp.server")

    server_module.run_server(
        Settings(
            server_name="demo",
            transport="streamable-http",
            log_level="INFO",
            bearer_token="secret",
        )
    )

    assert "MM_MCP_BEARER_TOKEN" not in caplog.text


def test_build_log_config_uses_consistent_default_formatter() -> None:
    config = server_module._build_log_config(
        Settings(server_name="demo", transport="streamable-http", log_level="WARNING")
    )

    assert config["root"] == {"handlers": ["default"], "level": "WARNING"}
    assert config["loggers"]["mm_mcp"] == {
        "handlers": ["default"],
        "level": "WARNING",
        "propagate": False,
    }
    assert config["formatters"]["default"]["fmt"] == "%(levelprefix)s %(message)s"
    assert config["loggers"]["uvicorn"]["level"] == "WARNING"
    assert config["loggers"]["uvicorn.error"]["level"] == "WARNING"
    assert config["loggers"]["uvicorn.access"]["level"] == "WARNING"


# ════════════════════════════════════════════════════════════════════
# Bearer auth middleware tests
# ════════════════════════════════════════════════════════════════════


def _make_auth_handler(token="my-token"):
    """Helper to create the auth middleware and a simple test app."""
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    async def ok_handler(request):
        return JSONResponse({"ok": True})

    routes = [
        Route("/mcp", endpoint=ok_handler, methods=["GET", "POST"]),
        Route("/healthz", endpoint=ok_handler, methods=["GET"]),
    ]

    app = Starlette(
        routes=routes,
        middleware=[Middleware(server_module.BearerAuthMiddleware, token=token)],
    )
    return app


# Use httpx's AsyncClient to test ASGI apps
@pytest.mark.anyio
async def test_auth_middleware_allows_with_valid_token():
    app = _make_auth_handler("my-token")

    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/mcp", headers={"Authorization": "Bearer my-token"})
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}


@pytest.mark.anyio
async def test_auth_middleware_rejects_missing_token():
    app = _make_auth_handler("my-token")

    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/mcp")
        assert resp.status_code == 401
        payload = resp.json()
        assert payload["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.anyio
async def test_auth_middleware_rejects_wrong_token():
    app = _make_auth_handler("my-token")

    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/mcp", headers={"Authorization": "Bearer wrong-token"})
        assert resp.status_code == 401
        payload = resp.json()
        assert payload["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.anyio
async def test_healthz_accessible_without_token():
    app = _make_auth_handler("my-token")

    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/healthz")
        assert resp.status_code == 200


@pytest.mark.anyio
async def test_auth_disabled_when_token_none():
    """When bearer_token is None, auth should be disabled."""
    app = _make_auth_handler(token=None)

    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/mcp")
        assert resp.status_code == 200


# ════════════════════════════════════════════════════════════════════
# CORS patching tests
# ════════════════════════════════════════════════════════════════════


class TestCorsPatches:
    """Tests for CORS + auth middleware patching functions."""

    def test_build_sse_app_adds_middleware(self) -> None:
        settings = Settings(
            server_name="cors-sse",
            transport="sse",
            log_level="INFO",
        )
        service = FakeMoomooService()
        server = create_server(settings=settings, service=service)

        server_module._build_sse_app(server)
        patched_app = server.sse_app("/")

        from starlette.middleware.cors import CORSMiddleware

        middleware_cls = [m.cls for m in patched_app.user_middleware]
        assert CORSMiddleware in middleware_cls

    def test_build_streamable_http_app_adds_middleware(self) -> None:
        settings = Settings(
            server_name="cors-http",
            transport="streamable-http",
            log_level="INFO",
        )
        service = FakeMoomooService()
        server = create_server(settings=settings, service=service)

        server_module._build_streamable_http_app(server)
        patched_app = server.streamable_http_app()

        from starlette.middleware.cors import CORSMiddleware

        middleware_cls = [m.cls for m in patched_app.user_middleware]
        assert CORSMiddleware in middleware_cls

    def test_build_sse_app_adds_healthz(self) -> None:
        settings = Settings(
            server_name="healthz-sse",
            transport="sse",
            log_level="INFO",
        )
        service = FakeMoomooService()
        server = create_server(settings=settings, service=service)

        server_module._build_sse_app(server)
        patched_app = server.sse_app("/")

        paths = [r.path for r in patched_app.routes]
        assert "/healthz" in paths

    def test_build_streamable_http_app_adds_healthz(self) -> None:
        settings = Settings(
            server_name="healthz-http",
            transport="streamable-http",
            log_level="INFO",
        )
        service = FakeMoomooService()
        server = create_server(settings=settings, service=service)

        server_module._build_streamable_http_app(server)
        patched_app = server.streamable_http_app()

        paths = [r.path for r in patched_app.routes]
        assert "/healthz" in paths

    def test_run_server_triggers_sse_patch(self, monkeypatch) -> None:
        class FakeServer:
            def __init__(self) -> None:
                self.run_calls = []

            def run(self, **kwargs) -> None:
                self.run_calls.append(kwargs)

        fake_server = FakeServer()
        monkeypatch.setattr(
            server_module,
            "create_server",
            lambda settings=None, service=None: fake_server,
        )
        monkeypatch.setattr(
            server_module,
            "load_settings",
            lambda: Settings(
                server_name="demo",
                transport="sse",
                log_level="INFO",
                bearer_token="secret",
            ),
        )

        server_module.run_server()

        assert fake_server.run_calls == [{"transport": "sse", "mount_path": "/"}]

    def test_run_server_triggers_streamable_http_patch(self, monkeypatch) -> None:
        class FakeServer:
            def __init__(self) -> None:
                self.run_calls = []

            def run(self, **kwargs) -> None:
                self.run_calls.append(kwargs)

        fake_server = FakeServer()
        monkeypatch.setattr(
            server_module,
            "create_server",
            lambda settings=None, service=None: fake_server,
        )
        monkeypatch.setattr(
            server_module,
            "load_settings",
            lambda: Settings(
                server_name="demo",
                transport="streamable-http",
                log_level="INFO",
                bearer_token="secret",
            ),
        )

        server_module.run_server()

        assert fake_server.run_calls == [
            {"transport": "streamable-http", "mount_path": "/"}
        ]
