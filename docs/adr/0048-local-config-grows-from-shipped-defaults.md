# ADR-0048: The local config grows from shipped defaults; the first start installs what is missing

- Date: 2026-10-28
- Status: Accepted

## Context

`models.yaml`, `harnesses.yaml` and `mcp.yaml` were tracked in git and edited in place by Apply, Save as default and the assistant, so every personal model list was a diff against the repository, and a fresh clone had a list of files that were not there. llama.cpp and llama-swap were installed by hand.

## Decision

The live lists are in `%LOCALAPPDATA%\llocal`, next to the chats and pictures, and never in git. The repository ships `defaults/` with the same three files: the `llama-server` macro, one starter model with its `download` field (Gemma 4 E4B, Google's 4-bit QAT GGUF), the OpenCode and Claude Code harness entries, an empty server list. `first_start` copies a default only where the local file is missing. If `llama-server.exe` or `llama-swap.exe` is missing, a queue job fetches the newest llama.cpp build (CUDA when `nvidia-smi` exists, Vulkan otherwise, from the `b…` releases) and llama-swap from GitHub and unpacks them flat into `%LOCALAPPDATA%`, then starts llama-swap; model files named in the list are downloaded as before. Being a queue job, a prompt sent during setup waits behind it. `llocal.py setup` runs the same steps from a console.

Model binaries are not in git: GitHub refuses files over 100 MB and nobody wants a gigabyte clone.

## Consequences

- A clone on any PC works after one start: Python with pywebview, double-click, one download, chat.
- The config is personal state, like the chats: back it up with the data folder, not with the repository.
- Pictures and video stay optional (ComfyUI and 20+ GB of weights) and are set up on request through an assistant skill.
- The first-start path is tested with a stubbed download server in the unit suite; a real run into a temp data folder is the manual check (`LOCALAPPDATA=<temp> llocal.py setup`).
