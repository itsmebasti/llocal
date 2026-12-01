# CLAUDE.md

How to work on llocal's code — for Claude Code, OpenCode or a person. (The assistant inside llocal reads `ASSISTANT.md` and `skills/`, not this file.) llocal is one person's app on one laptop, usually running while you work on it.

## Where things are written down

Every fact has one home. Don't add a second place.

| Home | Holds | Update it when |
|---|---|---|
| `README.md` | What llocal is and what is new about it, in a few plain words for people who do not know it | Its purpose or a distinctive feature changes |
| `ARCHITECTURE.md` | How it is built and run: structure, files, ports, the mechanics of each feature | The code changes how something works |
| `WIKI.md` | How to use it, in the user's words. Also what the llocal assistant knows | Anything the user sees or does changes |
| `ASSISTANT.md`, `skills/` | What the assistant and people editing the config files need: entry formats, recipes | The config files or the assistant's jobs change |
| `docs/adr/` | The decisions in force and why, one per record; how to write and replace one: `docs/adr/README.md` | A direction is chosen, changed or reversed: follow `docs/adr/README.md` |
| `docs/testing-guide.md` | What makes a test worth having | A new lesson about tests |
| `CLAUDE.md` | How to work here | A working rule is given or changes |
| Code comments | One-line `# Note:` / `// Note:` guards only (see Style) | — |

Not in the repo: anything about this one machine or its owner (addresses, where the access code is, hardware quirks, preferences) — that lives in Claude's memory. Never write a number that changes (counts, scores, timings) into a doc; name where to read it live.

## The live app belongs to the user

- **Never send requests to the user's llocal (7878, 7880) or llama-swap (8100) while it is in use.** One request swaps the model out and has wiped an open chat. Tests run in-process against a temp data folder and a dead swap port (`tests/conftest.py`); a second llocal (7879, `LLOCAL_SWAP_PORT=8101`) spares only those two ports: its models use the same fixed ports as the user's (8090, 8091, 8095, 8188), so it may load a model only while `8100/running` is empty, and its ⏻ also ends the user's model servers — for a check with a real model, use the user's llocal while `GET /api/status` is idle. Prompt evals (`pytest -m eval`) use the real llama-swap, so run them only when llocal is idle and the user agrees.
- **Restart llocal whenever a change needs it, without asking**, and say so afterwards: a restart ends every private session and agent session and unloads the model. Look at `GET /api/status` first (it counts every window) and do not restart while it shows a private session. Start it with `pyw -3.12 start.py` from the project folder (the Python with pywebview; `start.py` changes only when the user asks); close it through its window, never by killing processes by command line. One instance per PC. A change under `web/` needs only F5 on the page, so page changes stay compatible with the running server; a change under `app/` needs the restart.
- **Every process you start for a check ends with your command.** Run it in the foreground, or inside a Python that calls `tie_children_to_this_process()` first, so its children die with it; never leave a server in the background that only a process kill could end (the kill is refused, and rightly).
- **Nothing heavy while a picture or video renders** (ComfyUI needs the RAM and the GPU; Strata's prepare step once starved it).
- **Privacy:** never open the user's chats or pictures in `%LOCALAPPDATA%\llocal`, nor `settings.json` (access code, keys). Reading `models.yaml`, `agents.yaml` and `mcp.yaml` there is fine. Test with made-up content and delete the test chats and pictures afterwards.
- **Downloads and installs only with the user's OK**, naming size and source first. A new dependency is a decision: ask, then pin the exact version (ADR-0034).
- **Commit when a piece of work is done**, with a message that says what changed and why; `py -3.12 llocal.py check-committed` names anything left out. One request is one commit. **Never push:** that is the user's Back up button.
- **Another agent may be editing this folder** (an agent session started from llocal works here). Before `git checkout`, `git stash`, overwriting a whole file or reverting anything, look at `git status`/`git diff` for changes that are not yours and leave them; patch by exact text instead of restoring files.

## Code

- **Fail fast.** No defensive try/except or null checks for things that can't happen; a broken assumption should surface where it breaks. The one deliberate catch is the chat route turning llama-server's context rejection into compaction (ADR-0047).
- **Keep it simple, standard library first.** The app is one Python package and one page with no build step; three similar lines beat an early abstraction; no helpers for one-off work; no compatibility shims — change the code. The 45-line MCP client instead of the SDK and JSON instead of a YAML library are the pattern.
- **Find the root cause.** When a fix fights a constraint or a second patch lands on a first, stop, check the assumption in the real thing (llama-swap, ComfyUI, the phone), and change the approach if the architecture forces ugliness.
- **Verify empirically, proportionally.** Run it before claiming it works, and say whether a claim is verified or reasoned. A CSS tweak needs reasoning; a flow (streaming, queue, phone, private session) needs the test suite or a stand-in server, never the user's running app.
- **Tests are part of the change** (`py -3.12 -m pytest`; `-m e2e`, `-m eval` for the slow layers; what a good test is: `docs/testing-guide.md`). A bug fix is red first: the test fails against the bug, then goes green. A value you only got by running the code makes the test `test_ai_…`; a bug you leave is a strict `xfail`, never a skip. Never run the suite while an eval holds the GPU.
- **Removal is part of the change.** Replacing or moving a function, file, route or option sweeps what it leaves behind: callers, page code, ARCHITECTURE, WIKI, ASSISTANT, skills, ADR status.
- **Document the current state, not the change.** No "this used to…", no "don't revert" notes — git and the ADRs hold the history. Test titles and docs say what *is*.
- **Renames go all the way**: code, files, routes, data on disk (renamed once at start), old ADRs and test documents. llocal is private; no name is kept for compatibility.
- Read the code before changing it. Don't add features or refactor beyond what was asked.

## Style

- **Comments: none by default.** The only comment is a one-line guard the code cannot carry (a library quirk, an ordering hazard, a looks-removable-but-isn't), written as `# Note: …` in Python and `// Note: …` in JavaScript. Anything longer, any *why*, goes into an ADR or `ARCHITECTURE.md`; anything that explains *what* becomes a better name. Before finishing, grep your diff for comments and delete the ones that don't clear this bar.
- Full words for names, no abbreviations; helpers below the function that uses them; one return per function (guard clauses at the top are fine).
- JavaScript: `if(`, `for(`, `while(` without a space; `const` by default; no framework, no build step; the page calls the server through `getJson`/`postJson` in `app.js`.
- **Plain words everywhere the user reads** — the page, the WIKI, error messages, answers in chat. Say "the model's memory" before "context", "tool servers" for MCP, and explain a term the first time it appears.
- llocal is said like "local": write **a llocal**, never "an llocal".
- Fixed terms: the user's word for a conversation is **session** (list title "Sessions", "+ Session", the WIKI); the code, routes and files keep **chat** (`/api/chats`, `chats/`); the **private session** keeps its name; **compact** (notes on a long chat, `/compact`), **condense** (merging a picture's change chain into one prompt), **focus** and **ref** (the shown picture and the picked references), **agent** (OpenCode, Claude Code: a model working on its own with tools in llocal's terminal; the code keeps `agent` too, `agents.yaml`, `/api/agents`; an **agent session** is one in the terminal), **assistant** (the agent that edits the config, in the code too: `app/assistant_work.py`, `ASSISTANT.md`, `/api/assistant/…`; one helper with the pinned chat), **Settings** (the ⚙ panel next to ⏻ listing models, agents, tool servers, skills, the config history and Back up), **llocal assistant** (the pinned chat), **job** and **queue** (one GPU turn at a time), **status bar** (the row of power, temperatures and fans with ⏻; its readings come from `app/sensors.py`).

## Working with the user

- Short, plain answers; gloss jargon on first use; plain "1." numbers. When a judgment call comes up, recommend and go — no option menus. When the user proposes a design, build on its core and name the one real caveat instead of re-litigating.
- No to-do file: open topics are discussed and built, not parked in the repo. What is not built yet lives in the conversation.
- Keep going while topics are open; report in short lines; stop only for a decision that is the user's (downloads, restarts during use, commits, anything that leaves the machine).
- Subagents only when asked for.
- After a page change say "reload the page (F5)"; after a server change, restart when idle and say that the model is unloaded.
- When feedback has piled up, summarize what the code does now before changing more, then decide the model once and keep it.
