# ADR-0091: Pictures from references are drawn by Qwen-Image 2.1 Turbo

- Date: 2026-11-23
- Status: Accepted

## Context

The user picks pictures as numbered refs and refers to them in the prompt ("the cat from picture 1 on the sofa of
picture 2"); one ref changes that picture, two or more combine them, and every story scene after the first is drawn
from the scene before (ADR-0084). MOSS-Image did this through its edit LoRA: it redrew the whole scene, lettering came
out garbled, and a combination took over a minute. Qwen-Image 2.1 is an open model made for editing with up to 16
reference pictures. On this machine the same edits were drawn both ways: Qwen kept what was not asked to change (the
café, its sign, the fox's pose) and took a fraction of the time; it rendered snow only faintly.

## Decision

`combine_workflow` draws with Qwen-Image 2.1 Turbo (`QWEN_IMAGE`: the int8 model, the Qwen3-VL 8B text encoder in w4a8,
its VAE, from `Comfy-Org/Qwen-Image-2.1`) in the same ComfyUI: `TextEncodeQwenImage21` gets every reference in order
(`images.image_1`, `image_2` …) and the instruction, and the sampler runs the turbo model's eight fixed sigmas at CFG 1.
With three or more references their size (`resolution`) shrinks, since each one lengthens what the model attends to.
The prompt help stays "translate and tidy": MOSS's text model writes the English instruction with the picture numbers
first (`COMBINE_INSTRUCTIONS`, ADR-0083; for one reference `EDIT_INSTRUCTIONS`, ADR-0094), then Qwen draws. New pictures and changes of the picture in the focus follow
the model choice in the picture options (ADR-0090).

## Rejected

- MOSS's edit LoRA (`moss_image_edit_lora_rank_64_bf16`, ai-toolkit format): redrew the scene around the references,
  garbled signs, several times slower.
- FLUX 3 Klein, also made for editing: its weights need a Hugging Face account and accepting its licence.
- MiniMax H3 and P-H3 image models: need more graphics card memory than the 16 GB here.
- Qwen-Image's own prompt rewriter (a further 9B text model): one more model to load; MOSS's writer is in place.

## Consequences

- A second picture model in ComfyUI: switching between MOSS and Qwen loads the other one, and both together fill most
  of the PC's memory.
- The Qwen research licence allows private use only.
- Snow, rain and similar weather changes come out weaker than with MOSS.
