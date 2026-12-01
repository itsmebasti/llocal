# ADR-0073: An agent session takes the graphics card with its first model request

- Date: 2026-10-30
- Status: Accepted

## Context

Agent sessions talk to their model through llocal's relay. A chat for another model must not swap a session's model out
mid-work, which costs a reload of up to a minute. When opening a session queued it before its program started, the user
clicked through saved sessions on 2026-10-30 and most of them "did not open": each waited, terminal empty, behind a
session that held the card.

## Decision

Opening or resuming an agent session starts its program at once. The session takes the graphics card with its first
request to a model (`take_turn` in the relay): a queue job of kind `agent`, inserted right after the running job, that
holds the turn until the program ends or the session is closed. Jobs for the session's own model ride along while it
holds the card; jobs for other models, loads and pictures wait. Stopping a session's waiting turn closes the session. A
subtask (`delegate`) is a queue job from the start, since nobody looks at it until it runs. An idle session still lends
the card to the next job (ADR-0056).

The session list says "running", "waiting for the graphics card" or "running · holds the graphics card".

## Rejected

- Queueing a session before its program starts: looking at a session or typing into it waited for the card.
- Letting only the session use the card: the llocal assistant and every chat would wait while it sits idle.

## Consequences

- Opening, reading and typing into a session never waits; its first question to the model may.
- Two sessions with different models: the second one's first request waits until the first ends or idles.
