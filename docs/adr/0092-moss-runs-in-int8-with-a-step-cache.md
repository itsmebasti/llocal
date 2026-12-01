# ADR-0092: MOSS runs in int8 with a step cache

- Date: 2026-11-23
- Status: Accepted

## Context

A MOSS picture took most of a minute: 25 guided steps of the bf16 model. The user wants detailed pictures and asked
for them faster where that costs no detail. On this machine the same prompts and seeds were drawn with each candidate and
compared side by side and in full-size crops: MOSS in int8 (Comfy-Org's `moss_image_sft_int8_convrot`, the file
Comfy-Org's own MOSS template loads) drew the same pictures with the same detail in well under half the time;
ComfyUI's built-in EasyCache, which reuses a step's result when the picture barely changed since the step before,
cut about a quarter more with no visible change, lettering included.

## Decision

The picture model entry's `imageModel` is `moss_image_sft_int8_convrot.safetensors`, also in the install guide in
`ASSISTANT.md`. MOSS detailed puts an `EasyCache` node (reuse threshold 0.2) between the model and the sampler; the
render settings have a step cache switch for it, on by default (`cache` in the request and `ADJUSTABLE_SAMPLING`). MOSS fast
takes 4 steps up to 1.2 megapixels, 6 up to 2.5 and 8 above (`FAST_STEPS`), as the 4-step LoRA's author advises; at
1536 × 1536 its 8-step pictures were clearly sharper than the 4-step ones.

## Rejected

- MOSS in bf16: the same pictures, several times slower.
- LazyCache, or EasyCache with a higher threshold: faster still, but faces and colors visibly changed.
- A "hires fix" (draw at 1 megapixel, enlarge, redraw at low denoise): took as long as drawing the large picture directly.
- The 8-step DMD LoRA as a middle model: garbled lettering, and MOSS int8 with the cache is nearly as fast.
- Qwen-Image 2.1 in full (25 steps): several times Turbo's time and not visibly better in the comparison.
- SageAttention and `torch.compile`: they need packages installed into ComfyUI's own Python; not tried.

## Consequences

- The bf16 file is no longer needed; a picture made earlier with the same seed and settings comes out slightly different.
- The step cache can be turned off for a picture that must match a cache-free one exactly.
