# ADR-0042: Skills folders for the assistant; the Settings forms are removed

- Date: 2026-10-28
- Status: Accepted

## Context

The assistant followed one long `ASSISTANT.md`, and Settings still had the manual forms for adding and editing models. In Claude Code and OpenCode a skill is an instruction file (`SKILL.md`) that teaches an agent one job, which is what the assistant's recipes are. The user wanted the forms gone and the work done through the assistant.

## Decision

The recipes are skills: one folder each under `skills/`, with a `SKILL.md` that starts with `name:` and `description:` between `---` markers, followed by the instructions. They are grouped by the file each one edits: `models` (add, change, remove or download a model), `agents` and `tool-servers`. The lookup commands stay commands of `llocal.py`. Settings lists the skills; the assistant gets a copy of them and reads the fitting one. A new job is a new folder. The manual forms (add a GGUF file, add another server, edit, add a harness) and their endpoints are removed; Remove stays as the one direct button. `ASSISTANT.md` remains the reference for the files and the entry format.

## Consequences

- Adding a maintenance job needs no code.
- Every change except Remove goes through the assistant and a local model.
