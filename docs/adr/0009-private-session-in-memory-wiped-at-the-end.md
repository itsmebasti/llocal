# ADR-0009: Private session kept in memory and wiped at the end

- Date: 2026-10-27
- Status: Accepted

## Context

The user wanted a mode where results exist only for the session and nothing is left afterwards, including history. Several places hold traces: llocal's picture folder and prompt history, the window's browser cache and autofill, llocal's console, ComfyUI's job history and memory caches, and the text model server's memory (llama-server keeps a prompt cache in RAM that erasing a slot does not clear).

## Decision

A private session swaps llocal's stores for in-memory ones (`SessionPictures` instead of `DiskPictures`, later also in-memory chats). Prompts are not added to the history, responses carry `Cache-Control: no-store`, and autofill is off. The session ends when it is switched off, when llocal closes, or when it crashes. On a normal end llocal wipes the console, clears ComfyUI's `/history` and calls its `/free`, and restarts the running text model (after ADR-0014: restarts llama-swap and the model) so its memory is empty. Records added later (speeds, memory peaks, page state) follow the same rule and are not written while private.

At first the session was a checkbox and applied to the whole app; now `/private` (or the llocal assistant) starts it, and × in the purple banner ends it after a confirm. The page re-checks the real state from the server every 2 seconds, because the window had restored the checkbox as ticked while the server was not private.

## Consequences

- Nothing from a private session reaches llocal's disk, but Windows' page file is outside any app's control.
- Ending a private session costs a model reload.
- Server changes that need a restart end a running private session.
- Web searches still leave the machine (ADR-0022).
- The scope later changed from the whole app to one window (ADR-0059).
