# llocal's config files

Instructions for whoever adds, changes or removes a model: a person, or an agent such as a local coding model. The
"Settings" panel in llocal shows what is installed; the assistant (a terminal session the user starts there or in the llocal assistant chat) does the
changes by following the skills; this file explains the files and the entry format.

## Where models live

`models.yaml` in `%LOCALAPPDATA%\llocal` (the assistant works on a copy in its own folder) is the only model list. It is **llama-swap's config file** (llama-swap is the program that
starts, swaps and stops the model servers; llocal runs it in the background on `127.0.0.1:8100`). The file is written in
JSON, which is valid YAML, so it can be read and written without a YAML library. Keep it JSON.

Keys for programs outside llocal that use llama-swap go into a top-level `"apiKeys"` list, as llama-swap expects them:
a key itself, or `"${env.NAME}"` for a key kept in an environment variable (set it before llocal starts). llocal adds its
own key (`LLOCAL_API_KEY`) and hands every key on to the llama.cpp servers too. Removing a key from the list locks that
program out.

The default model per role (assistant, sessions, agents, pictures, documents) is the user's pick in `%LOCALAPPDATA%\llocal\settings.json` under `defaults`,
else the first model of the fitting kind — nothing to write into an entry. llocal combines the model list with the settings changed in its Settings panel (`%LOCALAPPDATA%\llocal\overrides.json`) into
`%LOCALAPPDATA%\llocal\swap.yaml`, which is what llama-swap actually reads. llama-swap reloads within about 2 seconds of a
change, and a reload stops the running model. No restart of llocal is needed.

The full reference for every key is llama-swap's documentation:

- `docs/config.example.yaml` and `docs/kb/` in https://github.com/mostlygeek/llama-swap (the version in use is in
  `%LOCALAPPDATA%\llama-swap\CHANGELOG.md`; a copy of the example config is in `%LOCALAPPDATA%\llama-swap\config.example.yaml`).
- While llocal runs, llama-swap's own page is at http://127.0.0.1:8100/ui: live logs, a playground to test a model, and a
  **Help** page whose agent answers config questions from the real documentation. The same documentation tools are an MCP
  endpoint at http://127.0.0.1:8100/api/mcp.

## One model entry

```json
"qwen36": {
  "name": "Qwen 3.6 35B-A3B (3-bit)",
  "cmd": "${llama-server} -m ${env.LOCALAPPDATA}\\llama.cpp\\models\\Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf --alias qwen36 -c 40960",
  "proxy": "http://127.0.0.1:8090",
  "ttl": 0,
  "metadata": {
    "kind": "text",
    "note": "Fastest. Mixture of experts, whole model on the GPU.",
    "badges": ["MoE", "3B of 35B active", "MTP", "3-bit", "40k context"]
  }
}
```

- **The key** (`qwen36`) is the model's id: lowercase letters, digits and `-`. llocal uses it in chat requests, so for
  llama.cpp models pass the same id as `--alias`.
- **`name`**: the title on the model card.
- **`cmd`**: the command that starts the server.
  - For llama.cpp, start with the `${llama-server}` macro. It is defined at the top of `models.yaml` and already adds host,
    port 8090, flash attention, `--jinja` and the other options every model gets. Give every llama.cpp model
    `"proxy": "http://127.0.0.1:8090"`: the port is fixed so that the macro, every entry and llocal agree on it; only one model
    runs at a time, so they never collide.
  - Write paths with `${env.LOCALAPPDATA}` / `${env.USERPROFILE}` instead of `C:\Users\<name>\...`; `${env.LLOCAL_HOME}` is
    the llocal project folder (llocal sets it for every program it starts, including llama-swap and you). No wildcards: llama-swap runs the command as written.
- **`proxy`** and **`checkEndpoint`**: `proxy` is the address the server listens on when its port is fixed (llama.cpp 8090,
  Strata's `.bat` files always 8095, ComfyUI 8188); a server whose command takes `${PORT}` needs none. `checkEndpoint` is a path that answers 200
  once the server is ready (llama.cpp's default `/health` needs no entry; Strata uses `/v1/models`, ComfyUI `/system_stats`).
  A server with Strata's `/v1/status` gets its speed read from there and shown on the card.
- **`ttl`: always `0`.** llocal decides when models stop. A timeout would unload ComfyUI in the middle of a long video,
  because llocal talks to ComfyUI directly and llama-swap then sees no activity.
- **`metadata`**: llocal's own fields.
  - `kind`: `text`, `coding` or `image`, or a helper that does not chat: `vision`, `embedding`, `autocomplete` (the group on the left). The one image entry is ComfyUI, see "Pictures and video".
  - `note`: one sentence on the card.
  - `badges`: short facts. Hovering a badge explains it when it matches one of these: `MoE`, `… active`, `Dense`, `MTP`,
    `…-bit`, `Thinking`, `Vision`, `…k context`, `Experts from SSD`, `Experts in RAM`. For a server that is not llama.cpp,
    `…k context` is also what tells OpenCode how much the model can read (llama.cpp models: their `-c`), so keep it right.

Order in the file is the order on screen within each group.

## The embedding model

One entry may have `"kind": "embedding"`: llama-server in embedding mode (`--embedding --pooling cls`, its own `--port 8091`
after the macro's 8090) in a llama-swap group `{"swap": false, "exclusive": false, "persistent": true}`, so it stays loaded next
to the text model. llocal uses it for documents: every part of an uploaded document and every question get a vector, and the
parts that match a question are read in full. Without it, documents still work through their part summaries. The
`models` skill has the complete entry (BGE-M3). One entry may have `"kind": "autocomplete"`: a small chat model on the processor (its own `--port 8092`, in the same group) that suggests the user's next prompts and the rest of what they type; the `models` skill has it too (Qwen3.5 2B).

## Skills

The recipes for the common jobs are skills: one folder each under `skills/`, with a `SKILL.md` that starts with a
`name:` and a `description:` line between `---` markers, followed by the instructions. "Settings" lists them, and
the assistant reads the one that fits the request. Add your own job by dropping in a folder with a `SKILL.md`.

- `skills/models`: add, change, remove or download a model.
- `skills/agents`: the coding agents behind the "+ … session" entries of the chat list.
- `skills/tool-servers`: the MCP servers (tools for the models).
- `skills/look-for-updates`: after llocal's own update ("Update everything"), newer versions of the models here and what is
  left for the user (coding agents, llocal's Python packages); llocal updates the programs, tool servers, ComfyUI, Strata and Kinetograph itself.
- `skills/setup-environment`: make a model from a GitHub project or a similar source run inside llocal, by the
  project's own install instructions. The install itself is done by a coding agent session or the user; the
  assistant only writes the entry.

## Pictures and video

Pictures and video run on ComfyUI, a separate program llocal starts and stops like a model. llocal builds its
workflows for it, so the entry and the files are fixed; another image model needs code changes in `app/comfy.py`.
ComfyUI needs about 40 GB of disk and a graphics card with 12 GB or more; everything goes under `%LOCALAPPDATA%`.

1. **ComfyUI portable**: `ComfyUI_windows_portable_nvidia.7z` from the newest release at
   github.com/comfyanonymous/ComfyUI/releases, unpacked into `%LOCALAPPDATA%\comfyui-dl` so that
   `%LOCALAPPDATA%\comfyui-dl\ComfyUI_windows_portable\ComfyUI\main.py` exists (7-Zip: `winget install 7zip.7zip`,
   then `"%ProgramFiles%\7-Zip\7z.exe" x <file> -o<folder>`).
2. **Weights** go into `ComfyUI_windows_portable\ComfyUI\models\<folder>`, each from
   `https://huggingface.co/<repo>/resolve/main/<path>`:
   - from `Comfy-Org/MOSS-Image`: `diffusion_models/moss_image_sft_int8_convrot.safetensors` → `diffusion_models` (int8: the same pictures as bf16, much faster),
     `text_encoders/qwen3.5_9b_w4a8_gptq.safetensors` → `text_encoders` (MOSS's own text model, which also writes the
     picture prompts and describes uploads), `vae/flux2-vae_small.safetensors` → `vae`.
   - from `akhaliq/MOSS-Image-SFT-4-steps`: `moss_image_sft_4step_v2.0.safetensors` → `loras` (the model choice "MOSS, fast").
   - from `Comfy-Org/Qwen-Image-2.1` (pictures from refs: one ref, combining, story scenes):
     `diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors` → `diffusion_models`,
     `diffusion_models/qwen_image_2.1_int8_convrot.safetensors` → `diffusion_models` (the model choice "Qwen-Image, full"),
     `text_encoders/qwen3vl_8b_w4a8.safetensors` → `text_encoders`, `vae/qwen_image_2.1_vae_bf16.safetensors` → `vae`.   - from `Comfy-Org/Wan-2.2` (video and GIF): `split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors` →
     `diffusion_models`, `split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` → `text_encoders`,
     `split_files/vae/wan2.2_vae.safetensors` → `vae`. Not needed for pictures alone.
3. **The entry**, exactly one with `"kind": "image"`:

```json
"moss": {
  "name": "Pictures & video (ComfyUI)",
  "cmd": "${env.LOCALAPPDATA}\\comfyui-dl\\ComfyUI_windows_portable\\python_embeded\\python.exe -s ${env.LOCALAPPDATA}\\comfyui-dl\\ComfyUI_windows_portable\\ComfyUI\\main.py --windows-standalone-build --port 8188 --disable-assets --disable-auto-launch --extra-model-paths-config ${env.LLOCAL_HOME}\\comfy\\extra_paths.yaml",
  "proxy": "http://127.0.0.1:8188",
  "checkEndpoint": "/system_stats",
  "ttl": 0,
  "metadata": { "kind": "image", "note": "Pictures, changes, combinations and short videos.", "badges": ["MOSS-Image", "Qwen-Image 2.1", "Wan 2.2 5B"], "imageModel": "moss_image_sft_int8_convrot.safetensors" }
}
```

`--extra-model-paths-config` loads llocal's own nodes from `comfy/nodes` (pictures travel inside the job, never as
files); `--disable-assets` and `--disable-auto-launch` keep ComfyUI from indexing files and opening a browser tab.
`imageModel` names the file in `diffusion_models` that draws; the video files are found by their fixed names.

## The assistant's session in "Settings"

A request to the llocal assistant that needs a change ("add …", "download …", "remove …") opens a terminal session: OpenCode with a local model on copies of `models.yaml`, `agents.yaml`, `mcp.yaml` and `skills/` (in
`%LOCALAPPDATA%\llocal\assistant-work`), with the task in `REQUEST.md`, this file and the fitting skill as its instructions. It may only edit those copies, read GGUF facts,
search Hugging Face and run llama-swap's check; it talks with the user in the terminal and, only when they agree, runs `llocal.py assistant-apply`, which has llocal
validate the copies, write them into the real files, restart the tool servers and start the downloads — never the model itself. Coding agents see what is installed through llocal's tool server `llocal-features` (`overview`); changes go through an assistant session.

## Check before you finish

1. `"%LOCALAPPDATA%\llama-swap\llama-swap.exe" -validate -config models.yaml` prints `config is valid`.
2. In llocal, the model appears in its group; tapping its card makes it reach "ready" (the Console shows the server's own output if not).
3. A short chat answers. Speeds appear on the card after the first answer.

Only one model runs at a time: starting one stops the others, including ComfyUI with any pictures still in its queue.
Check llocal's queue is empty before testing a model.
