# ADR-0066: A bench the assistant runs

- Date: 2026-10-29
- Status: Accepted

## Context

Which model suits which job on this laptop was found by hand over two weeks in another project's sessions: eval rounds,
speed runs, placement checks, many verdicts later reversed because the measurement was off (a throttled card, layers on
the processor, a silent 4k context). llocal kept only the last speed per model. The user wants the assistant to measure
and configure models itself, and a benching system in the app was wanted since 2026-10-27.

## Decision

`app/bench.py` measures one model as a queue job, so it never disturbs a running answer and waits behind the assistant's
own session, which idles while its command waits. It records load time, reading and writing speed at two sizes, whether
input over the context is refused, whether thinking stays within its budget, three tool-call probes and a German question
(embedding models: time per question and for eight parts), together with the graphics card's state, and appends one row
per run to `bench.json` with a hash of the model's command, so a changed setting starts a new history. `verdict()` turns
the numbers into the jobs a model suits and warnings in plain words. The assistant runs it through `llocal.py bench <id>`
and writes what the numbers show into a model's note and badges, not the numbers.

The first version measures what decided past verdicts and costs a minute per model.

## Consequences

- A model's suitability is measured, not remembered; a row under heat or a power cap says so instead of misleading.
- The thresholds in `verdict()` are starting points and will move with experience.
