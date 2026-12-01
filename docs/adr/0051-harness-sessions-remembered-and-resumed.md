# ADR-0051: Harness sessions are remembered and resumed through the harness's own history

- Date: 2026-10-29
- Status: Accepted

## Context

The user wanted harness sessions kept like chats, to jump back into later. A terminal is a running program and cannot be stored; but OpenCode keeps every session in its own database (`~/.local/share/opencode/opencode.db`, with the folder, a title and the time) and Claude Code in a transcript per session (`~/.claude/projects/<folder slug>/<id>.jsonl`), and both resume a session by id (`opencode --session <id>`, `claude --resume <id>`).

## Decision

- When a harness terminal ends or is closed, llocal looks up the session the harness wrote for that folder since the terminal started (by folder and time; the newest wins), and saves harness, model, folder, that id and the harness's title in `%LOCALAPPDATA%\llocal\harness-sessions.json`. The record keeps the terminal's id, so a resumed terminal replaces its saved entry in the list and gives it back on close.
- The chat list shows saved sessions below the open terminals; a click opens the harness again in the folder with the resume flag appended to the usual command; × forgets the record only.
- The harness family is the existing `mcp` key of the harness entry (`opencode`, `claude`); a harness of another family is remembered without a session id and starts fresh.
- Nothing is recorded while any device is in a private session.

## Consequences

- The terminal text is not kept; the harness redraws the conversation on resume. A session the harness never wrote (closed before the first prompt) is remembered by name only and starts fresh.
- llocal reads another program's files: OpenCode's database read-only through SQLite, Claude Code's transcript for its first user line. A change in their layout breaks the lookup, not the terminal.
