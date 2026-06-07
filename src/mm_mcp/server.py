"""MCP server entrypoint with Moomoo SDK support, bearer auth, and health check."""

from __future__ import annotations

import logging
import logging.config
from contextlib import asynccontextmanager
from copy import deepcopy
from types import MethodType
from typing import Any

from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from mm_mcp.config import Settings, load_settings
from mm_mcp.moomoo_service import MoomooService
from mm_mcp.store import get
from mm_mcp.tools import register_tools

logger = logging.getLogger(__name__)


def _make_healthz_handler():
    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "service": "my-moomoo"})

    return healthz


class BearerAuthMiddleware:
    """Starlette middleware that checks ``Authorization: Bearer <token>``.

    If ``token`` is ``None`` or empty, authentication is disabled.
    The ``/healthz`` path is always allowed.
    """

    def __init__(self, app: Any, token: str | None = None) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if not self.token:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path == "/healthz":
            await self.app(scope, receive, send)
            return

        from starlette.datastructures import Headers

        headers = Headers(scope=scope)
        auth_header = headers.get("authorization", "")

        if not auth_header.startswith("Bearer "):
            response = JSONResponse(
                {
                    "ok": False,
                    "error": {
                        "code": "AUTH_REQUIRED",
                        "message": "Missing or malformed Authorization header",
                    },
                },
                status_code=401,
            )
            await response(scope, receive, send)
            return

        provided_token = auth_header[len("Bearer "):].strip()
        if provided_token != self.token:
            response = JSONResponse(
                {
                    "ok": False,
                    "error": {"code": "AUTH_REQUIRED", "message": "Invalid bearer token"},
                },
                status_code=401,
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def create_server(
    settings: Settings | None = None,
    service: MoomooService | None = None,
) -> FastMCP:
    """Build a configured MCP server without starting it."""
    resolved_settings = settings or load_settings()
    owns_service = service is None
    resolved_service = service or MoomooService(
        host=resolved_settings.moomoo_host,
        port=resolved_settings.moomoo_port,
    )

    @asynccontextmanager
    async def lifespan(_app: FastMCP):
        async with resolved_service:
            yield {}

    app = FastMCP(
        resolved_settings.server_name,
        log_level=resolved_settings.log_level,
        lifespan=lifespan,
        host=resolved_settings.host,
        port=resolved_settings.port,
        mount_path=resolved_settings.mount_path,
        sse_path=resolved_settings.sse_path,
        message_path=resolved_settings.message_path,
        stateless_http=resolved_settings.stateless_http,
        streamable_http_path=resolved_settings.streamable_http_path,
    )

    # Store service reference so patching can access it
    app._mm_mcp_service = resolved_service  # type: ignore[attr-defined]
    app._mm_mcp_owns_service = owns_service  # type: ignore[attr-defined]

    register_tools(app, resolved_service, resolved_settings)

    # ── Resource handlers (stored CSV results) ────────────────────

    def _make_resource_handler(prefix: str):
        def handler(result_id: str) -> str:
            stored = get(result_id, resource_prefix=prefix)
            if stored is None:
                raise ValueError(f"{prefix} result {result_id!r} not found or expired")
            return stored.csv_text
        handler.__name__ = f"get_stored_{prefix.replace('-', '_')}"
        return handler

    _RESOURCE_PREFIXES = [
        "option-chain",
        "historical-candles",
        "positions",
        "open-orders",
        "order-fills",
        "historical-orders",
        "historical-fills",
    ]

    for prefix in _RESOURCE_PREFIXES:
        app.resource(
            f"mm://{prefix}/{{result_id}}",
            name=f"Stored {prefix} CSV",
            description=f"Retrieve a previously stored {prefix} result as CSV.",
            mime_type="text/csv",
        )(_make_resource_handler(prefix))

    # Keep reference for lifespan cleanup
    app._mm_mcp_settings = resolved_settings  # type: ignore[attr-defined]
    return app


def _build_sse_app(app: FastMCP) -> FastMCP:
    """Patch the SSE app to include CORS and bearer-auth middleware."""
    original_sse_app = app.sse_app

    def patched_sse_app(mount_path: str | None = None):
        starlette_app = original_sse_app(mount_path)
        starlette_app = _apply_middleware(starlette_app, app)
        return starlette_app

    app.sse_app = patched_sse_app  # type: ignore[method-assign]
    return app


def _build_streamable_http_app(app: FastMCP) -> FastMCP:
    """Patch the streamable HTTP app to include CORS and bearer-auth middleware."""
    original_app = app.streamable_http_app

    def patched_app():
        starlette_app = original_app()
        starlette_app = _apply_middleware(starlette_app, app)
        return starlette_app

    app.streamable_http_app = patched_app  # type: ignore[method-assign]
    return app


def _apply_middleware(starlette_app: Starlette, app: FastMCP) -> Starlette:
    """Apply CORS and bearer auth middleware (and /healthz) to a Starlette app."""
    settings: Settings = getattr(app, "_mm_mcp_settings", None) or load_settings()

    # Add /healthz route
    healthz_route = Route("/healthz", endpoint=_make_healthz_handler())

    # Bearer auth middleware
    auth_middleware = Middleware(
        BearerAuthMiddleware,
        token=settings.bearer_token,
    )

    middlewares = [
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
            allow_credentials=True,
        ),
        auth_middleware,
    ]

    # Merge existing middleware + new ones, deduplicating
    existing_mw = list(starlette_app.user_middleware)
    existing_cls_set = {m.cls for m in existing_mw}
    for m in middlewares:
        if m.cls not in existing_cls_set:
            existing_mw.append(m)
            existing_cls_set.add(m.cls)

    routes = list(starlette_app.routes)
    if not any(r.path == "/healthz" for r in routes):
        routes.append(healthz_route)

    return Starlette(
        debug=starlette_app.debug,
        routes=routes,
        middleware=existing_mw,
        lifespan=starlette_app.router.lifespan_context,
    )


def _warn_if_auth_disabled(settings: Settings) -> None:
    if settings.transport not in {"sse", "streamable-http"}:
        return
    if settings.bearer_token:
        return

    logger.warning(
        "%s transport is starting without MM_MCP_BEARER_TOKEN; unauthenticated access is allowed.",
        settings.transport,
    )


def _build_log_config(settings: Settings) -> dict[str, Any]:
    import uvicorn.config

    log_config = deepcopy(uvicorn.config.LOGGING_CONFIG)
    log_config["root"] = {
        "handlers": ["default"],
        "level": settings.log_level,
    }
    log_config["loggers"]["mm_mcp"] = {
        "handlers": ["default"],
        "level": settings.log_level,
        "propagate": False,
    }
    log_config["loggers"]["uvicorn"]["level"] = settings.log_level
    log_config["loggers"]["uvicorn.error"]["level"] = settings.log_level
    log_config["loggers"]["uvicorn.access"]["level"] = settings.log_level
    return log_config


def _configure_logging(settings: Settings) -> None:
    logging.config.dictConfig(_build_log_config(settings))


def _patch_http_logging(server: FastMCP, settings: Settings) -> None:
    import uvicorn

    log_config = _build_log_config(settings)

    async def run_sse_async_with_logging(self: FastMCP, mount_path: str | None = None) -> None:
        starlette_app = self.sse_app(mount_path)
        config = uvicorn.Config(
            starlette_app,
            host=self.settings.host,
            port=self.settings.port,
            log_level=self.settings.log_level.lower(),
            log_config=log_config,
        )
        await uvicorn.Server(config).serve()

    async def run_streamable_http_async_with_logging(self: FastMCP) -> None:
        starlette_app = self.streamable_http_app()
        config = uvicorn.Config(
            starlette_app,
            host=self.settings.host,
            port=self.settings.port,
            log_level=self.settings.log_level.lower(),
            log_config=log_config,
        )
        await uvicorn.Server(config).serve()

    if settings.transport == "sse" and hasattr(server, "run_sse_async"):
        server.run_sse_async = MethodType(run_sse_async_with_logging, server)  # type: ignore[method-assign]
    elif settings.transport == "streamable-http" and hasattr(server, "run_streamable_http_async"):
        server.run_streamable_http_async = MethodType(  # type: ignore[method-assign]
            run_streamable_http_async_with_logging,
            server,
        )


def run_server(settings: Settings | None = None) -> None:
    """Create the server, run it, and release owned resources."""
    resolved_settings = settings or load_settings()
    _configure_logging(resolved_settings)
    _warn_if_auth_disabled(resolved_settings)
    server = create_server(settings=resolved_settings)

    if resolved_settings.transport == "sse" and hasattr(server, "sse_app"):
        _build_sse_app(server)
    elif resolved_settings.transport == "streamable-http" and hasattr(
        server, "streamable_http_app"
    ):
        _build_streamable_http_app(server)

    if resolved_settings.transport in {"sse", "streamable-http"}:
        _patch_http_logging(server, resolved_settings)

    server.run(
        transport=resolved_settings.transport,
        mount_path=resolved_settings.mount_path,
    )


def main() -> None:
    run_server()


if __name__ == "__main__":
    main()
