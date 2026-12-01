# ADR-0080: llocal runs the whole update itself

- Date: 2026-11-04
- Status: Accepted

## Context

llocal depends on programs it fetched itself (llama.cpp, llama-swap), on tool servers pinned by exact version in
`mcp.yaml` (ADR-0034), on ComfyUI, Strata and Kinetograph, on coding agents installed by npm and on Python packages pinned
in the repo. `app/updates.py` lists what is behind with the exact command for each. The update ran as an assistant session
that followed a skill: it read the list, asked once and ran the steps. In use it broke itself: updating llama.cpp and
llama-swap stopped the model the session was talking to, so the agent lost its connection mid-update; the model also
reported versions that were not in the list; and a llama.cpp release seen while its files were still uploading made the
programs update fail after llama-swap had stopped, leaving llocal without models. The user asked for a button, without the
approval step, and for a bigger model to look for what the list cannot see.

## Decision

- "Update everything" (Settings, `/update`, the assistant chat's `update_everything`) is one queue job in llocal, with no
  model and no question: the programs, then the tool-server pins, then each program's own update command with its models
  unloaded first. A row that fails is named with its reason and the next one runs; a failed programs update puts the kept
  versions back and starts llama-swap. The list is read again at the end; a row still behind counts as failed.
- The result is shown in the open chat: updated, failed, and left for the user with the command: the coding agents (an
  agent cannot replace itself while one runs) and llocal's Python packages (a code change with its tests).
- Looking further is a separate, optional assistant session on the largest model that suits agents, started from the
  result: the skill `look-for-updates` searches for newer versions of the models here and prepares what the user picks.
- The SearXNG image is not part of the list; its tag lives in the Docker command in `ARCHITECTURE.md`.

## Rejected

- The update as an assistant session that runs the steps: it stops its own model halfway, and a model adds nothing to
  commands that are known in advance; it also invented versions.
- Asking before updating: the user asked for the update, and every step can be undone (kept programs, config history).
- Updating the coding agents in the job: an agent session may be running on the program being replaced.

## Consequences

- Updating interrupts every model for as long as the job runs and needs the network.
- A program's own updater that asks a question gets no input and fails after its time limit instead of waiting forever.
- Python packages are pinned in the repo (`requirements.txt`), so their update stays a code change.
