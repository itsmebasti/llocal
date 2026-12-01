# ADR-0027: One llocal instance per PC

- Date: 2026-10-28
- Status: Accepted

## Context

llocal closed itself several times within a few hours while both the user and an agent started it. The user also asked for a second llocal with its own sessions next to the first.

## Decision

Running several llocal instances is not supported. A copy is the whole server, not just a window: it stops any running model server before starting its own, both copies want ports 7878 and 7880, both would load models onto the one graphics card, and both would write the same chat and settings files. The need for a second, separate workspace is met inside one instance instead, by sessions per window, private ones included (ADR-0059).

## Consequences

- Starting a second copy breaks the first one's model server.
- A guard that brings the open window to the front instead of starting a second copy was proposed but not built.
