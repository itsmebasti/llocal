# ADR-0039: The server follows ComfyUI's progress for every device

- Date: 2026-10-28
- Status: Accepted

## Context

With a websocket bridge through llocal, each page held its own connection to ComfyUI and its own second model of the running jobs. The phone did not see the progress of a job the PC had sent, and a reloaded page had to keep its client id to keep receiving progress. The console was also sent as the last 400 lines on every change.

## Decision

llocal itself listens on ComfyUI's websocket with the client id `llocal` and writes each job's stage, progress and preview count into the job. `/api/jobs` serves this to every device, and preview frames come from `/api/jobs/<id>/preview/<n>` while the job runs. ComfyUI's `prompt_id` is llocal's job id, a UUID, because ComfyUI rejects other ids; a story's writing and drawing steps reuse the same id. The `/comfy-ws` bridge, the page's stage table, its client id and its second job model were removed. The console travels as deltas: the page sends the version and line count it knows and gets only new lines plus a rewritten progress line.

## Consequences

- Phone and PC show the same progress and previews; a reloaded page picks up a running job at once.
- ComfyUI is reached only by llocal's server.
