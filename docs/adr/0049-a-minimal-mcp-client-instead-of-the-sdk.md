# ADR-0049: A minimal MCP client of llocal's own instead of the MCP SDK

- Date: 2026-10-27 (recorded 2026-10-29)
- Status: Accepted

## Context

The tool servers of ADR-0022 speak MCP over stdio: JSON-RPC 2.0, one JSON message per line. llocal's chat needs three calls from them: `initialize`, `tools/list` and `tools/call`. The official Python SDK brings asyncio, pydantic and a dozen packages into an app that is otherwise the standard library plus pywebview and pywinpty, and llocal's server is threads, not asyncio.

## Decision

`class McpServer` in `app/mcp.py`, about 45 lines, is the whole client. It starts the server through `cmd /c` (the `npx` launchers are `.cmd` files), sends `initialize` and `notifications/initialized` once and keeps the tool list; each request gets the next id under a lock and the reader takes lines until the answer with that id arrives; `call` returns the text parts of a `tools/call` result joined by newlines; `stop` kills the process tree. Nothing else of the protocol: no HTTP transport, no notifications from the server, no resources or prompts.

## Consequences

- No new dependency; the client is read in one screen.
- A server that writes anything but JSON lines to its stdout breaks the reader, and its stderr is dropped, so a misbehaving server shows only as "ended".
- Servers that offer only the HTTP transport cannot be used.
- One call at a time per server; the chat's tool loop is sequential anyway.
- When a server insists on a newer protocol version, the version string in `initialize` is the only thing to change.
