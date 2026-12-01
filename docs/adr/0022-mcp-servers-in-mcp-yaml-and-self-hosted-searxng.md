# ADR-0022: MCP servers in mcp.yaml, web search through a self-hosted SearXNG

- Date: 2026-10-27
- Status: Accepted

## Context

The user wanted local models to search the web, in llocal's chat and in the coding harnesses, with a self-hosted engine. The harnesses did not pick up any MCP servers by themselves. Options for search were SearXNG, Whoogle (Google only, slowing development), YaCy (own index, much weaker results), LibreY/4get (smaller projects) and Perplexica (a full app that runs SearXNG underneath). Every MCP server adds its tool descriptions to every request, which matters with 32k to 40k contexts.

## Decision

- Search runs on SearXNG in Docker, reachable only on `127.0.0.1:8888`, with JSON output enabled. It is the most mature option, has a JSON API and ready MCP servers, and Docker was already on the machine.
- `mcp.yaml` is the shared list of MCP servers. Each entry is a start command (through `npx`, pinned to an exact version) with two switches: `chat` and harnesses. Search and page reading (`mcp-searxng`) are on for both; the browser (Chrome DevTools MCP) is for harnesses only, because its 32 tools take about 8,000 tokens of every chat request.
- llocal contains a minimal stdio MCP client and a tool loop for its chat, behind a "Tools" switch that is on by default. Each tool call shows folded in the answer.
- The harness launchers hand the same servers to OpenCode (inside its generated config) and Claude Code (`--mcp-config`).
- No GitHub MCP: the `gh` command line is installed and logged in, and harnesses can run it directly. Database servers are added per project in the harness.

## Consequences

- Searches leave the machine (SearXNG asks Google, DuckDuckGo and others) without the user's accounts or cookies, also during a private session.
- A search MCP is enough for a local model to research; heavy servers stay out of the chat.
- A broken `mcp.yaml` entry only shows when that server is first used.
