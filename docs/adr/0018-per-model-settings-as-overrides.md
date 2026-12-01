# ADR-0018: Per-model settings as overrides on top of models.yaml

- Date: 2026-10-27
- Status: Accepted

## Context

The user wanted to keep each model's configuration as the default but tweak values for the running model (MTP on or off, context size, thinking budget), accepting a restart, and to see how much graphics card memory a setting would leave free before applying it.

## Decision

A Settings panel changes the selected llama.cpp model's context, thinking budget, context memory precision and MTP. llocal keeps the changes in `%LOCALAPPDATA%\llocal\overrides.json` and combines them with `models.yaml` into `%LOCALAPPDATA%\llocal\swap.yaml`, which is the file llama-swap actually reads. "Apply" restarts the model with the change, "Reset to defaults" drops the overrides, and "Save as default" writes them into `models.yaml`. The memory bar is computed by llama.cpp's own `llama-fit-params` before anything is applied (in a first check it estimated 14.0 GB against 14.1 GB actually used).

## Consequences

- `models.yaml` stays the shared default; per-machine tweaks stay outside the project folder.
- `swap.yaml` is regenerated only when `models.yaml` or the overrides change.
- Applying restarts the model, which takes 10 to 30 seconds.
