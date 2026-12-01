---
name: Look for updates
description: After llocal's own update ("Update everything", /update), look further than its list for newer versions of the models in models.yaml and name what is left for the user; report, then add what the user picks.
---

# Look for updates

Read ASSISTANT.md first. llocal has just updated what it does itself (llama.cpp, llama-swap, the tool servers, ComfyUI,
Strata, Kinetograph). You look for what its list cannot see. Nothing is installed or updated from here; you report and,
when the user picks something, prepare it like any other change.

1. **What is still behind.** Run the `updates` command named in your task. A row with `how: after` (a coding agent) or
   `how: code` (llocal's own Python packages) is the user's: name it in one line with its command. Any other row means
   llocal's update failed for it: say so.
2. **Newer models.** For each model in `models.yaml` with a `download`, search Hugging Face (`hf_search`) for the same
   maker's newer version of that family (a higher version number, like Qwen3.6 to Qwen3.7) and for a newer upload of the
   same model by the same repo owner. Read its files (`hf_files`) for the same quantization, and check with the `fit` tool
   whether it fits, as the `models` skill says. Leave out fine-tunes by others.
3. **Answer** with a short list: per model what is newer, its size and whether it fits; nothing when nothing is newer.
   Ask which the user wants, and add each pick by the `models` skill (removing the old one only when they say so).
