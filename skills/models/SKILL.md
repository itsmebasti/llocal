---
name: Models
description: Add, change, remove or download a model: a llama.cpp GGUF from Hugging Face or Ollama's library, or any other server by its start command.
---

# Models

Before you pick a file, call the `fit` tool of the llocal-features tool server: it tells whether a file fits the graphics card at a context size, before anything is downloaded, and the largest context that fits.

Read ASSISTANT.md in the llocal folder first: it explains the files and the entry format.

- **A new GGUF for llama.cpp**: copy an existing llama.cpp entry, change the id, `--alias`, `-m` path and name. Check the
  file's facts for the badges: the "Settings" menu reads them from the file (experts, bits, multi-token prediction
  layers). Useful options: `-c <tokens>` context, `--spec-type draft-mtp --spec-draft-n-max 2` when the model has MTP
  layers, `--model-draft <file>` for a separate draft model, `-ctk q8_0 -ctv q8_0` to halve the context's memory,
  `--reasoning-budget 1024` to cap thinking, `--mmproj <file>` for pictures.
- **Any other server** (vLLM, a `.bat`, an Ollama-compatible server): `cmd` starts it, `proxy` names its fixed address,
  `checkEndpoint` a path that answers once it is ready. It must speak the OpenAI chat API (`/v1/chat/completions`) to be
  usable in llocal's chat.
- **Remove a model**: delete its entry. The model files stay on disk.
- **The facts of a GGUF file** (experts, bits, MTP layers, trained context) for the badges:
  `py -3.12 llocal.py inspect "<path to the .gguf>"`.
- **Download a model from Hugging Face**: `py -3.12 llocal.py hf-search "<words>"` lists GGUF repos (most downloaded
  first); `py -3.12 llocal.py hf-files "<repo>"` lists the repo's single-file GGUFs with their size in GB plus the
  architecture, parameter count and trained context. Prefer the maker's own repo or `unsloth`; pick one quantization that
  fits the graphics card (your task names its memory) with room for context (a 4-bit file of about 10 GB for a dense 27B model, 3-bit for 35B
  MoE). Then write a normal llama.cpp entry whose `-m` path is `${env.LOCALAPPDATA}\llama.cpp\models\<file name>` and add
  to its `metadata`:
  `"download": {"repo": "unsloth/Qwen3.6-35B-A3B-GGUF", "file": "Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf", "gb": 13.2}`.
  A second file from the same repo that the entry needs (a vision model's `--mmproj`, a `--model-draft`) goes into
  `"extra": ["mmproj-F16.gguf"]`, and `gb` counts every file.
  Badges come from `hf-files`' facts, since the file is not there yet. llocal lists the download with its size and source
  before "Apply", checks the free disk space, and downloads the file afterwards (progress in the queue and on the card);
  the model can be started when the download is done. The `download` field stays as the record of where the file came from.
- **A model that streams its weights from disk while it works** (Strata's packs, not `${llama-server}`): add `"files": [...]`
  to its `metadata` with those files or folders (`${env.…}` allowed), so the card shows how much is read from the SSD. Leave it
  out for ComfyUI: it loads each workflow's models whole when a job needs them, so files it is not using are not "read from
  disk". llama.cpp entries need nothing: their files come from `-m`,
  `--model-draft` and `--mmproj`.
- **Download from Ollama's library instead**: `py -3.12 llocal.py ollama-files "qwen3:8b"` reads the library entry
  (`name:tag` as on ollama.com/library; there is no search, so use a name you know) and prints the file names llocal will
  use and their sizes: the model file `<name>-<tag>.gguf` and, for models that see pictures, `<name>-<tag>-mmproj.gguf`.
  The entry's `-m` path is `${env.LOCALAPPDATA}\llama.cpp\models\<name>-<tag>.gguf` (add `--mmproj` with the mmproj file
  when there is one), and its `metadata` gets `"download": {"ollama": "qwen3:8b", "gb": 5.2}` (the sum of the sizes).
  Ollama's files are plain GGUFs, so llama.cpp runs them; Ollama's own quantization is usually 4-bit (`Q4_K_M`).

## Measuring a model (the bench)

`py -3.12 llocal.py bench <model id>` measures an installed model on this machine as a queue job of the running llocal and
prints its row (also appended to `%LOCALAPPDATA%\llocal\bench.json`): load time, reading and writing speed at about 1k and 8k
tokens, whether input over the context is refused, whether thinking stays within its budget, three tool-call probes, a German
question, and the graphics card's state while it ran. Its `verdict` names the jobs the model suits (`assistant`, `sessions`,
`coding agents`, `documents`) and plain warnings. Bench a new or changed model before writing its `note`, its badges or
suggesting it as a default, and write what the numbers show ("fast, good for the assistant") rather than the numbers
themselves — the cards show measured speeds on their own. A warning that the card was held back by heat means the speeds
may be low: say so and measure again later rather than judging the model by them. With `--strengths` the row also gets
`strengths` (share of right answers on public sets: math, German, knowledge, science, code, tool calls) and the verdict
`strongAt`/`weakAt`; it takes half an hour or more, so run it when the user asks or before suggesting a new default.

## The embedding model (for documents)

llocal looks for one entry with `"kind": "embedding"`; it turns document parts and questions into vectors so the
matching parts are read in full. When the user asks for document search, an embedding model or "sharper lookups in
documents", add this entry — nothing else of llocal needs to change:

- **Embedding models are small**: a few hundred MB to about 1 GB. One that is several GB (a 7B or 12B "embedding" fine-tune)
  is the wrong pick — it could not stay loaded next to the text model. Prefer the maker's own model over third-party
  fine-tunes: Google's **EmbeddingGemma** (`ggml-org/embeddinggemma-2-GGUF`, or `ggml-org/embeddinggemma-300M-GGUF`) when
  the user says Gemma, **BGE-M3** (`gpustack/bge-m3-GGUF` or `ggml-org/bge-m3-Q8_0-GGUF`, multilingual) otherwise. Find
  the file with `hf-search` and `hf-files <repo>`; take the Q8_0 file and write its `download` with the size.
- Leave the pooling to the model file (no `--pooling`): EmbeddingGemma pools by mean, BGE-M3 by CLS, and the GGUF carries the right one.
- Run it on the processor (`-ngl 0 --device none`): it then takes no graphics card memory from the text models, and a small
  embedding model is about as fast there per question; indexing is slower, but small next to the text model summarizing each part.
- The `--alias` in `cmd` must be the entry's own id (`embed` below); llocal asks llama-swap for the model by that id.
- The entry runs llama-server in embedding mode on **its own port 8091** (the macro's 8090 belongs to the text models;
  a later `--port` wins), and sits in a llama-swap **group that stays loaded next to the text model**:

```json
"embed": {
  "name": "BGE-M3 embeddings",
  "cmd": "${llama-server} -m ${env.LOCALAPPDATA}\\llama.cpp\\models\\bge-m3-Q8_0.gguf --alias embed --embedding -ngl 0 --device none -c 8192 -ub 8192 --port 8091",
  "proxy": "http://127.0.0.1:8091",
  "ttl": 0,
  "metadata": { "kind": "embedding", "note": "Finds the parts of a document that match a question.", "badges": ["Embeddings", "Multilingual", "8-bit"],
                "download": { "repo": "gpustack/bge-m3-GGUF", "file": "bge-m3-Q8_0.gguf", "gb": 0.6 } }
}
```

and, at the top level of `models.yaml` next to `"models"`:

```json
"groups": { "processor": { "swap": false, "exclusive": false, "persistent": true, "members": ["embed"] } }
```

`persistent` keeps the small embedding model loaded while text models swap (on the processor it holds about 0.6 GB of RAM and no
graphics memory; loading it again would cost two seconds per question); `exclusive: false` lets it load without
unloading them. Keep the file name in `cmd` and `download` the same.

## An Autocomplete model

llocal looks for one entry with `"kind": "autocomplete"`: a small chat model on the processor that suggests the user's next
prompts after an answer and the rest of a prompt while they type. It must answer in about a second without the graphics card,
so it is small: **Qwen3.5 2B** (`unsloth/Qwen3.5-2B-GGUF`, file `Qwen3.5-2B-Q4_K_M.gguf`, 1.3 GB). The 0.8B is faster but
ignores the user's language and writes as the assistant. It runs on **its own port 8092** with `-ngl 0 --device none -t 8 -c 4096`,
`--alias autocomplete`, and joins the `processor` group above (`"members": ["embed", "autocomplete"]`), so it stays loaded
next to the text model.
