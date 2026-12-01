# ADR-0007: Picture changes as img2img with a minimal prompt rewrite

- Date: 2026-10-27
- Status: Accepted

## Context

A selected picture should be changeable by the next sentence (for example, adding an object to the scene). The first version redrew from scratch with the same seed and a rewritten caption. In a real test that moved the whole layout. MOSS's edit add-on (a LoRA) was also tried for single changes and gave worse, oversaturated results.

## Decision

A change redraws the selected picture partly from itself (img2img): the picture is the starting point and a denoise value sets how far the drawing may move. The text model copies the old prompt word for word and edits only what the change asks for. The strength is a picklist; after later simplification it has three options: keep it close (0.7), allow bigger changes (0.85), redraw from the description (1.0). Versions of one picture are grouped as one sequence.

## Consequences

- Layout and content that the change does not touch stay in place.
- Large changes (new pose, new position) may not get through at low strength; "redraw" then draws from the new description with the same seed.
- Drawing from reference pictures (one ref, combining, story scenes) is a separate path with its own model (ADR-0091).
