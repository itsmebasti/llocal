# ADR-0065: Agents reach the models through llocal

- Date: 2026-10-29
- Status: Accepted

## Context

An agent session's model was fixed at start: the agent talked to llama-swap directly with the model id llocal gave it.
The user wanted to switch the model of a running session the way a chat switches: pick another card, and the next
prompt goes to it, with a passive note that can be dismissed. OpenCode 1.19 has `POST /api/session/{id}/model`, but a
probe showed its TUI sends its own selected model with every prompt, so a switch made from outside never reaches the
next prompt; Claude Code has no such route at all.

## Decision

Agents get llocal's address as their model server: `http://127.0.0.1:7878/agent/<session>` (OpenCode's `baseURL`,
Claude Code's `ANTHROPIC_BASE_URL`). `relay_agent` reads each request, puts the session's current model into it,
passes it to llama-swap and streams the answer back unchanged, errors included. A card picked while the session is shown
sets a pending model; the next Enter typed in that terminal makes it current and the session's queue job follows, so
same-model riders and the idle hand-over keep working. A model the agent asks for itself (OpenCode lists every text and
coding model for its /models) becomes current as well. A switch to a model that reads less at once is refused: the agent
keeps counting its context with the size it started with, and llama-server would reject the longer requests.

The relay is PC-only; the phone server refuses `/agent/`.

## Consequences

- One mechanism for every agent, with no knowledge of each agent's own API.
- llocal sees every agent request, so the session's activity for the idle hand-over is exact.
- After a click switch OpenCode still shows the old model's name in its status line; the note and the model card say
  which model answers.
- The page shows the same note in a chat that already has answers when another model is picked.
