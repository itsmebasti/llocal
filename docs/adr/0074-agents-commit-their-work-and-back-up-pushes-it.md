# ADR-0074: Agents commit their work, Back up pushes it, the config has a history

- Date: 2026-10-30
- Status: Accepted

## Context

Agents change llocal's code and config all day, and the user wants every state recoverable. Uncommitted work from one
agent was invisible to the next and to any backup, and the config files in `%LOCALAPPDATA%\llocal`, where the assistant
applies its changes, had no history at all.

## Decision

An agent commits when a piece of work is done, with a message saying what changed and why (CLAUDE.md).
`llocal.py check-committed [folder]` names everything a commit would miss, changed and new files, and fails while
anything is left; a subtask's report to its asking session names what it left uncommitted.

"Back up" in Settings commits everything in the project folder with a one-line message the assistant's model writes from
the changes (a queue job; without an answer the message names the changed files) and pushes to the project's remote.
Pushing is the user's act: agents never push.

The config files (`models.yaml`, `agents.yaml`, `mcp.yaml`, `overrides.json`) keep a local git history in
`%LOCALAPPDATA%\llocal\config-history`: every apply of the assistant, settings change, removal and change found at start
is a commit with its message, and "Go back to this" in Settings restores an earlier state as a new commit.
`settings.json` stays out, since it holds the access code.

## Rejected

- Pushing the config history: it would put the user's machine setup on GitHub.
- Agents pushing on their own: a broken state would reach the remote without the user seeing it.

## Consequences

- Every working state of code and config has a name and a way back.
- The project's history gets more and smaller commits, each written by the agent that made the change.
