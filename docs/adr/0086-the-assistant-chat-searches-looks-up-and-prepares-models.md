# ADR-0086: The assistant chat searches, looks up and prepares models with llocal's features

- Date: 2026-11-16
- Status: Accepted

## Context

Every request to add or remove a model once went from the assistant chat to an assistant session in the terminal, which
reads, researches and edits for minutes even when the user named the exact file. llocal's features (ADR-0071) check a
Hugging Face file, its fit on the graphics card and build the whole entry in code. When the chat could not search, a
question like "is there a Qwen 3.6 MoE in 3-bit yet?" opened an assistant session, and the user had to go to the
terminal for an answer that belonged in the chat. Since then, an answer whose lookup rounds run out ends with one round
without tools that answers with what was found.

## Decision

The assistant chat gets the features `search_models`, `model_files`, `fit`, `add_model` and `remove_model` next to its
page actions. The server runs them in a few rounds of the same answer and hands each result, or the one sentence a
refused call gets, back to the model. Questions and searches about models are answered in the chat, with the repo ids
and files found; a model is added only when the user asks. `add_model` and `remove_model` only prepare the change in the
assistant's work copy; the answer then carries a `prepared_change` action with the list of changes, and the page shows
Apply and Drop under it (`POST /api/assistant/prepared`), which also records the outcome on the answer. A model file on
the PC, tool servers and agents stay with an assistant session.

## Rejected

- Finding a model in an assistant session: the answer lands in the terminal, not in the chat that asked.
- `search_models` without the closing round: Qwen 3.6 answered "download the newest Qwen" by searching and checking
  files until its rounds ran out, with no answer at the end.
- The model applying the change itself: the user's agreement is the button, not a model's reading of "yes". Colors
  (`set_theme`) are the exception: they apply at once, since they harm nothing and Settings sets them back.
- `bench`, `ask_model` and `delegate` in the chat: each waits for the graphics card, which the asking answer holds.

## Consequences

- A request that names a file is prepared in one answer, with the fit checked before anything is downloaded.
- A search spends rounds of the answer; a wide one ends on the closing round with what the searches found.
- The chat and an open assistant session share one work copy, so Apply under either applies what both prepared. The copy
  remembers the live files it started from: an older copy starts over unless an assistant session works in it, and Apply
  refuses to write over files changed since.
- The bench's tool probes include a removal, so a model that suits the assistant handles the typed path too.
