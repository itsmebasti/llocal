# ADR-0037: The llocal assistant as a pinned chat

- Date: 2026-10-28
- Status: Accepted

## Context

The assistant bar, an input bar at the top of the app, had no history and no normal chat functions, and took screen space on the phone. The user asked for the assistant to be a pinned chat with regular interfacing options.

## Decision

The assistant is the pinned chat `assistant` at the top of the chat list. It uses the normal chat path (`/api/chat` with that session id) with its own system prompt (`WIKI.md`, the live model list, digests of the other chats). Its actions are saved with the answer and run by the page that asked, so a request from the phone acts on the phone. Earlier actions (and later the assistant's outcomes) are fed back as records like `[You did: …]` at the start of the next user message, not inside the assistant's own earlier answer, and the instructions say such lines are records and must never be written; a model had copied them as its answer instead of acting. The chat digests in its system prompt leave out the assistant chat itself. The top bar was removed. Its system prompt keeps the stable part first and the live figures last, so the stable part can hit the model's cache between turns.

## Consequences

- The assistant has history and goes through the queue like any chat.
- Requests to set something up are handed to an assistant session (ADR-0061), except finding, adding or removing a model (ADR-0086).
