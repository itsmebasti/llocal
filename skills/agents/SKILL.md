---
name: Coding agents
description: Add, change or remove a coding agent (OpenCode, Claude Code, …): the programs that coding models' cards offer under "Open in".
---

# Coding agents

Read ASSISTANT.md in the llocal folder first: it explains the files and the entry format.

`agents.yaml` (also JSON) lists the coding agents that the chat list offers as "+ … session" entries. A click asks for a
project folder and opens the agent there in a terminal inside llocal, pointed at that model through llama-swap.

```json
"opencode": {
  "name": "OpenCode",
  "command": "opencode --model llocal/{model}",
  "env": { "OPENCODE_CONFIG": "{config_file}" },
  "config": { "provider": { "llocal": { "options": { "baseURL": "{llama_swap}/v1" }, "models": { "{model}": {} } } } }
}
```

- **`command`** runs in the project folder; **`env`** are the settings it starts with; **`config`** (optional) is written
  to a file for this model, and `{config_file}` is its path.
- Placeholders: `{model}` (the model's id), `{llama_swap}` (`http://127.0.0.1:8100`; OpenAI-style tools add `/v1`,
  Claude Code takes it as it is), `{config_file}`.
- **`mcp`**: how the shared MCP servers from `mcp.yaml` are handed over: `"opencode"` (inside its config file) or
  `"claude"` (as `--mcp-config`); leave it out for tools that take neither.
- Tools that speak the OpenAI API usually take a base URL, an API key (any value works) and a model name as settings.
- llama-swap's check only covers `models.yaml`; `agents.yaml` just has to stay valid JSON with the `agents` object.
