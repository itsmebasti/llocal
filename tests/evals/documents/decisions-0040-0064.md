# ADR-0040: Naming: "coding harnesses", not "coding tools"

- Date: 2026-10-28
- Status: Superseded by ADR-0062

## Context

The OpenCode and Claude Code launchers (ADR-0017) were called "coding tools", chosen as plain words. For the user "harness" is the precise term, and "tool" clashed with the MCP tool servers listed right below them. After the rename to "agent harnesses", the user pointed out that llocal itself is a harness: it holds the conversation, hands models tools and runs what they ask for (the chat tool loop, the assistant's action loop, the picture pipeline).

## Decision

They are called "coding harnesses" in the interface and docs: llocal is the harness, and OpenCode and Claude Code are the coding harnesses it can launch. In code and files the short form is used: `harnesses.yaml` with the key `harnesses`, `/api/harnesses`, and the `harnesses` flag on entries in `mcp.yaml`. A pending assistant work copy was converted so its Apply still worked.

## Consequences

- "Tools" now means only MCP tools for models.
- Older notes and commits still say "coding tools", `tools.yaml` or "agent harnesses".


# ADR-0041: Private session per device

- Date: 2026-10-28
- Status: Superseded by ADR-0059

## Context

A private session (ADR-0009) was one switch for the whole server: the phone and the PC went private together. The user wanted private and normal use at the same time ("private per window"), and a second llocal instance was ruled out (ADR-0027).

## Decision

Each device has its own private session. The page keeps a random device id in its storage (`llocal-device`) and sends it as the cookie `llocal_device`. A thread-local `session` resolves each request to that device's in-memory stores while its private session runs, and to the shared disk stores otherwise; the private flag sits on the session. Speeds and memory are not written while any device is private. The model servers are restarted, clearing their memory, when the last private session ends. On the phone, a purple lock in the top bar marks a private session; on the PC the bar above the chat turns purple.

## Consequences

- Private pictures and chats of one device never show on the other and never touch the disk.
- Models and the graphics card stay shared, so a private device's prompt can sit in the model's cache until the last private session ends.
- Clearing the browser storage gives a device a new id.


# ADR-0042: Skills folders for the assistant; the Setup forms are removed

- Date: 2026-10-28
- Status: Accepted

## Context

The assistant followed one long `ASSISTANT.md`, and Setup still had the manual forms from ADR-0015. In Claude Code and OpenCode a skill is an instruction file (`SKILL.md`) that teaches an agent one job, which is what the assistant's recipes are. The user wanted the forms gone and the work done through the assistant.

## Decision

The recipes are skills: one folder each under `skills/`, with a `SKILL.md` that starts with `name:` and `description:` between `---` markers, followed by the instructions. They are grouped by the file each one edits: `models` (add, change, remove or download a model), `agents` and `tool-servers`. The lookup commands stay commands of `llocal.py`. Setup lists the skills; the assistant gets a copy of them and reads the fitting one. A new job is a new folder. The manual forms (add a GGUF file, add another server, edit, add a harness) and their endpoints are removed; Remove stays as the one direct button. `ASSISTANT.md` remains the reference for the files and the entry format.

## Consequences

- Adding a maintenance job needs no code.
- Every change except Remove goes through the assistant and a local model.


# ADR-0043: Assistant proposals in the assistant chat, answered by the picked model

- Date: 2026-10-28
- Status: Superseded by ADR-0061

## Context

To set something up, the user had to go to the Setup panel; an `start_assistant_session` action from the assistant only opened that panel and ran the request there. The user asked why a change cannot be approved in the chat as a proper conversation. The assistant's model was also still a separate dropdown in Setup, a leftover from the assistant bar (ADR-0029), although the assistant had become a normal chat (ADR-0037).

## Decision

`start_assistant_session` runs on the server inside the assistant's job. The assistant's result (answer, changes, validity) is saved on the assistant's answer as `assistant`, and the chat shows it with Apply and Discard. `/api/assistant/agent/apply` or `/discard` with the chat records the outcome on that message, and later turns of the assistant see it, so "no, for the chat too" runs the assistant again with the corrected request. The assistant's instructions send every request to add, install, download, change or remove a model, MCP server or coding harness to `start_assistant_session`. The Setup panel is now an overview (skills, models, harnesses, tool servers, Remove).

The assistant chat is answered by the text model picked on the left, like any chat. When the picture model or nothing is picked, it falls back to the last text model used there, which `settings.json` remembers as `assistantModel`; the assistant uses that model too. The dropdown in Setup and `/api/assistant/assistant` were removed.

## Consequences

- Setup happens in one conversation, with nothing changed until Apply.
- An assistant run holds the GPU turn of the assistant's job for as long as it works; Stop on its queue row ends it (ADR-0060).


# ADR-0044: Coding harnesses run in a terminal inside llocal, also on the phone

- Date: 2026-10-28
- Status: Accepted (supersedes ADR-0017)

## Context

"Open in OpenCode / Claude Code" started the harness in a separate Windows Terminal window (ADR-0017), which only works on the PC. A project chat that drives the harnesses headless through their APIs was considered and rejected by the user: a second interface to keep up that nobody needs. The question became whether the real command-line programs can simply run inside llocal.

## Decision

llocal hosts a real terminal: a Windows pseudo console (ConPTY) through `pywinpty`, shown with xterm.js and its fit addon, both vendored into `vendor/` so the app stays offline. `/api/terminals` opens one (a harness in a project folder, or a plain PowerShell from ☰ → Terminal), lists them, streams output as an event stream with a sequence number (a reconnecting page replays what it missed), takes keystrokes and resizes, and closes one by killing its whole process tree. Terminals outlive the page, show as tabs, and end with llocal. The harness command and environment are built as before; only the Windows Terminal launch is gone. On the phone the folder is typed (remembered on the device) and a key row supplies Esc, Tab, Ctrl+C, arrows and Enter.

## Consequences

- The harnesses work from the phone, in a 40-to-80-column terminal, with the full program rather than a reimplementation.
- `pywinpty` is a new Python dependency; xterm.js is vendored (about 300 KB).
- Anyone with the phone link gets a shell on the PC; the link must stay private.
- Windows Terminal's tabs and font settings are no longer available for these sessions.


# ADR-0045: The assistant finds chats; the search box is gone

- Date: 2026-10-28
- Status: Accepted

## Context

The chat list had a text search over titles, prompts and picture descriptions, and the assistant's `show_chats` action showed matches as small chips. Two ways to find a chat, one of them a plain substring match.

## Decision

The search box and its endpoint are removed. Finding a chat is the assistant's job: its prompt already carries every chat's title, prompts and picture descriptions, and `show_chats` renders the matches with the same cards as the chat list (one `chatCard` function, cover picture included); a tap opens the chat. The "+ New chat" card lost its note and uses the accent colour.

## Consequences

- One way to find things, in natural words, on both devices.
- Finding a chat costs an assistant turn (seconds) instead of a keystroke.
- The chat list in the assistant's prompt is the limit: the newest 80 chats, 300 characters each.


# ADR-0046: A package `app/`, a `web/` folder and `tests/`

- Date: 2026-10-28
- Status: Accepted (supersedes the single file of 0001)

## Context

`llocal.py` had grown to about 2300 lines and `index.html` to 2100 (styles and script inline). Finding a function meant searching one file, and a test had to import the whole program and overwrite its paths afterwards.

## Decision

The server is a package `app/`, cut by concern in dependency order: `config`, `state`, `console`, `pictures`, `chats`, `queue`, `models`, `comfy`, `assistant`, `mcp`, `assistant_work`, `terminal`, `sensors`, `phone`, `sessions`, `server`. A module imports only modules above it; the two places that would have pointed downwards are turned around: the queue asks ComfyUI to interrupt through a hook list (`state.interrupters`, filled by `comfy`), and the shared stores are created on first use inside `Session`. `llocal.py` keeps the start-up and the command-line helpers. The page is `web/index.html` with `web/app.css` and `web/app.js`, served next to `vendor/`. Tests live in `tests/`, each a plain script; `tests/isolated.py` sets `LOCALAPPDATA` and `LLOCAL_SWAP_PORT` before the app is imported, which is how the data folder and the llama-swap port are chosen.

## Consequences

- One place per concern; a change to pictures does not touch the chat code.
- The import order is the architecture: a new module goes where its imports allow, and a cycle is a design error, not something to patch with a late import.
- The data folder and swap port come from the environment, so a test needs no monkey-patching.
- Still one process, one page, no build step; the page is reloaded with F5 as before.


# ADR-0047: Compacting on the server's rejection

- Date: 2026-10-28
- Status: Accepted

## Context

A chat grows until it no longer fits the model's context (32k–40k tokens on the models here, bounded by the 16 GB graphics card). llama-server rejects such a request at once with HTTP 400 and `type: exceed_context_size_error`, before reading the prompt (verified on Qwen 3.6: a 60k-token request was refused immediately after the model loaded). Counting tokens on llocal's side is an estimate: characters per token differ by language and by model.

## Decision

The rejection is the trigger. The chat route catches it, has the same model write notes on the chat so far (`COMPACT_INSTRUCTIONS`, thinking off, nothing streamed to the page), stores them as a `summary` message before the prompt, and sends the prompt once more; a second rejection is an error under the prompt like any other. The model reads the latest notes as a system message plus what came after; the page keeps every message and shows the notes as a dashed card. `/compact` in the input runs the same step on request, as a queue job. No estimate, no percentage threshold: the first attempt costs nothing when it is refused, and compacting earlier than necessary throws away context the model could still use.

Context shift stays off in every llama.cpp entry, so a prompt is never shortened silently.

## Consequences

- Day-long chats work on a 40k window; the cost is one extra model turn per compaction and one cache miss.
- Chat terms: *compact* for chats, *condense* stays the picture-path merge.
- The gate only exists on llama.cpp. Ollama truncates silently instead of rejecting, so an Ollama entry would need its context in `metadata` and an estimate.
- A single document bigger than the window cannot be read by compacting; that needs reading in pieces, a feature of its own.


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


# ADR-0049: A minimal MCP client of llocal's own instead of the MCP SDK

- Date: 2026-10-27 (recorded 2026-10-29)
- Status: Accepted

## Context

The tool servers of ADR-0022 speak MCP over stdio: JSON-RPC 2.0, one JSON message per line. llocal's chat needs three calls from them: `initialize`, `tools/list` and `tools/call`. The official Python SDK brings asyncio, pydantic and a dozen packages into an app that is otherwise the standard library plus pywebview and pywinpty, and llocal's server is threads, not asyncio.

## Decision

`class McpServer` in `app/mcp.py`, about 45 lines, is the whole client. It starts the server through `cmd /c` (the `npx` launchers are `.cmd` files), sends `initialize` and `notifications/initialized` once and keeps the tool list; each request gets the next id under a lock and the reader takes lines until the answer with that id arrives; `call` returns the text parts of a `tools/call` result joined by newlines; `stop` kills the process tree. Nothing else of the protocol: no HTTP transport, no notifications from the server, no resources or prompts.

## Consequences

- No new dependency; the client is read in one screen.
- A server that writes anything but JSON lines to its stdout breaks the reader, and its stderr is dropped, so a misbehaving server shows only as "ended".
- Servers that offer only the HTTP transport cannot be used.
- One call at a time per server; the chat's tool loop is sequential anyway.
- When a server insists on a newer protocol version, the version string in `initialize` is the only thing to change.


# ADR-0050: Terminals in the middle column, harness sessions started from the chat list

- Date: 2026-10-29
- Status: Accepted (changes the placement of ADR-0044's terminal; ADR-0017 and ADR-0044 otherwise stand)

## Context

The terminal of ADR-0044 covered the whole window, and a harness was started from "Open in" buttons on each coding model's card. The user expected a terminal where the chat is, with the model list and the chat list still in view, and wanted harness sessions to start where chats start. Starting a harness needs a model and a folder; OpenCode and Claude Code cannot start without a model, so llocal has to ask for one when none is picked. Letting the llocal assistant choose the model in a conversation was considered and dropped: the assistant needs a loaded model to answer, so picking a model would first load one, then the harness would load its own.

## Decision

- The terminal panel and a model chooser live inside the middle column and replace the chat and its input while shown; the top bar with the drawer buttons stays.
- The chat list offers one "+ <harness> session" entry per harness in `harnesses.yaml`, next to "+ New chat"; the harness buttons on the model cards are gone. Open terminals are listed there too, like chats: selected while shown, × ends the program, opening a chat leaves the terminal running.
- A session uses the picked model when it is a coding model; otherwise the middle column shows the coding models (text models as a second row, or alone when there is no coding model) as buttons — one tap picks the model and goes on to the folder dialog.
- The assistant gets the action `start_session(harness_id, model_id, folder)`, so "start an OpenCode session with Coder in the llocal folder" works from its chat; without a folder the dialog asks.

## Consequences

- The phone gets the same: the terminal fills the middle, the chat drawer lists sessions and terminals.
- `harnesses` is read by the page once and shown in two places (chat list, chooser); the list in the Setup panel is unchanged.
- The terminal tabs are gone; switching terminals is a click in the chat list.


# ADR-0051: Harness sessions are remembered and resumed through the harness's own history

- Date: 2026-10-29
- Status: Accepted

## Context

The user wanted harness sessions kept like chats, to jump back into later. A terminal is a running program and cannot be stored; but OpenCode keeps every session in its own database (`~/.local/share/opencode/opencode.db`, with the folder, a title and the time) and Claude Code in a transcript per session (`~/.claude/projects/<folder slug>/<id>.jsonl`), and both resume a session by id (`opencode --session <id>`, `claude --resume <id>`).

## Decision

- When a harness terminal ends or is closed, llocal looks up the session the harness wrote for that folder since the terminal started (by folder and time; the newest wins), and saves harness, model, folder, that id and the harness's title in `%LOCALAPPDATA%\llocal\harness-sessions.json`. The record keeps the terminal's id, so a resumed terminal replaces its saved entry in the list and gives it back on close.
- The chat list shows saved sessions below the open terminals; a click opens the harness again in the folder with the resume flag appended to the usual command; × forgets the record only.
- The harness family is the existing `mcp` key of the harness entry (`opencode`, `claude`); a harness of another family is remembered without a session id and starts fresh.
- Nothing is recorded while any device is in a private session.

## Consequences

- The terminal text is not kept; the harness redraws the conversation on resume. A session the harness never wrote (closed before the first prompt) is remembered by name only and starts fresh.
- llocal reads another program's files: OpenCode's database read-only through SQLite, Claude Code's transcript for its first user line. A change in their layout breaks the lookup, not the terminal.


# ADR-0052: Harness sessions are queue jobs that hold the graphics card; same-model prompts ride along

- Date: 2026-10-29
- Status: Accepted (changes ADR-0028's "harness terminals are not queued")

## Context

A harness talks to llama-swap directly. With the one queue of ADR-0028 a chat for another model could swap the harness's model out in the middle of its work, and the next harness request would reload it (a minute for the big coding model). The user proposed: a session is a job that goes next in the queue, its terminal opens at once and says that it waits, it holds the turn until the user ends it, and chats queue behind it. Letting only the session use the card would also block the llocal assistant and every chat while the harness sits idle.

## Decision

- Opening a harness session creates the terminal entry immediately, with llocal's own line in it ("waits for its turn…"), and a queue job of kind `harness` that is inserted right after the running job. When its turn comes the program is started in the terminal; the job holds the turn until the program ends or the session is closed. Stop on the queue row, × on the entry and closing llocal all end the program and release the turn.
- Jobs for the session's own model ride along: they run while the session holds the card (llama-server serves one request at a time anyway) and do not take the turn. Jobs for other models, loads and pictures wait. A rider left alone when the session ends becomes the holder, so the queue goes on.
- A session stopped before its turn ends its terminal with a note and leaves no saved session.
- Plain terminals and the assistant are unchanged (the assistant was a job already).

## Consequences

- The assistant answers during a session only when it uses the session's model; otherwise its question waits, which the queue shows.
- Two sessions with different models run one after the other; the second waits with its terminal open.
- The page learns about a session's turn from the job list, not from the terminal stream.


# ADR-0053: One setup skill that follows the project's own instructions

- Date: 2026-10-29
- Status: Accepted (builds on ADR-0042)

## Context

After ADR-0042 the recipes for ComfyUI and Strata were two skills, each a hand-written list of download links, file
names, folders and the entry. Such a list is right on the day it is written and wrong at the next release; every new
engine would need another one. The projects themselves keep install instructions that are kept up by the people who
know. The user also plans to expose llocal's skills over MCP, so that any model, not only the assistant inside llocal,
can be asked to "add an MCP server to llocal" or "make this project run in llocal"; a skill has to stand on its own for
that, as a procedure rather than a snapshot.

Installing needs a shell and the web. The assistant of ADR-0043 has neither: it edits copies of the config files and
runs the checks, nothing else, which is what makes its proposals safe to apply.

## Decision

- One skill, `setup-environment`, replaces `setup-pictures` and `setup-strata`. It says how to fit a model server into
  llocal (where it goes, how to find the serve command, port and ready check, what the entry needs, the checks), and
  points to the project's own instructions for the install itself.
- The install is done by a coding harness session inside llocal, by the user, or by any agent with a shell that holds
  the skill. The assistant does the entry once the program is installed; asked earlier, it says what is still open.
- What llocal's code depends on stays in `ASSISTANT.md`: the ComfyUI entry and the weight files it is built for ("Pictures
  and video"), the port conventions, and the ready paths of the engines in use.

## Consequences

- Setting up a new engine starts with "start a session in the llocal folder" rather than with the assistant; the
  assistant can do both.
- A skill no longer carries download links or file names, except for ComfyUI, whose files the code fixes.
- The skills folder is what an MCP for llocal exposes: `app.assistant_work.list_skills()` reads the front matter, the
  body is the instruction.


# ADR-0054: A Windows notification when a job ends in the background

- Date: 2026-10-29
- Status: Accepted

## Context

Jobs take from seconds to minutes (a picture, a story, a download, an assistant run, a long answer), and the user
works in other windows meanwhile. The user already uses a Windows balloon tip from PowerShell to be told when a
Claude Code turn ends, and wanted the same from llocal.

## Decision

- When a job finishes (not when it is stopped), took more than a few seconds, and llocal's window is not the
  foreground window, llocal shows a Windows toast: the kind as the title ("Picture ready", "Answer ready", "Download
  finished", …) and the job's text, cut to one line.
- The toast is sent through the Windows toast API from a hidden PowerShell (`app/notify.ps1`) under llocal's own app
  id. Windows shows a toast as an app's — name, icon, its entry in the notification centre — only when a Start Menu
  shortcut carries that AppUserModelID, so the script creates `llocal.lnk` there on first use (a `NotifyIcon` balloon,
  the simpler way, is always attributed to PowerShell). No new Python dependency.
- No notification for jobs started from the phone (the phone shows the result), for model loads, or for the
  description of an uploaded picture.
- The hook is the one place every job passes: `run_job` in `app/queue.py`; the request marks phone jobs through
  `current.remote`.

## Consequences

- Each notification is a short-lived PowerShell process; the first one also compiles the shortcut helper and takes a few seconds.
- The Start Menu gains an "llocal" entry that starts the app with the Python it was last run with.
- Tests silence the notifier at the root (`tests/conftest.py`): a job in a test finishes like a real one.
- The foreground check compares the window title, so a renamed window would notify always.
- A setting to turn it off can come when it annoys; today it is always on in the background.


# ADR-0055: Unanswered prompts resume at start; a dropped connection means compact and retry; sessions are numbered

- Date: 2026-10-29
- Status: Accepted

## Context

Closing llocal (or the ⏻ button) ended every job; prompts still waiting in the queue were saved in their chats as
prompts without answers and stayed that way. Strata closes the connection without a word when a request no longer fits
its context, so the compaction of ADR-0047, which waits for llama-server's clean rejection, never fired and the user
saw "the remote host closed the connection". And sessions were hard to refer to in conversation.

## Decision

- **Resume at start.** A prompt is "unanswered" when no later message in its chat carries its job id (no answer, no
  picture, no error). At start llocal posts each one again, oldest first, through the page's own routes with
  `resume: true`, which skips writing the prompt a second time; the answers land under their prompts as usual. The
  chats are the record of the queue; no separate queue file.
- **A dropped connection is read as "too long".** When the model server closes the connection before any content
  arrived, llocal compacts the chat once and tries again, exactly like a context rejection; a drop in the middle of
  an answer is reported as an error.
- **Numbers.** Every chat and harness session gets the next number from one counter (`sessionCounter` in
  `settings.json`), shown as `#n` on its card and given to the assistant in its digest. Chats from before are
  numbered once at start, oldest first. A private session counts on in memory and writes nothing.

## Consequences

- A prompt whose job was stopped on purpose is removed from the chat by the stop, so it is not resumed.
- A resumed prompt uses the model it was written for; a prompt for a model that no longer exists fails under its
  prompt like any other.
- Numbers have gaps after private sessions and deleted chats; they are labels, not a count.


# ADR-0056: An idle harness session yields the graphics card after a minute

- Date: 2026-10-29
- Status: Accepted (refines ADR-0052)

## Context

With ADR-0052 a harness session holds the card until it ends, so that a chat for another model cannot swap the
session's model out mid-work. The first day showed the other side: a session opened and left alone blocked every other
prompt, and the user asked why the queue did not simply go on.

## Decision

A session keeps the card only while it uses it. llama-swap's upstream log shows every request; the queue notes the last
activity per model. When the holding session's model has seen no request for a minute (and nothing rides along), the
next waiting job runs. The session's next request then waits for llama-swap to finish that job and swap the model
back — a delay, not a failure. Waiting jobs re-check every five seconds, so the minute is not exact.

## Consequences

- An idle session no longer blocks the queue; a working one still does.
- The first request after a pause can take a model load longer; the session's terminal shows nothing about it (the
  request is OpenCode's or Claude Code's own).
- Only one other-model job runs during the pause at a time; the rest wait in order.


# ADR-0057: Updates are listed by llocal, applied by whoever may

- Date: 2026-10-29
- Status: Accepted

## Context

llocal depends on programs it fetched itself (llama.cpp, llama-swap), on tool servers pinned by exact version in
`mcp.yaml` (ADR-0034), on npm- and pip-installed packages and on a Docker image. The user wanted the assistant to
update them; the assistant may only edit config files and run a few checks (ADR-0043), and installs belong to a shell
(ADR-0053).

## Decision

- `llocal.py updates` (one module, `app/updates.py`) compares what is here with what is newest and says per row who
  may act: `assistant` for the pins in `mcp.yaml`, `llocal` for llama.cpp and llama-swap, `shell` (with the exact
  command) for Kinetograph and the Python packages.
- The assistant's skill `look-for-updates` runs that command, raises the pins, and reports the rest.
- llocal replaces llama.cpp and llama-swap itself, as a queue job on request (the assistant's `update_programs`):
  llama-swap and every model stop, the newest releases are unpacked over the old files, llama-swap starts again.
- The SearXNG image is not part of the list; its tag lives in the README's Docker command.

## Consequences

- Updating the programs interrupts every model for about a minute and needs the network.
- Python packages are pinned in the repo (`requirements.txt`), so their update is a code change, not a config one.


# ADR-0058: Long documents are read in parts, indexed by their summaries, and dived into through a tool

- Date: 2026-10-29
- Status: Accepted

## Context

A document longer than the model's context cannot be read in one go, and compaction cannot help one oversized message
(ADR-0047). The user wanted long documents, with an index of the findings to dive into. Two ways were open: chunked
reading (summaries per part, the model works from them) and retrieval with embeddings (an index of vectors, matching
parts go into the prompt). The models here have 32k–64k contexts and no embedding model is set up.

## Decision

- The file's text is cut into parts of about 6,000 characters between paragraphs. The picked text model writes a
  summary with keywords for every part and an overview of the summaries; that is the document's index, saved beside
  the chats (in memory during a private session, deleted with the chat).
- The model sees the index as the user's turn whenever the chat holds the document, and gets `read_document_part`
  as a tool in every answer of that chat, Tools switch or not, so it reads the parts whose summaries match the
  question. PDF text comes through `pypdf` (the one new dependency, pinned); Word through its XML, the rest as text.
- Embeddings from the first version on (the user's decision): an entry of kind `embedding` (BGE-M3, multilingual)
  runs llama-server in embedding mode on its own port, in a llama-swap group that stays loaded next to the text
  model; every part gets a vector when the document is indexed, every question is embedded, and the best-matching
  parts go into the prompt in full before the model answers. The assistant adds the entry on request (the
  `models` skill holds it); without it, the summaries alone carry the document.

## Consequences

- The embedding model takes about a gigabyte of the card and stays loaded; it is the one model that does not swap.
- Indexing costs one model answer per part; a hundred-page book is a few minutes on a fast model, long on Swift.
- The index itself takes context: the first 80 part summaries are shown, the rest counted.
- A scanned PDF without a text layer yields no text; that is reported, not OCR'd.


# ADR-0059: A private session belongs to one window

- Date: 2026-10-29
- Status: Accepted (supersedes ADR-0041)

## Context

ADR-0041 made the private session per device: a device id in the browser's storage, sent as a cookie, so two windows
of one browser shared one private session. The user wants windows to share the public sessions until one goes private,
and a private session to belong to that window alone; other windows must still see that the queue is busy and be able
to stop or reorder those jobs, without reading them.

## Decision

- The page keeps a window id in its session storage (one per tab or window) and sends it as the header
  `X-Llocal-Window` on every request; picture links carry it as `?w=`. The server resolves the session owner from the
  header, the query or, for clients without either, the old device cookie.
- Every job records the private owner it was started under. Other windows get such a job as a "private" block:
  text, session and stage hidden, stop and move allowed. Private jobs never notify.
- Nothing else of ADR-0009 and ADR-0041 changes: the private stores are in memory, wiped at the end, the models
  restart when the last private session ends.

## Consequences

- A reload keeps the window's private session (session storage survives F5); a new window starts public.
- The phone keeps working through the cookie fallback until its page is reloaded, then through the header.


# ADR-0060: The assistant works until done or stopped, and the user calls it the assistant

- Date: 2026-10-29
- Status: Superseded by ADR-0061 (the terminal session keeps both: no time limit, "the assistant" in the user's words)

## Context

An assistant run (OpenCode in `run` mode on the assistant's model) was killed after 15 minutes, with what it had changed
until then kept as the proposal. The limit came from the time a run could not be stopped and the chat waited blind. Since
Stop reaches the assistant (`stop_assistant_one_shot`) and the run shows as a queue row, the limit only ended long runs that may
have been about to finish — a slow model, a large download search, a chain of validations. The user asked why an agent
that is solving a problem is forcibly stopped, and why it has a name of its own: to them it is the one assistant.

## Decision

No time limit. `assistant_one_shot` waits for the process; Stop on the queue row kills it, and the proposal then shows
what it changed until then ("The assistant was stopped …"). The page says the assistant is working and that Stop ends it.

Everything the user reads says **the assistant**: the Setup panel, the working line in the chat, the proposal header
("Proposal after 3 min:"), the WIKI. The code, routes, `ASSISTANT.md` and the skills say `assistant` too
name of the config-editing role, as the code keeps `chat` where the user reads "session".

## Consequences

- A run that goes in circles holds the graphics card until the user presses Stop — like a harness session, and their call.
- The assistant's instructions no longer mention an assistant, so the model does not introduce a second helper in its answers.


# ADR-0061: The assistant is a harness session in the terminal

- Date: 2026-10-29
- Status: Accepted (supersedes ADR-0043 and ADR-0060)

## Context

The assistant ran OpenCode in `run` mode: one shot, no questions back, its result shown in the assistant chat as a
proposal with Apply and Discard (ADR-0043). Meanwhile llocal grew harness sessions in its terminal (ADR-0050–0052,
0056): OpenCode or Claude Code as a queue job holding the graphics card, saved and resumable, yielding when idle. The
user asked why the assistant is not simply such a session — it is an agent, and the terminal already exists. A one-shot
run also forced a time limit and a proposal card to stand in for the conversation the agent could have had.

## Decision

"Ask the assistant" in the Setup panel and the assistant's `start_assistant_session` action open a harness session
(`open_terminal` with `assistant`): OpenCode on the assistant's model in `%LOCALAPPDATA%\llocal\assistant-work`, a fresh copy
of `models.yaml`, `harnesses.yaml`, `mcp.yaml`, `ASSISTANT.md` and the skills. The task goes into `REQUEST.md` and the
first prompt is a fixed sentence pointing at it, so a request with `< > &` cannot break the command line. OpenCode's
config allows edits (they hit copies) and only llocal's own commands. The agent talks with the user in the terminal and,
when they agree, runs `llocal.py assistant-apply`, which posts to the running llocal (`/api/assistant/agent/apply`):
validate, write the files, restart the tool servers, start the downloads. The session is saved with `assistant: true`
and resumes on the same work copy without recopying.

The assistant chat no longer runs the assistant or shows proposals; `start_assistant_session` is an action the page runs like
`start_session`. The one-shot `assistant_one_shot` stays for `llocal.py mcp-assistant`, the MCP server through which
other agents ask for changes and apply or discard them.

## Consequences

- The assistant gains everything a harness session has: questions back, a visible diff, Stop, idle yielding, resume
  from the session list, no time limit.
- Apply is a word in the terminal instead of a button; on the phone the terminal is usable but less comfortable than
  the chat card was.
- Two assistant paths exist (session for people, one-shot for the MCP); they share the work copy, the config and
  `apply_assistant_work`.


# ADR-0062: Agents, not coding harnesses

- Date: 2026-10-29
- Status: Accepted (supersedes ADR-0040)

## Context

ADR-0040 named OpenCode and Claude Code "coding harnesses", llocal being the harness. Since then they run inside llocal's
terminal as sessions (ADR-0044, 0050–0052), the assistant became such a session too (ADR-0061), and a video agent is on
the horizon. The user looks at all of them as one thing: an agent — a model working on its own with tools — and asked
that renames go all the way through instead of leaving the old name in the code.

## Decision

The word is **agent**, in the interface, the docs and the code: `agents.yaml` with the key `agents`, `/api/agents`,
`/api/agent-sessions`, `agent-sessions.json` with `agent` and `agentSession`, the `agents` scope of a tool server in
`mcp.yaml`, the job kind `agent`, `skills/agents`, `AGENTS`, `load_agents`, `agent_command`. An **agent
session** is an agent running in the terminal. The program's own name (OpenCode, Claude Code) stays what the user sees
on the "+ …" entries. The assistant's one-shot run, which used "agent" in its names, is called the one-shot run
(`assistant_one_shot`, `ASSISTANT_TASK`, `assistant-opencode.json`, `/api/assistant/session` for the terminal session).

Files on disk from before are renamed once at start (`rename_harnesses_to_agents` in `app/setup.py`): `harnesses.yaml`,
`harness-sessions.json`, the `harnesses` folder, and the `harnesses` key of every tool server in `mcp.yaml`. The ADRs
before this one keep the old word; they are history.

## Consequences

- One word for the assistant, the coding agents and the special agents to come; "harness" is gone from the current
  texts and code.
- Anyone with an old data folder gets it migrated silently; a saved session keeps working.


# ADR-0063: A default model per role

- Date: 2026-10-29
- Status: Accepted

## Context

The assistant chat answered with whatever model was picked on the left, falling back to the last one it used
(`assistantModel`, ADR-0043); a new agent session asked for a model unless a coding model was picked; the picture and
embedding models were simply the one entry of their kind. The user wants to say once which model does which job —
the assistant on the fast Qwen 3.6, sessions on another, each agent on a coding model — with a sensible default in a
fresh install and no surprise switches.

## Decision

`settings.json` holds `defaults`: `assistant`, `chat`, `picture`, `embedding`, and `agents` keyed by agent id.
`default_models()` fills what is not picked, or picked with a model that is gone, with the first model of the fitting
kind (text before coding for the assistant and sessions; coding only for an agent, so without a coding model the agent
asks), so a fresh install needs no setting. The Setup panel opens with a "Default models" section of dropdowns.

Behaviour: the assistant always answers with its default (its pill shows it; tapping a model card while the assistant
chat is open changes the default). The sessions default is picked at start and after `/clear`; a new session keeps the
model in use, so a deliberate pick is never undone. "+ OpenCode" starts with the agent's default unless a coding model
is picked on the left; only without either does it ask. Pictures and documents use the defaults of their kinds. No
notification on a switch: the model pill is the one truth.

## Consequences

- `assistantModel` is gone; the settings key is `defaults`.
- The defaults are per machine (settings.json), not in `models.yaml`: changing one must not make llama-swap reload its
  config, which would stop the running model.
- With one model of a kind the dropdown has one entry; it still shows which job the model has.


# ADR-0064: Child processes end with llocal

- Date: 2026-10-29
- Status: Accepted

## Context

llocal starts many programs: llama-swap and through it the model servers, ComfyUI and Strata, the tool servers, the
assistant, the agent sessions' consoles, and the window's WebView2 processes. A normal close stops them
(`stop_everything`), but a crash, a killed process or a failed shutdown step left them running: about 25 WebView2
processes were found at one point, and a leftover model server holds graphics card memory. The user asked for leftovers
to be cleaned up automatically, however they come about.

## Decision

At start llocal puts its own process into a Windows job object with "kill on close" (`tie_children_to_this_process`
in `app/config.py`, ctypes, no dependency). Every process it starts afterwards, and theirs, joins the job; when
llocal's process ends for any reason, Windows closes the job and ends them all. The job allows breakaway, and what
llocal opens for the user to keep — a link in the default browser, the llama-swap page, the pictures folder — starts
outside it (`open_for_user`), so closing llocal never closes the user's browser or Explorer window.

## Consequences

- No orphan clean-up code and no process hunting by name: the operating system does it.
- `webbrowser.open` is no longer used: a browser it started for llocal would belong to the job.
- The command-line helpers (`llocal.py inspect`, `updates`, …) do not tie anything; only the app does.


