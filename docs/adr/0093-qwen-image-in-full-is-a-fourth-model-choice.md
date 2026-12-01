# ADR-0093: Qwen-Image in full is a fourth model choice

- Date: 2026-11-23
- Status: Accepted

## Context

The render settings offer MOSS detailed, MOSS fast and Qwen-Image 2.1 Turbo (ADR-0090). Turbo is distilled from
Qwen-Image 2.1 into 8 steps. The user prefers better pictures to saved seconds and asked for the undistilled model too.
On this machine the same prompts and seed were drawn by Turbo and by the full model at 25, 40 and 50 steps and compared
whole and in full-size crops: the full model looked more like a real photograph than Turbo; at 40 steps the café was
more coherent and the fine detail sharper than at 25, and 50 looked the same as 40. The same series for MOSS (25, 35, 50 steps)
showed no gain in detail beyond 25, so MOSS keeps its default.

## Decision

`pictureModel` has a fourth value, `qwen-full`: Comfy-Org's `qwen_image_2.1_int8_convrot` (`QWEN_IMAGE['fullModel']`,
in the install guide in `ASSISTANT.md`), sharing Turbo's text encoder and VAE, on the simple schedule through
`BasicScheduler`. Since it is not distilled, the user sets its steps, guidance and sampler like MOSS's, each model
keeping its own values; the defaults (`ADJUSTABLE_SAMPLING`) are 40 steps at CFG 1 with euler, Comfy-Org's template
values with the step count measured here, and a note in the panel says what higher guidance does (Comfy-Org's guide: CFG
2 over-sharpens edges, 5 spoils the picture; each step above CFG 1 takes twice as long). MOSS's step cache stays MOSS's
only. Like Turbo it changes a picture by editing it. Pictures from several refs and story scenes after the first are
drawn by Qwen-Image in full, with the request's sampling, when it is picked and by Turbo otherwise (`qwen_drawing`);
while combining, the panel offers the two Qwen models only.

## Rejected

- Fixed values for the full model: the user wants to set everything a model allows, and only the distilled models are
  bound to their schedule.
- One shared set of steps, guidance and sampler for both adjustable models: MOSS's CFG 2.5 would spoil Qwen's pictures.
- The bf16 file: twice the size, and int8 drew MOSS's pictures with the same detail (ADR-0092).

## Consequences

- A picture in full takes about four times as long as with Turbo.
- Switching between the two Qwen models loads the other one in ComfyUI first.
