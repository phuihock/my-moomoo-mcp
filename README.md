# mm-mcp

Minimal Python scaffold for a Moomoo MCP server.

## Principles

- Simple is better than complex.
- Readability counts.
- Keep modules small, functions focused, and side effects contained.

## Setup

```bash
python -m pip install -e .[dev]
```

> `python-dotenv` is a required dependency and is installed automatically.

## Environment

- `MM_MCP_HOST` (default: `127.0.0.1`) — listen address for SSE/HTTP
- `MM_MCP_LOG_LEVEL` (default: `INFO`)
- `MM_MCP_MESSAGE_PATH` (default: `/messages/`) — POST endpoint path for SSE
- `MM_MCP_MOOMOO_HOST` (default: `127.0.0.1`) — moomoo OpenD host
- `MM_MCP_MOOMOO_PORT` (default: `11111`) — moomoo OpenD port
- `MM_MCP_BEARER_TOKEN` (optional) — Bearer token for MCP HTTP endpoint auth
- `MM_MCP_MOUNT_PATH` (default: `/`) — base mount path for SSE app
- `MM_MCP_PORT` (default: `8000`) — listen port for SSE/HTTP
- `MM_MCP_SERVER_NAME` (default: `mm-mcp`)
- `MM_MCP_SSE_PATH` (default: `/sse`) — SSE endpoint path
- `MM_MCP_STATELESS_HTTP` (default: `true`) — disable Streamable HTTP session affinity so clients do not need to resend `Mcp-Session-Id`
- `MM_MCP_STREAMABLE_HTTP_PATH` (default: `/mcp`) — Streamable HTTP endpoint path
- `MM_MCP_TRANSPORT` (default: `stdio`, see [Transport choices](#transport-choices) below)
- The server will read a `.env` file in the project root at startup
  (requires `python-dotenv`, which is installed by default).
- Environment variables set in your shell always take priority over
  values in a `.env` file.

### `.env` example

```
MM_MCP_SERVER_NAME=my-server
MM_MCP_LOG_LEVEL=DEBUG
MM_MCP_MOOMOO_HOST=127.0.0.1
MM_MCP_MOOMOO_PORT=11111
MM_MCP_BEARER_TOKEN=my-token
```

SSE transport example:

```
MM_MCP_TRANSPORT=sse
MM_MCP_HOST=0.0.0.0
MM_MCP_PORT=8080
```

## Transport choices

`MM_MCP_TRANSPORT` selects how the server talks to MCP clients.

| Transport | Config value | Status |
|---|---|---|
| **stdio** | `stdio` (default) | **Available** |
| **SSE** (Server-Sent Events) | `sse` | **Available** |
| **Streamable HTTP** | `streamable-http` | **Available** |

### `stdio` (default)

Runs over standard input and output — ideal for local CLI tools and
process-based MCP hosts (e.g. VS Code or `mcp-cli`).

```bash
mm-mcp
# or explicitly:
MM_MCP_TRANSPORT=stdio mm-mcp
```

### Adding a transport

To add a new transport, update the allowed transports list in
[`src/mm_mcp/config.py`](src/mm_mcp/config.py) and pass the new transport
name when starting the server. For HTTP-based transports in production,
consider placing a reverse proxy (e.g. nginx, Caddy) in front to handle
TLS termination and authentication.

### Streamable HTTP behavior

Streamable HTTP runs in stateless mode by default. This avoids `400 Bad Request`
failures from clients that do not preserve the `Mcp-Session-Id` header between
requests. If your client supports stateful sessions and you want to require
session affinity, set:

```bash
MM_MCP_TRANSPORT=streamable-http
MM_MCP_STATELESS_HTTP=false
```

## Run

```bash
mm-mcp
# or
python -m mm_mcp
```

## Client examples

[`examples/client.py`](examples/client.py) shows how to call each tool with
effective narrowing parameters to keep payloads manageable.

```bash
python -m examples.client
```

Highlights:
- **Batch symbols** — `get_market_snapshot` and `get_stock_quote` accept
  multiple symbols; limit to 10 per call.
- **Control depth** — `get_order_book` defaults to 10 levels; use 5 for a
  lighter response.
- **Date ranges + ktype** — `get_historical_candles` is the heaviest endpoint.
  Use `K_DAY`/`K_WEEK` for broad ranges, supply explicit `start`/`end`, and
  cap with `limit`.
- **Narrow option chains** — `get_option_chain` supports `option_type`,
  `option_cond_type`, `start`/`end`, and a `filters` dict with
  per-field min/max on implied volatility, delta, gamma, theta, vega, rho,
  open interest, and volume.
- **Scope account calls** — Use `trd_env='SIMULATE'` first, filter by
  `symbol`, and always set `start`/`end` for historical queries.
- **Parse with Python** — After receiving data, use a code tool or
  `pandas.DataFrame` to extract only the fields you need rather than
  asking the model to inspect the full payload.

## Test

```bash
pytest
ruff check .
```
