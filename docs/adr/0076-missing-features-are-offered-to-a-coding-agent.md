# ADR-0076: A feature llocal lacks is offered to a coding agent working on llocal itself

- Date: 2026-10-30
- Status: Accepted

## Context

The user asks the assistant for things llocal cannot do yet. llocal is the user's own app, its code is in a folder on
this PC, and coding agents run in llocal's terminal. The assistant's answer used to end with an explanation of what is
missing.

## Decision

The assistant calls `offer_feature` with the missing feature in one sentence. The page shows it with the button "Let a
coding agent add it", which posts to `/api/assistant/add-feature`: an agent session opens on llocal's own folder with the
first agent in `agents.yaml` and the coding model with the largest context that its benchmark does not keep from agents,
started with `ADD_FEATURE_PROMPT` (read `CLAUDE.md`, search the rest, make it a feature in `app/features.py` when a model should call it, build it with tests and docs,
commit).

## Rejected

- The assistant starting the agent session itself: it changes llocal's code, so the user's click starts it.
- The agent's default model: on 2026-10-30 OpenCode on Qwen 3.8 with 32k context outgrew it while reading the docs and stopped.
- An assistant session for it: those work on copies of the config files, not on the code.

## Consequences

- llocal grows from the user's requests, with every change committed and the working versions of ADR-0072 to fall back to.
- A small model that asks "shall I offer it?" in words instead of calling `offer_feature` needs a second turn.
