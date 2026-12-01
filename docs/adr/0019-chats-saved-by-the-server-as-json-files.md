# ADR-0019: Chats saved by the server as JSON files

- Date: 2026-10-27
- Status: Accepted

## Context

Chats lived only in the page. During a test, a request went to the user's running llocal instead of a test copy, swapped out the loaded model and lost the open conversation. The user also asked how context works when switching models: models remember nothing between requests, and one model cannot use another's internal cache.

## Decision

Chats are sessions saved by the server in `%LOCALAPPDATA%\llocal\chats`, listed on the right with "+ New chat". Switching the model keeps the open chat: the next answer comes from the new model, which reads the conversation so far, and each answer names the model that wrote it. Every request sends the whole conversation as text. Earlier thinking is not sent back (the Qwen and Gemma chat formats drop it themselves), and tool calls and their raw results are only part of the answer that used them; later turns see only the final text. In a private session chats stay in memory. Tests use a separate llama-swap port, never the user's running one.

## Consequences

- A model switch or reload no longer loses a chat.
- With the same model, llama.cpp reuses its cache for the identical beginning of the conversation, so follow-ups read only the new tokens; after a switch the new model reads the whole chat once.
- Findings that lived only in thinking or tool results are gone in the next turn.
- A chat longer than the model's context fails; trimming long chats was discussed and parked.
