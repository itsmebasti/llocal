# ADR-0062: Agents, not coding harnesses

- Date: 2026-10-29
- Status: Accepted

## Context

OpenCode and Claude Code were first named "coding harnesses", llocal being the harness. Since then they run inside llocal's
terminal as sessions (ADR-0044, 0089, 0051), the assistant became such a session too (ADR-0061), and a video agent is on
the horizon. The user looks at all of them as one thing: an agent — a model working on its own with tools — and asked
that renames go all the way through instead of leaving the old name in the code.

## Decision

The word is **agent**, in the interface, the docs and the code: `agents.yaml` with the key `agents`, `/api/agents`,
`/api/agent-sessions`, `agent-sessions.json` with `agent` and `agentSession`, the `agents` scope of a tool server in
`mcp.yaml`, the job kind `agent`, `skills/agents`, `AGENTS`, `load_agents`, `agent_command`. An **agent
session** is an agent running in the terminal. The program's own name (OpenCode, Claude Code) stays what the user sees
on the "+ …" entries. The assistant's own names do not say "agent" (`ASSISTANT_TASK`, `assistant-opencode.json`,
`/api/assistant/session` for the terminal session).

Files on disk from before are renamed once at start (`rename_harnesses_to_agents` in `app/setup.py`): `harnesses.yaml`,
`harness-sessions.json`, the `harnesses` folder, and the `harnesses` key of every tool server in `mcp.yaml`. The ADRs
before this one keep the old word; they are history.

## Consequences

- One word for the assistant, the coding agents and the special agents to come; "harness" is gone from the current
  texts and code.
- Anyone with an old data folder gets it migrated silently; a saved session keeps working.
