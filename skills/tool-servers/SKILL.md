---
name: Tool servers
description: Add, change or remove an MCP server: a program that gives the chat model and the coding agents tools such as web search or video rendering.
---

# Tool servers

Read ASSISTANT.md in the llocal folder first: it explains the files and the entry format.

`mcp.yaml` (JSON) lists the MCP servers, programs that give models tools such as web search:

```json
"search": {
  "name": "Web search and page reading (SearXNG)",
  "command": "npx",
  "args": ["-y", "mcp-searxng@2.6.0"],
  "env": { "SEARXNG_URL": "http://127.0.0.1:8888" },
  "container": "llocal-searxng",
  "chat": true,
  "agents": true
}
```

- `command` and `args` start the server (stdio); llocal runs it through `cmd /c`, so `npx` works.
- `container`: the Docker container the server needs (here the SearXNG search engine). llocal starts it with `docker start` when
  llocal starts and stops it when llocal closes; the container itself is created once, by hand or in an assistant session.
- `chat`: llocal's own chat may use it ("Tools" ticked). Every tool's description goes along with every request, so keep
  the chat's list small: a 32k context fills quickly (the browser server alone is about 8,000 tokens).
- `agents`: tools in `agents.yaml` with `"mcp": "opencode"` or `"mcp": "claude"` get it when launched.
- A server that is installed in a folder rather than fetched by `npx` starts with `"command": "node"` and the full path of
  its script in `args`, for example Kinetograph (video rendering, 14 tools, about 4,500 tokens: coding agents only):
  `"command": "node", "args": ["%LOCALAPPDATA%/kinetograph/node_modules/kinetograph/dist/cli.js", "mcp"]`.
- Pin package versions (`name@version`).
- Servers that need a project's details (a database, an issue tracker) belong in that project's own agent config,
  not here; the agent can add them itself when asked (`claude mcp add …`, or OpenCode's project config).
- llama-swap's check only covers `models.yaml`; `mcp.yaml` just has to stay valid JSON with the `servers` object.
