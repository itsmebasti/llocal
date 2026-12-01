# ADR-0077: A vision model of its own describes pictures

- Date: 2026-11-04
- Status: Accepted

## Context

An uploaded picture is described in words so it can be changed in words ("the same, but at night"). The description came
from the text model inside ComfyUI's picture workflow (Qwen 3.5 9B, MOSS-Image's text encoder), which is made for
writing prompts, not for reading pictures, and failed on some uploads. A description is also what a document's pictures
need to be found by a question.

Measured on a 16 GB laptop graphics card, three pictures including a 12-megapixel photo:

| | Another 8B captioner | Qwen3-VL-8B |
|---|---|---|
| graphics card | 2 to 3 s | 3 to 7 s |
| processor | 28 s | 34 s; 108 s for the photo |

Qwen3-VL reads a picture at its real size and read the photo's title correctly; the other one shrinks every picture
to one small size and misread it. Both load in 6 s.

## Decision

Pictures are described by the **describer**, a vision model with its own role among the default models (`describer`,
kind `vision`), run by llama-swap on the graphics card through the queue like any other model: the uploaded picture is a
job on the describer, not on ComfyUI. `app/describe.py` shrinks the picture to at most 1536 pixels on its longer side,
asks for a caption with llocal's describe instructions (at most 300 tokens) and for a title, and gives empty ones when
the describer gives none or none is set up; the picture is kept either way. The model installed is a Qwen3-VL-8B in 4-bit
with its 8-bit picture part.

## Rejected

- ComfyUI's text encoder: made for prompts, failed on some uploads, and its answers cannot be shaped by llocal.
- Another 8B captioner: misreads text in pictures.
- Running the describer on the processor next to ComfyUI, like the embedding model: 35 s per picture, and it takes the
  RAM and processor ComfyUI needs while drawing; the swap costs less.

## Consequences

- An upload swaps MOSS-Image out and in again; a few seconds of describing, the reload the larger part.
- The describer can read the pictures inside documents the same way.
- A missing description no longer fails an upload; the picture is marked "not described".
