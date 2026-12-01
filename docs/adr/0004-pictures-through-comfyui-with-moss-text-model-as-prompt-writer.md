# ADR-0004: Pictures through ComfyUI, with MOSS's own text model as the prompt writer

- Date: 2026-10-27
- Status: Accepted

## Context

The picture model is MOSS-Image, which runs in ComfyUI. ComfyUI has no command line and no prompt box; it takes jobs as node graphs ("workflows") over its HTTP API. The user wanted to type a casual sentence and have a model turn it into a proper picture prompt. Only one model fits on the graphics card, so a separate text model for the writing would have to be loaded and unloaded around every picture.

MOSS-Image ships with its own text model (a Qwen 3.5 9B), which ComfyUI has to load anyway, because the drawing model was trained on that model's text representation.

## Decision

llocal builds the ComfyUI workflow itself in Python and posts it to ComfyUI's `/prompt` endpoint. MOSS's own text model (a `TextGenerate` step with llocal's instructions) writes the picture prompt from the user's words in a short job of its own, then the drawing job uses it (ADR-0083). Text-only jobs (describing an uploaded picture, condensing a sequence, writing story scenes) are also ComfyUI jobs that contain only text steps. The prompt help has three choices: use the words exactly (writer skipped), add details, or add details and ideas.

## Consequences

- Writing the prompt costs no extra model load; with the writer skipped a picture takes about half the time.
- Swapping in another writer model (for example Gemma) was rejected: every picture would first load that model, unload it and then load the picture model, roughly a minute more per picture. The drawing part's text model cannot be swapped at all.
- Adding another picture model needs code in `llocal.py`, not just a config entry.
- The text model's own refusals and quirks affect pictures (see ADR-0083).
