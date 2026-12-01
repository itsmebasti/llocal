# ADR-0034: Exact version pins, without an age rule

- Date: 2026-10-28
- Status: Accepted

## Context

The README and `ASSISTANT.md` contained a rule that packages must be at least two weeks old. The user pointed out that this rule was never theirs; it had been invented by the assistant that wrote the docs.

## Decision

The age rule was removed from the README, `ASSISTANT.md` and the assistant's memory. What stays is pinning exact versions: MCP servers run through `npx` with an exact version (for example `mcp-searxng@2.6.0`), SearXNG runs from an exact Docker tag, and llama-swap is a specific downloaded release.

## Consequences

- New versions can be adopted as soon as they are wanted, but only by changing a pin on purpose.
