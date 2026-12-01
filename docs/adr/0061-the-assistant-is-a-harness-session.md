# ADR-0061: The assistant is a harness session in the terminal

- Date: 2026-10-29
- Status: Accepted

## Context

The assistant ran OpenCode in `run` mode: one shot, no questions back, its result shown in the assistant chat as a
proposal with Apply and Discard. Meanwhile llocal grew harness sessions in its terminal (ADR-0089, 0051,
0056): OpenCode or Claude Code as a queue job holding the graphics card, saved and resumable, yielding when idle. The
user asked why the assistant is not simply such a session — it is an agent, and the terminal already exists. A one-shot
run also forced a time limit and a proposal card to stand in for the conversation the agent could have had.

## Decision

The assistant's `start_assistant_session` action opens a harness session
(`open_terminal` with `assistant`): OpenCode on the assistant's model in `%LOCALAPPDATA%\llocal\assistant-work`, a fresh copy
of `models.yaml`, `harnesses.yaml`, `mcp.yaml`, `ASSISTANT.md` and the skills. The task goes into `REQUEST.md` and the
first prompt is a fixed sentence pointing at it, so a request with `< > &` cannot break the command line. OpenCode's
config allows edits (they hit copies) and only llocal's own commands. The agent talks with the user in the terminal and,
when they agree, runs `llocal.py assistant-apply`, which posts to the running llocal (`/api/assistant/agent/apply`):
validate, write the files, restart the tool servers, start the downloads. The session is saved with `assistant: true`
and resumes on the same work copy without recopying.

The assistant chat no longer runs the assistant or shows proposals; `start_assistant_session` opens the session in the
background and shows it as a card (ADR-0078).

## Consequences

- The assistant gains everything a harness session has: questions back, a visible diff, Stop, idle yielding, resume
  from the session list, no time limit.
- Apply is a word in the terminal instead of a button; on the phone the terminal is usable but less comfortable than
  the chat card was.
