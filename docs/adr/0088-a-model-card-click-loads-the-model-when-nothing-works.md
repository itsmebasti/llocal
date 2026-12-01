# ADR-0088: A model card click loads the model when nothing works

- Date: 2026-11-17
- Status: Accepted

## Context

A card click picks the model the next prompt goes to. It loaded the model only when no model at all was loaded, and the
embedding and autocomplete models on the processor stay loaded all the time (`persistent` group), so a click never loaded
anything. The user wants a click to load the model unless the model before it is still working. Waiting prompts must never
be delayed or cancelled by a click (the queue, ADR-0028).

## Decision

A click on a card picks the model and loads it (`load_if_idle`) when no job other than a load or a download exists and no
program outside llocal is using a model; an idle model on the graphics card is swapped out. A click on the model that is
already loaded or loading changes nothing. A model of a `persistent` group (the processor models) runs beside the
graphics card model and needs no turn, so a click starts it at once (`start_on_click`), also while jobs wait. A fast second click on another card replaces the load the first click queued
(stopping it and unloading the half-loaded model). There is no Start button; Stop stays. The picked model follows the
running model only when the page opens, never afterwards.

## Rejected

- Loading only when no model is loaded: the processor models always count as loaded, and a loaded but idle model blocked
  the user's choice.
- Loading through the queue behind waiting prompts: a click would push a swap between the user's own jobs.
- Picking switching to whatever model got loaded: with the queue that happened constantly (a picture job loaded the picture
  model and the next message went there).

## Consequences

- Picking a model never cancels or delays queued work, and never takes a model from a program outside llocal.
- A click swaps out an idle model on the graphics card at once; a model can be loaded ahead of the first prompt.
