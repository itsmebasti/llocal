# ADR-0068: Strengths from public eval sets

- Date: 2026-10-30
- Status: Accepted

## Context

llocal's own evals and the bench's six probes say how well a model does llocal's jobs, not what it is good at. Nemotron
3.5 Bolt passed the bench's first probes but missed many assistant requests; a general profile (math, knowledge, code,
German, tool calls) helps the assistant say why a model suits a job. The user asked for public eval sets.

## Decision

The bench, asked for strengths, runs public sets through Inspect AI (UK AI Security Institute) and its `inspect_evals`
package: GSM8K, MGSM in German, MMLU-Pro, GPQA Diamond, HumanEval (in Docker) and BFCL, 40 items each with a fixed
shuffle seed so every model answers the same questions, one request at a time, through llama-swap's OpenAI API with plain
chat completions. Inspect is installed pinned in an environment of its own under `%LOCALAPPDATA%\llocal\tools`, not in
llocal's Python: it brings hundreds of megabytes of packages. lm-evaluation-harness was the alternative; over a chat API it
can run only its generative sets.

## Consequences

- A strength profile takes half an hour or more per model, so it is asked for, not part of every bench.
- IFEval waits: its checker installs from GitHub, which needs the user's go. The needle-in-a-haystack set needs a
  tokenizer by model name and does not run against local models; the bench's own long-input check stands in.
- Scores on 40 items move by several points between runs; they rank models roughly, not finely.
