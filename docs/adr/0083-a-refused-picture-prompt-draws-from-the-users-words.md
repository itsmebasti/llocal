# ADR-0083: A refused picture prompt draws from the user's words

- Date: 2026-11-05
- Status: Accepted

## Context

MOSS's text model writes the picture and video prompts (ADR-0004) and now and then returns no usable prompt. Its answer used to go to
the drawing model as the prompt; llocal then checked the written text after the job and failed it, so the user waited
for a whole render, minutes for a video, to get an error. The combine writer's framing ("instructions for an image
editing model") had made that happen more often and was reworded ("tidy up a request for combining pictures").

## Decision

The writer runs first as a short ComfyUI job of its own (the workflow's part up to the written text); the drawing then
gets the written prompt in place of the writer's output. When the written text starts like a refusal (`declines`), the
picture, combination, video or story scene is drawn from the user's words as they are, and the picture's details say
so (`writerDeclined`). Story planning, which has no words of the user's per scene, still shows the first 400 characters
of what the model wrote when it returns no usable scene list, and writes with sampling on, so sending again can give a
different result.

## Rejected

- Failing the job on a refusal: the user waited for a render that was thrown away, and had to resend with "Use my words exactly".
- Checking the text inside the same job and stopping ComfyUI there: the drawing has already begun from the refusal, and
  starting over needs the same words anyway.
- Keeping the result of a refused prompt: it was drawn from the refusal sentence.

## Consequences

- An unusable prompt costs seconds instead of a whole render.
- Every picture with prompt help is one short extra ComfyUI job; the text model stays loaded between the two.
- The check is a simple prefix test and can in principle take a legitimate prompt that starts with "I" for a refusal.
