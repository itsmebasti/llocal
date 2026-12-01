# ADR-0028: One queue for the graphics card, for every job

- Date: 2026-10-28
- Status: Accepted

## Context

Only pictures were queued, in a queue of their own. A text answer, a model start or the planned assistant could stop ComfyUI and cancel pictures. For the assistant, a small model that stays loaded on the processor was proposed so it would never touch the graphics card; the user chose instead to put every prompt, the assistant's included, into one queue for the card's memory.

## Decision

Every job waits for its turn in one llocal queue: pictures (all steps of a story count as one job), chat answers, assistant questions and the assistant. A job keeps its turn for all its steps. Each queue row names its model and kind; the queue is shown at the top of the chat list for all devices, with stop, ▲ ▼ and drag. A prompt for a model that is not running makes llama-swap load it when its turn comes, so there is no separate Start step. Later all job kinds were moved onto one lifecycle, `run_job`, which registers a job and waits for `gpu_turn`; condensing and model loads became queued jobs then, and model downloads (ADR-0038) run as queue jobs too.

## Consequences

- Nothing is stopped by surprise; an assistant question behind a long video waits for it.
- The assistant can use any model, at the cost of waiting and loading.
- Harnesses opened in a terminal talk to llama-swap directly and are not queued.
- Stop cannot yet interrupt a model load in progress or an assistant answer that is already generating.
