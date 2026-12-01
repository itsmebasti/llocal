# Architecture decision records

The decisions that shape llocal and are in force now, each with its why. Read these rules before writing or changing a
record; they hold for every session and every agent.

## When to write one

A record is for a choice between real alternatives that shapes how llocal is built or used and is easy to get wrong
again: an approach or library picked over another, a direction reversed, a naming rule, a constraint the code must keep.

Not a record: a feature or how it works (`ARCHITECTURE.md`), what the user does (`WIKI.md`), a bug fix, a routine choice that
follows an existing pattern, a plan, an idea or anything not built yet.

## How to write one

One decision per record; a second "and also" is a second record. The file is `NNNN-short-title.md` with the next free
number, and the record is short:

```
# ADR-NNNN: <the decision in a few words>

- Date: YYYY-MM-DD
- Status: Accepted

## Context
The problem and the forces: what the user asked, the constraints, what was measured. Facts, no story of the session.

## Decision
What is chosen, in the present tense, with the names the code uses.

## Rejected
Each alternative weighed and why not, one line each. An approach that was tried and failed goes here with what showed it.

## Consequences
What follows from it, good and bad.
```

Never in a record: to-do lists, "not yet" or next steps, numbers that change (counts, scores, timings: name where to
read them live), mechanics that belong in `ARCHITECTURE.md`.

## When a decision changes

Write a new record. It carries over what still holds of the old one and names the old approach under Rejected, with
why it was left. Then delete the old record (git keeps it), remove its row below and reword every reference to its
number. A record whose names change in a rename gets the new names. Only decisions in force are in this folder, so no
session takes a dead one for the current way. (Common practice keeps superseded records with a status line; here they
go, because agents read this folder as instructions.)

## Records

| ADR | Decision | Status |
|---|---|---|
| [0004](0004-pictures-through-comfyui-with-moss-text-model-as-prompt-writer.md) | Pictures go through ComfyUI workflows built by llocal; MOSS's own text model writes the picture prompts. | Accepted |
| [0005](0005-pictures-stored-by-llocal-with-a-json-sidecar.md) | llocal stores pictures itself, each with a JSON sidecar; ComfyUI keeps no copy. | Accepted |
| [0006](0006-native-pywebview-window-and-hidden-model-servers.md) | A native pywebview window makes llocal one process; model servers run hidden with an in-app console. | Accepted |
| [0007](0007-picture-changes-as-img2img-with-a-minimal-prompt-rewrite.md) | Picture changes are img2img from the selected picture with a minimal prompt rewrite. | Accepted |
| [0009](0009-private-session-in-memory-wiped-at-the-end.md) | A private session keeps everything in memory and wipes llocal, ComfyUI and model memory at the end. | Accepted |
| [0010](0010-pictures-pass-comfyui-as-data-through-own-nodes.md) | Pictures pass into and out of ComfyUI as base64 through llocal's own nodes; ComfyUI and llama-server are locked down. | Accepted |
| [0011](0011-video-with-wan-2-2-in-the-same-comfyui.md) | Video and GIF use Wan 2.2 TI2V-5B in the same ComfyUI, decoded in tiles, at most 5 s. | Accepted |
| [0012](0012-model-cards-badges-from-config-and-measured-speeds.md) | Model cards show hand-written badges and measured read and write speeds. | Accepted |
| [0014](0014-llama-swap-as-model-switcher-with-models-yaml.md) | llama-swap switches the models; `models.yaml` (JSON) is its config; ttl 0; llama.cpp fixed on port 8090. | Accepted |
| [0018](0018-per-model-settings-as-overrides.md) | Per-model settings are overrides merged into a generated `swap.yaml`, with a llama-fit-params estimate. | Accepted |
| [0019](0019-chats-saved-by-the-server-as-json-files.md) | Chats are JSON files saved by the server; the whole chat is resent, thinking and tool results are not. | Accepted |
| [0020](0020-assistant-agent-opencode-on-copies-with-apply.md) | The assistant is OpenCode run headless on copies of the config files; only Apply writes them. | Accepted |
| [0022](0022-mcp-servers-in-mcp-yaml-and-self-hosted-searxng.md) | MCP servers are listed in `mcp.yaml` for chat and harnesses; web search runs on a self-hosted SearXNG. | Accepted |
| [0023](0023-phone-access-on-a-second-port-with-an-access-code.md) | Phone access is an opt-in second server on port 7880 with an access code cookie. | Accepted |
| [0025](0025-shared-sessions-text-and-pictures-in-one-chat.md) | A chat holds text and pictures; focus and refs select pictures; the picture model sees only the current prompt. | Accepted |
| [0026](0026-memory-bars-from-windows-per-process-counters.md) | Memory bars are measured from Windows' per-process GPU and private-RAM counters. | Accepted |
| [0027](0027-one-llocal-instance-per-pc.md) | Only one llocal instance runs per PC. | Accepted |
| [0028](0028-one-gpu-queue-for-every-job.md) | Every job, including chat answers and model loads, waits in one queue for the graphics card. | Accepted |
| [0030](0030-tool-rounds-limited-then-a-final-answer.md) | A chat answer gets at most 10 tool rounds, then one turn without tools. | Accepted |
| [0032](0032-input-never-waits-and-the-server-saves-each-answer.md) | The input never waits; the server writes each answer right below its own prompt. | Accepted |
| [0033](0033-per-device-page-state-in-browser-storage.md) | Page state and unsent input are kept per device in the page's own storage. | Accepted |
| [0034](0034-exact-version-pins-without-an-age-rule.md) | Dependencies are pinned to exact versions; there is no minimum-age rule. | Accepted |
| [0035](0035-phone-gets-settings-and-the-whole-menu.md) | The phone gets Settings and the whole menu; only a few PC functions stay PC-only. | Accepted |
| [0036](0036-sensors-from-nvidia-smi-and-asus-acpi.md) | Sensors come from nvidia-smi and ASUS's ACPI device, read-only. | Accepted |
| [0037](0037-assistant-as-a-pinned-chat.md) | The llocal assistant is a pinned chat on the normal chat path. | Accepted |
| [0038](0038-model-downloads-from-hugging-face-and-ollama-by-llocal.md) | The assistant finds models on Hugging Face or Ollama's library; llocal downloads them after Apply. | Accepted |
| [0039](0039-server-follows-comfyui-progress-for-all-devices.md) | The server follows ComfyUI's progress itself and serves it to every device; the console travels as deltas. | Accepted |
| [0042](0042-skills-folders-replace-the-settings-forms.md) | The assistant's recipes are skills folders; the manual Settings forms are removed. | Accepted |
| [0044](0044-terminal-inside-llocal.md) | Coding harnesses run in a terminal inside llocal, also on the phone. | Accepted |
| [0045](0045-the-assistant-finds-chats.md) | The assistant finds chats and shows them as cards; the search box is gone. | Accepted |
| [0046](0046-a-package-and-a-web-folder.md) | The server is a package `app/` with one module per concern, the page lives in `web/`, tests in `tests/`. | Accepted |
| [0047](0047-compacting-on-the-servers-rejection.md) | A chat is compacted when llama-server rejects the prompt as too long (and on `/compact`), not on a token estimate. | Accepted |
| [0048](0048-local-config-grows-from-shipped-defaults.md) | The model, harness and MCP lists live in the data folder and grow from shipped `defaults/`; the first start fetches llama.cpp, llama-swap and one starter model. | Accepted |
| [0049](0049-a-minimal-mcp-client-instead-of-the-sdk.md) | A 45-line stdio MCP client of llocal's own, not the MCP SDK. | Accepted |
| [0051](0051-harness-sessions-remembered-and-resumed.md) | Harness sessions are remembered (harness, model, folder, the harness's own session id) and resumed with `--session` / `--resume`. | Accepted |
| [0053](0053-one-setup-skill-from-the-projects-own-instructions.md) | One `setup-environment` skill follows a project's own install instructions; no recipe per program. The install runs in a coding harness session, the assistant writes the entry. | Accepted |
| [0054](0054-a-windows-notification-when-a-job-ends-in-the-background.md) | A Windows notification (PowerShell balloon tip) when a job ends while llocal is in the background; not for the phone, loads or uploads. | Accepted |
| [0055](0055-resume-at-start-retry-after-a-drop-numbered-sessions.md) | Unanswered prompts go back into the queue at start; a connection dropped before any answer means compact and retry; sessions carry a running number. | Accepted |
| [0056](0056-an-idle-harness-session-yields-the-card.md) | A harness session that has not used its model for a minute lets the next job run; its next request waits for the swap back. | Accepted |
| [0058](0058-long-documents-read-in-parts-indexed-by-summaries.md) | Documents are cut into parts, each summarized as the index, read in full through `read_document_part`; embeddings as the later upgrade. | Accepted |
| [0059](0059-a-private-session-belongs-to-one-window.md) | A private session belongs to one window (a window id header); other windows see its jobs as private blocks they may still stop or move. | Accepted |
| [0061](0061-the-assistant-is-a-harness-session.md) | The assistant is a harness session in the terminal: a conversation on the work copy, applied by `llocal.py assistant-apply` when the user agrees there. | Accepted |
| [0062](0062-agents-not-coding-harnesses.md) | OpenCode and Claude Code are agents, in the interface and in the code (`agents.yaml`, `/api/agents`, `agent-sessions.json`); files from before are renamed at start. | Accepted |
| [0063](0063-a-default-model-per-role.md) | One default model per role (assistant, sessions, each agent, pictures, documents) in `settings.json`, set in the Settings panel; the assistant always uses its own, sessions start with theirs. | Accepted |
| [0064](0064-children-end-with-llocal.md) | llocal's process sits in a Windows job that kills its children when it ends; what it opens for the user starts outside. | Accepted |
| [0065](0065-agents-reach-models-through-llocal.md) | Agents reach the models through llocal, which puts the session's current model into each request; a card click switches at the next Enter, the job follows. | Accepted |
| [0066](0066-a-bench-the-assistant-runs.md) | A bench measures one model as a queue job and says which jobs it suits; the assistant runs it before writing a model's note or default. | Accepted |
| [0067](0067-no-context-prefix-on-embedded-parts.md) | Parts are embedded without the document name and summary in front: tried, the whole-document eval got worse. | Accepted |
| [0068](0068-strengths-from-public-eval-sets.md) | A model's strengths come from public eval sets run by Inspect AI in an environment of its own, on the same sample for every model. | Accepted |
| [0070](0070-the-assistant-in-the-code-too.md) | The assistant is called the assistant in the code, files, routes, data and old records too; the ⚙ panel is Settings. | Accepted |
| [0071](0071-agents-call-llocals-features-and-hand-tasks-to-each-other.md) | Agents call llocal's features, a list of typed functions that code runs; `delegate` hands a task to another model as a queued run whose answer wakes the asking agent. | Accepted |
| [0072](0072-working-versions-to-fall-back-to.md) | Every start keeps its code as a git snapshot; `start.py` runs an earlier working version from its own folder when a change breaks the start, and can open a repair session. | Accepted |
| [0073](0073-an-agent-session-takes-the-card-with-its-first-model-request.md) | An agent session starts at once and takes the graphics card with its first model request; then it holds it until it ends. | Accepted |
| [0074](0074-agents-commit-their-work-and-back-up-pushes-it.md) | Agents commit their work with a message, Back up commits and pushes the project, the config files keep a local history. | Accepted |
| [0076](0076-missing-features-are-offered-to-a-coding-agent.md) | A feature llocal lacks is offered with a button that opens a coding agent session on llocal's own folder to build it. | Accepted |
| [0077](0077-a-vision-model-describes-pictures.md) | A vision model of its own, the describer, describes uploaded pictures on the graphics card through the queue. | Accepted |
| [0078](0078-sessions-started-from-a-chat-open-in-the-background-as-a-card.md) | Sessions started from a chat open in the background and show as a card to click. | Accepted |
| [0079](0079-autocomplete-is-a-small-model-on-the-processor.md) | A small model on the processor, kind `autocomplete`, suggests the next prompts and the rest of what is typed, outside the queue. | Accepted |
| [0080](0080-llocal-runs-the-whole-update-itself.md) | "Update everything" is one queue job in llocal without a model or a question; failures are named and put back, the rest is left for the user; looking further is an optional assistant session. | Accepted |
| [0081](0081-voice-through-whisper-cpp-and-piper-on-the-processor.md) | whisper.cpp's small model hears and Piper speaks, German or English, as programs on the processor outside the queue. | Accepted |
| [0082](0082-the-phone-link-is-https-with-llocals-own-certificate.md) | The phone port speaks https with a certificate from llocal's own authority, made with Git's openssl. | Accepted |
| [0083](0083-a-refused-picture-prompt-draws-from-the-users-words.md) | The picture prompt is written in a short job first; a refusal draws from the user's words, noted on the picture. | Accepted |
| [0084](0084-story-scenes-build-on-the-previous-picture.md) | Story scenes are drawn one after another, each with the scene before as its reference picture. | Accepted |
| [0085](0085-a-document-that-fits-is-read-whole.md) | A document taking at most half of the model's memory is read whole and given in full with every question. | Accepted |
| [0086](0086-the-assistant-chat-searches-looks-up-and-prepares-models.md) | The assistant chat searches Hugging Face, looks up files and their fit and prepares adding or removing a model with llocal's features; the user applies it with a button. | Accepted |
| [0087](0087-model-servers-want-a-key-and-llocal-answers-only-its-own-pages.md) | llama-swap and the llama.cpp servers want the key `LLOCAL_API_KEY` from the user's environment; llocal answers only its own pages and IP or localhost addresses. | Accepted |
| [0088](0088-a-model-card-click-loads-the-model-when-nothing-works.md) | A card click picks the model and loads it when no job waits or runs, swapping out an idle model. | Accepted |
| [0089](0089-terminals-in-the-middle-column-and-one-card-per-agent-session.md) | Terminals show in the middle column; an agent session has one card, open or not, and × removes it. | Accepted |
| [0090](0090-the-user-picks-which-model-draws-a-picture.md) | Render settings choose the model (MOSS detailed with its steps, CFG and sampler; MOSS fast; Qwen-Image, which edits to change) and the seed. | Accepted |
| [0091](0091-references-are-drawn-by-qwen-image-edit.md) | Combinations of refs and story scenes after the first are drawn by Qwen-Image 2.1 Turbo; MOSS writes the instruction. | Accepted |
| [0094](0094-a-change-of-one-picture-is-written-as-the-result-and-what-stays.md) | The prompt writer turns a change of one picture into the finished result plus what stays (`EDIT_INSTRUCTIONS`). | Accepted |
| [0093](0093-qwen-image-in-full-is-a-fourth-model-choice.md) | Qwen-Image 2.1 in full (int8) is a fourth picture model with its own steps, guidance and sampler (40, CFG 1, euler by default); refs are drawn by it when picked, by Turbo otherwise. | Accepted |
| [0092](0092-moss-runs-in-int8-with-a-step-cache.md) | MOSS runs in int8 with EasyCache on by default; MOSS fast takes more steps for bigger pictures. | Accepted |
