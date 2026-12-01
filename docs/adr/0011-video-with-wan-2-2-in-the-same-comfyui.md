# ADR-0011: Video and GIF with Wan 2.2 TI2V-5B in the same ComfyUI

- Date: 2026-10-27
- Status: Accepted

## Context

The user asked for video and GIF output, including animating a selected picture. MOSS only makes still pictures. The machine has a 16 GB laptop graphics card. LTX was newer but would have needed workarounds on this card.

## Decision

Video and GIF use Wan 2.2 TI2V-5B (Apache 2.0, about 17 GB with its text encoder and VAE from Comfy-Org's repackaged files) in the same ComfyUI as MOSS. A selected picture becomes the start image; the source is scaled and center-cropped to the chosen size, which is free for every generation. Encoding to MP4 and GIF uses ComfyUI's built-in nodes; files pass through llocal like pictures.

After a 5-second clip at 1280×704 crashed ComfyUI with out-of-memory in the final decode, clips are decoded in tiles (`VAEDecodeTiled`, 512 px tiles, 32 frames). Length is adjustable from 0.5 to 5 seconds, capped at 5 because the model was trained on clips up to that length, and frame rate is 24, 16 or 12 fps (frames = 4n+1). GIFs are 640 px wide.

## Consequences

- Picture and video models do not fit together, so mixing them in the queue costs reloads.
- Clips take minutes; smaller sizes and lower frame rates are the main speed levers. Distilled "turbo" versions were looked up but not adopted.
- Length and frame rate are stored per clip and restored when it is selected.
