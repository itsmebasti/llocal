# ADR-0033: Per-device page state and unsent input in the page's own storage

- Date: 2026-10-28
- Status: Accepted

## Context

The user had to retype prompts after reloading the page on the phone, and a home-screen icon always opened a fresh page without the open chat, picked model or selection. Each device should come back where it was left. A first version kept the page state (open chat, model, focus, refs) in llocal's memory per device, under a random device id, because picture names carry words from prompts and should not land on disk; it was cleared on private start and end and lost on every restart. In the review and simplification pass the same day this was moved into the page.

## Decision

The page keeps per-device state in its own `localStorage`: the unsent input as `llocal-draft` and the open chat, picked model, focused and reference pictures as `llocal-state`, plus small preferences (panel sizes, collapsed chat list, Tools switch, last project folder). Both are restored when the page opens. Nothing is written during a private session. The server endpoints for page state were removed.

## Consequences

- State survives llocal restarts and needs no server code (the recorded reasons for the move: fewer server endpoints, and surviving restarts).
- Outside a private session, picture names and chat ids now persist in each device's browser storage, which the first version had avoided because picture names carry prompt words.
- Each device has its own state; the phone and the PC do not share selection or drafts.
- `localStorage` belongs to the WebView2 profile on the PC and to the browser on the phone.
