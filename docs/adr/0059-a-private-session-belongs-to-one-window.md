# ADR-0059: A private session belongs to one window

- Date: 2026-10-29
- Status: Accepted

## Context

The private session was per device before: a device id in the browser's storage, sent as a cookie, so two windows
of one browser shared one private session. The user wants windows to share the public sessions until one goes private,
and a private session to belong to that window alone; other windows must still see that the queue is busy and be able
to stop or reorder those jobs, without reading them.

## Decision

- The page keeps a window id in its session storage (one per tab or window) and sends it as the header
  `X-Llocal-Window` on every request; picture links carry it as `?w=`. The server resolves the session owner from the
  header, the query or, for clients without either, the old device cookie.
- Every job records the private owner it was started under. Other windows get such a job as a "private" block:
  text, session and stage hidden, stop and move allowed. Private jobs never notify.
- Nothing else of ADR-0009 changes: the private stores are in memory, wiped at the end, the models
  restart when the last private session ends.

## Consequences

- A reload keeps the window's private session (session storage survives F5); a new window starts public.
- The phone keeps working through the cookie fallback until its page is reloaded, then through the header.
