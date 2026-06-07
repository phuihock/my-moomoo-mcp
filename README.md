# my-moomoo

MCP server for Moomoo data reads.

## Project summary

`my-moomoo` exposes Moomoo market data, US options, and US account/order read data
as MCP tools.

It is read-first: no order placement, cancellation, or modification. The goal is
to make Moomoo data easier for AI agents by returning structured responses,
stable error handling, and resource-backed CSV links for large payloads.

## Comparison with the official Moomoo API skill

The official Moomoo API skill is a broad SDK/script assistant. It covers direct
Moomoo SDK usage, multi-market workflows, trading, crypto, option shorthand
parsing, and OpenD setup.

`my-moomoo` is narrower: a local MCP server that exposes Moomoo reads to AI agents.

### Overall comparison

| Dimension | `my-moomoo` | Official Moomoo API skill |
|---|---|---|
| Primary interface | MCP tools | SDK/scripts plus prompt guidance |
| Scope | Moomoo reads: market data, US options, US account/order reads | Broad Moomoo workflows, including trading and multi-market SDK use |
| Agent integration | Native MCP tool calls | Usually requires script orchestration or direct SDK steps |
| Response contract | Consistent JSON envelope | Depends on script/SDK output |
| Large payloads | MCP resource-backed CSV links | Usually returned into script output or caller-managed flow |
| Safety default | Read-first; no order placement | Can support trading actions |
| Deployment | Local service with `stdio`, SSE, or Streamable HTTP | Skill guidance; execution depends on user/client setup |
| Best fit | Structured, efficient AI-agent reads with bounded context | Broad SDK education, direct Moomoo usage, trading, and operational setup |

### What it solves

- Turns Moomoo reads into MCP tool calls, such as `get_market_snapshot`,
  `get_option_chain`, and `get_positions`, instead of shell commands or ad hoc
  SDK scripts.
- Returns a consistent JSON envelope, so clients can check `ok`, `data`, and
  `error` without parsing raw stdout.
- Keeps large option chains, historical candles, positions, orders, and fills out
  of the agent's working context. Heavy responses are stored as MCP resources and
  returned as links, so the model reads only the rows it needs instead of
  exploding context with unnecessary data.
- Works with MCP-native clients over `stdio`, SSE, or Streamable HTTP.
- Centralizes server-side behavior—symbol normalization, SDK wrapping,
  serialization, config validation, and CSV storage—in Python.
- Supports safer local deployment with bearer-token auth for HTTP transports and
  no order placement.
- Gives the companion skill a clear contract for envelope checking, error
  handling, summarization, and privacy discipline.

### When to use each

Use `my-moomoo` when you want a local MCP server for Moomoo market, US options, and
US account/order reads.

Use the official Moomoo API skill when you need direct SDK guidance, broader
markets, trading actions, crypto, option shorthand parsing, or OpenD setup help.

### Tradeoffs

`my-moomoo` is stronger for structured MCP reads, predictable responses,
resource-backed payloads, and safer defaults. It is weaker for broad market
coverage, direct SDK education, trading, crypto, and natural-language option
shorthand parsing.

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
- `MM_MCP_SERVER_NAME` (default: `my-moomoo`)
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
MM_MCP_SERVER_NAME=my-moomoo
MM_MCP_LOG_LEVEL=DEBUG
MM_MCP_MOOMOO_HOST=127.0.0.1
MM_MCP_MOOMOO_PORT=11111
MM_MCP_BEARER_TOKEN=<replace-with-a-strong-random-token>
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
my-moomoo
# or explicitly:
MM_MCP_TRANSPORT=stdio my-moomoo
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
my-moomoo
# or
python -m mm_mcp
```

## Test

```bash
pytest
ruff check .
```
