# ADR-0071: Agents call llocal's features and hand tasks to each other

- Date: 2026-10-30
- Status: Accepted

## Context

llocal exists to find the limits of local models, and the user wants to see whether a network of models solves tasks
none of them solves alone: a coding agent handing a subtask to another model, a picture drawn from an agent session, a
chat sending a problem to an agent without filling its own context. The price, loading and unloading models, is accepted.
Small models do well at a dedicated, clearly described job and badly at open research and design.

Coding agents reach llocal through a tool server, a program the agent starts itself over stdin and stdout, because
OpenCode and Claude Code take tools only from such a program.

## Decision

llocal's features are one list in `app/features.py`: each has a name, a description, typed arguments and the
code that runs it inside the running llocal (`POST /api/features/<name>`, PC only). `llocal.py features` lists the
catalogue as its tools and forwards every call there with the asking session, which each agent session's tool config
names in `LLOCAL_SESSION`; it holds no logic of its own, and a stopped llocal comes back as an error result. Its entry `llocal-features`
in the shipped `mcp.yaml` uses the command `{llocal}`, which becomes Python (`python.exe`, since `pythonw.exe` has no
console streams) with llocal's script, and `ensure_builtin_mcp` adds it to existing installs once at start.

The features are `overview`; `search_models`, `model_files`, `fit`, `add_model`, `remove_model`, `apply`, `discard` for the model list (code builds the entry, and `fit` reads a file's first megabytes on Hugging Face for its size and cache memory per token, so a model that does not fit is refused before it is downloaded); `set_theme`; `draw_picture`, a picture job whose PNG lands in the project; `bench`; `ask_model`, one question to another model as a queue job; and `delegate`. `delegate` starts one run of the asking agent (OpenCode `run`, Claude
Code `-p`) on the given model in the same folder, with the task as an attached file, as a queue job like any agent
session; it gets the graphics card once the asking session has been idle for a minute. When the run ends, llocal types
its last words into the asking session, which wakes the agent. A subtask is not saved as a session.

A wrong call is refused with one plain sentence naming what the feature takes.

## Rejected

- A model inside the tool server: `propose` handed a request in plain words to a one-shot OpenCode run, which researched
  and edited on its own; on 2026-10-30 it came back after 99 s with "Once you share the configs, I'll add the model
  entries" and no change. Research and discussion belong in an assistant session, typed features in code.
- A subtask as an interactive session: its end would have to be guessed from a quiet screen; a run ends when its
  process does.
- A `delegate` call that waits for the answer: it would hold the asking agent's tool call open while the subtask waits
  for the card and works.

## Consequences

- An agent session can hand work to another local model and get the answer back without anyone watching.
- A coding agent sets up a model by filling a few fields; research and installs from other projects stay with an assistant
  session in the terminal.
- Every new feature is one entry in the list and reaches every agent at once.
