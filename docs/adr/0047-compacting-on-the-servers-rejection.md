# ADR-0047: Compacting on the server's rejection

- Date: 2026-10-28
- Status: Accepted

## Context

A chat grows until it no longer fits the model's context (32k–40k tokens on the models here, bounded by the 16 GB graphics card). llama-server rejects such a request at once with HTTP 400 and `type: exceed_context_size_error`, before reading the prompt (verified on Qwen 3.6: a 60k-token request was refused immediately after the model loaded). Counting tokens on llocal's side is an estimate: characters per token differ by language and by model.

## Decision

The rejection is the trigger. The chat route catches it, has the same model write notes on the chat so far (`COMPACT_INSTRUCTIONS`, thinking off, nothing streamed to the page), stores them as a `summary` message before the prompt, and sends the prompt once more; a second rejection is an error under the prompt like any other. The model reads the latest notes as a system message plus what came after; the page keeps every message and shows the notes as a dashed card. `/compact` in the input runs the same step on request, as a queue job. No estimate, no percentage threshold: the first attempt costs nothing when it is refused, and compacting earlier than necessary throws away context the model could still use.

Context shift stays off in every llama.cpp entry, so a prompt is never shortened silently.

## Consequences

- Day-long chats work on a 40k window; the cost is one extra model turn per compaction and one cache miss.
- Chat terms: *compact* for chats, *condense* stays the picture-path merge.
- The gate only exists on llama.cpp. Ollama truncates silently instead of rejecting, so an Ollama entry would need its context in `metadata` and an estimate.
- A single document bigger than the window cannot be read by compacting; that needs reading in pieces, a feature of its own.
