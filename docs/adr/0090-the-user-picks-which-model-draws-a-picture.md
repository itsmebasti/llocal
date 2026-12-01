# ADR-0090: The user picks which model draws a picture

- Date: 2026-11-23
- Status: Accepted

## Context

MOSS-Image draws in 25 steps with guidance (CFG 2.5, `er_sde`), most of a picture's time. A distilled 4-step LoRA for
MOSS-Image-SFT draws in a few seconds; side by side on three prompts it looked close, but in use the user found its
pictures simpler, with fewer details. Qwen-Image 2.1 Turbo draws as fast, writes signs cleanly and changes a picture by
editing it, keeping what was not asked to change (ADR-0091), but renders weather like snow faintly. Each wins at
something, so the user wants to choose per picture.

## Decision

The picture options have a model choice, `pictureModel`, remembered per device like the other options and settable by
the llocal assistant (`picture_model`): `moss` ("MOSS, detailed", the default: 25 steps, CFG 2.5), `moss-fast` ("MOSS,
fast": `FOUR_STEP_LORA` `moss_image_sft_4step_v2.0` from `akhaliq/MOSS-Image-SFT-4-steps`, 4 steps, CFG 1, euler, the
settings it was trained for) and `qwen` (Qwen-Image 2.1 Turbo). It applies to new pictures, changes of the picture in the
focus and the first story scene. MOSS changes a picture by redrawing it partly from itself with the change strength as
denoise; Qwen edits it with the picture as its one reference and has no change strength. For MOSS in full (and Qwen-Image
in full, ADR-0093) the user also sets the steps, guidance and sampler; for every model a fixed seed or a random one. The page shows these in a render
panel behind one chip, only the fields the chosen model uses, with what each does. Each picture's info keeps how it was
drawn, and the page names it under the picture.

## Rejected

- Building the workflows by hand in ComfyUI's own editor: every setting there, but no queue, no sessions, no prompt
  writer, and the user would switch programs for every picture; llocal exposes the settings that change the result.
- One fixed model: the 4-step LoRA alone lost detail the user wants; 25 steps alone made quick drafts slow; MOSS alone
  could not keep a picture while changing one thing.
- The 4-step LoRA at more steps or with guidance: its card warns that this gives smudged, overcooked pictures.

## Consequences

- Switching between MOSS and Qwen loads the other model in ComfyUI first.
- At CFG 1 ("MOSS, fast", Qwen) the negative prompt has no effect.
- The 4-step LoRA comes from a community author, not OpenMOSS; a newer MOSS release may need a matching one.
