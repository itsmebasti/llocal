# ADR-0070: The assistant, in the code too

- Date: 2026-10-30
- Status: Accepted

## Context

An earlier decision gave the config-editing agent the user's name, **the assistant**, in everything the user reads, and kept
"maintainer" in the code, the routes, the instructions file and the skills, as the code keeps `chat` for a session. The
old name still reached the user: a tool agents call through llocal's tool server was named after it,
and so was the ☰ panel. The user had asked for renames to go all the way through (ADR-0062) and considers llocal a private
project whose names can change at any time.

## Decision

The word is **assistant** everywhere: `app/assistant_work.py` (work copies, agents, downloads), `ASSISTANT.md`,
`/api/assistant/...`, `llocal.py assistant-apply`, the `assistant-work` folder, `assistant: true` on a saved session,
and the assistant chat's action `start_assistant_session`. The skills are named after what they edit: `models`, `agents`, `tool-servers`. The panel is **Settings**. The
old ADRs and the eval document copied from them use the new names as well.

Files on disk from before are renamed once at start (`rename_old_assistant_files` in `app/setup.py`): the `maintain` key
of saved sessions, the work folder, and the old OpenCode config.

## Consequences

- No name is kept for compatibility; a rename changes code, files, routes, data on disk and the old records together.
- The assistant chat's action and the panel name changed, which the prompt evals check on a real model.
