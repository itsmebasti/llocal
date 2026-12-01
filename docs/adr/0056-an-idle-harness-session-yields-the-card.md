# ADR-0056: An idle harness session yields the graphics card after a minute

- Date: 2026-10-29
- Status: Accepted

## Context

A harness session holds the card until it ends (ADR-0073), so that a chat for another model cannot swap the
session's model out mid-work. The first day showed the other side: a session opened and left alone blocked every other
prompt, and the user asked why the queue did not simply go on.

## Decision

A session keeps the card only while it uses it. llama-swap's upstream log shows every request; the queue notes the last
activity per model. When the holding session's model has seen no request for a minute (and nothing rides along), the
next waiting job runs. The session's next request then waits for llama-swap to finish that job and swap the model
back — a delay, not a failure. Waiting jobs re-check every five seconds, so the minute is not exact.

## Consequences

- An idle session no longer blocks the queue; a working one still does.
- The first request after a pause can take a model load longer; the session's terminal shows nothing about it (the
  request is OpenCode's or Claude Code's own).
- Only one other-model job runs during the pause at a time; the rest wait in order.
