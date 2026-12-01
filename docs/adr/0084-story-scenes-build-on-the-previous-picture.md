# ADR-0084: Story scenes build on the previous picture

- Date: 2026-11-05
- Status: Accepted

## Context

A story was drawn as one ComfyUI job: every scene from its own caption, all with one seed. A story that went on from a
picture used that picture only for its seed and caption. The user found that the pictures did not build on each other:
people, places and style changed from scene to scene. Combining already draws from reference pictures (ADR-0091).

## Decision

Scenes are drawn one after another. The first comes from its caption, or, when the story goes on from a picture, from
that picture as its reference; every next scene takes the scene before as its reference picture, with its caption after
a fixed sentence that asks for the same character and style in a new place, pose and view, with nothing of the
reference's background (`STORY_SCENE_PREFIX`). Each scene has its own seed (the story's plus its number): with one seed for all, a scene drawn from a
scene made with that seed came out as that scene again. Each scene is saved and shown as soon as it is done.

## Rejected

- One job with one shared seed: the scenes were unrelated pictures.
- A sentence asking to change only what the scene says: tried on a three-scene story, the edit model copied the scene before
  almost unchanged (the second scene kept the first one's meadow, the third was the second with a cup added).
- Changing each scene from the one before (img2img): it keeps the composition, so a new place or view needs a high change
  strength, which loses the people again.

## Consequences

- People and style carry over; a story takes longer, because the scenes no longer run as one batch and the first and
  the later scenes are drawn by different models.
- A mistake in one scene can carry over into the next.
