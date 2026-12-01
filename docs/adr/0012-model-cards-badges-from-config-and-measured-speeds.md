# ADR-0012: Model cards with badges from the config and measured speeds

- Date: 2026-10-27
- Status: Accepted

## Context

The user wanted each model card to show its key facts (MoE, MTP, bits, context) and its read and write speed. Model names often hint at these facts but are not reliable.

## Decision

Badges and a one-sentence note are written by hand into each model's config entry (later `metadata.badges` and `metadata.note` in `models.yaml`), checked against the GGUF file's own metadata. Hovering a known badge shows a plain explanation. Speeds are measured, not looked up: llocal records the `timings` each answer ends with, counts read speed only for inputs of 100 tokens or more, and keeps the last values per model in `%LOCALAPPDATA%\llocal\speeds.json` (not written during a private session). Soon after, llocal also reads speeds from the model servers' own output (llama.cpp's eval lines, Strata's `/v1/status`), so requests from coding harnesses count too.

## Consequences

- A card shows no speed until the model has answered once.
- Badges can drift from the file if an entry is edited carelessly; the assistant reads GGUF metadata when it writes an entry.
- Badges that a measured bar later shows ("Experts in RAM") were removed again (ADR-0026).
