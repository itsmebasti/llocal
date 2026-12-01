# ADR-0079: Autocomplete is a small model on the processor

- Date: 2026-11-04
- Status: Accepted

## Context

The user wanted prompt suggestions as coding plugins have them: the next prompts after an answer, and the rest of a prompt
while typing. ProxyAI calls the model slot for this "Autocomplete". The text model on the graphics card is busy answering or
swapped out, and one request to another model there swaps it (the queue holds one graphics card turn at a time). Earlier
prompts alone complete only what was typed before. Two small models were measured on the processor with made-up
conversations in English and German (`unsloth/Qwen3.5-0.8B-GGUF` Q8_0 and `unsloth/Qwen3.5-2B-GGUF` Q4_K_M): the 0.8B
answered faster but numbered its lines, wrote as the assistant and ignored German; the 2B kept the user's language and
mostly their voice, in about a second for three follow-ups and a fraction of that for a continuation.

## Decision

A model of kind `autocomplete`, default role `autocomplete`, runs on the processor in llama-swap's `processor` group next to
the embeddings and never goes through the queue. The default pick is Qwen3.5 2B Q4_K_M. It writes the follow-ups after each
chat answer and the rest of a prompt after a pause in typing, with its thinking off. An earlier prompt that starts the same
way still wins over the model's guess. The prompt for continuations gives short examples; small models read a plain
instruction too loosely.

## Rejected

- The text model on the graphics card: a suggestion would wait for the queue or swap the model out.
- Qwen3.5 0.8B: faster, but the suggestions were in the wrong voice and language.
- A Fill-In-the-Middle (FIM) model: llocal completes the end of a prompt, not code between two parts, and Qwen3.5 has no FIM tokens.
- Earlier prompts only: no next prompts after an answer, and nothing for a prompt typed for the first time.

## Consequences

- Suggestions cost no graphics card time; the model holds about 1.5 GB of RAM while llocal runs.
- A 2B model's suggestions are plausible rather than clever, and sometimes still sound like the assistant.
