# ADR-0005: Pictures stored by llocal, each with a JSON sidecar

- Date: 2026-10-27
- Status: Accepted

## Context

ComfyUI normally saves every result into its own output folder. llocal needs to know each picture's request, written prompt, seed, size and the picture it was made from, to show versions, apply the same settings again and change a picture later. Deleting a picture should leave no copy behind.

## Decision

llocal keeps pictures in `%LOCALAPPDATA%\llocal\pictures`, each next to a `.json` file with its request, prompt, seed, size and source picture. ComfyUI only produces a temporary preview (no `SaveImage`), which llocal fetches and deletes right away. Videos and GIFs are stored the same way, anchored by their JSON file.

## Consequences

- Delete removes every copy, since ComfyUI keeps none.
- Versions, variants and story scenes can be grouped from the sidecars alone.
- Pictures that belong to no chat are adopted at startup (this rescues a picture after a crash); see ADR-0025 for chats.
- The temporary copy still touched the disk for a moment; ADR-0010 removed that.
