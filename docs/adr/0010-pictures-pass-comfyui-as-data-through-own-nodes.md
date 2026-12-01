# ADR-0010: Pictures pass into and out of ComfyUI as data, through llocal's own nodes

- Date: 2026-10-27
- Status: Accepted

## Context

Even with ADR-0005, each result sat briefly in ComfyUI's temp folder, and the source picture of a change sat in its input folder while the job ran. ComfyUI has no private mode. It indexes files in its input folder in its own database, opens a browser tab at start, and keeps a job history with every prompt. llama-server, as configured, accepted requests from any website and exposed its slot status and web UI.

## Decision

llocal ships two small ComfyUI nodes (`comfy/nodes/llocal_nodes.py`) that take a picture in as base64 inside the job and hand the result back as base64. ComfyUI loads them through its official extra-paths config (`comfy/extra_paths.yaml`), so ComfyUI's install is not modified. This applies in normal and private mode. ComfyUI runs with `--disable-assets` (no file index) and `--disable-auto-launch` (no browser tab). Each job is removed from ComfyUI's history as soon as llocal has the result. llama-server listens on `127.0.0.1` only, with `--no-slots` and `--no-webui`; at the time its CORS setting (`--cors-origins`) also allowed only llocal's page. That CORS option is no longer in the `${llama-server}` macro of `models.yaml`; no record of that removal was found.

## Consequences

- ComfyUI writes no picture files for llocal's jobs.
- While a job runs, other programs on the PC can still read ComfyUI's queue, including the running prompt.
- The nodes are part of llocal and must be kept compatible with ComfyUI updates.
