---
name: Set up a new environment
description: Make a model from a GitHub project or a similar source run inside llocal; install the program by its own instructions under %LOCALAPPDATA%, find its serve command, and add the entry.
---

# Set up a new environment

Read ASSISTANT.md in the llocal folder first: it explains the files and the entry format.

The user names a project (a GitHub repository, a release page, a model card) that runs a model llocal does not run yet.
The project's own instructions are the recipe; this skill says how to fit the result into llocal. Any model server
that speaks the OpenAI chat API (`/v1/chat/completions`) can be a text or coding entry; pictures and video are the one
exception (step 2).

**Who does what.** Installing needs a shell and the web, which the llocal assistant does not have: it may only edit the
config files and run the checks. So the install (steps 1 to 3) is done by a coding agent session inside llocal
(OpenCode or Claude Code; the assistant starts one with `start_session`), by the user, or by any agent with a shell that
holds this skill. The assistant does step 4 once the program is installed; if it is asked earlier, it answers which
steps are still open and does not guess at paths.

1. **Install by the project's own instructions.** Read the project's README, its install or quick-start document and
   its release page; follow them, not memory. Everything goes under `%LOCALAPPDATA%\<project>` (an installer's own
   layout is fine when it stays in the user's profile); nothing in llocal's folder, nothing in git. Before downloading,
   say what comes from where and how big it is (an engine is a few hundred MB, a model pack tens of GB), and wait for the
   user's OK. Use the model makers the project recommends; let the project's own tool fetch its models when it has one.
2. **Pictures and video** are not this skill's job beyond the download: llocal builds its workflows for ComfyUI with
   fixed file names, listed in ASSISTANT.md under "Pictures and video". Install exactly that and use the entry given there.
3. **Find the serve command.** What starts the server from a shell with the model loaded, and:
   - the **port** it listens on; if it is fixed, pick one no other entry uses (llama.cpp has 8090, ComfyUI 8188, Strata
     8095; take the next free one) and set `proxy` to it. If the command can take a port, write `${PORT}` and leave
     `proxy` out: llama-swap fills it.
   - the **ready check**: a path that answers 200 once the model is loaded (`/health`, `/v1/models`, …); set it as
     `checkEndpoint` unless it is `/health`.
   - whether the project writes a **start script** per model (Strata writes one `.bat` per installed model); then `cmd`
     is that script. Otherwise `cmd` is the full command line, with paths written as `${env.LOCALAPPDATA}\...`.
   Run the command once from the shell and open the ready check in a browser before writing the entry.
4. **The entry** in `models.yaml`: id, `name`, `cmd`, `proxy` or `${PORT}`, `checkEndpoint`, `"ttl": 0`, and
   `metadata` with `kind` (`text` or `coding`), one `note` sentence and the `badges` ASSISTANT.md lists. Do not carry
   llama.cpp options over: another engine takes its settings from its own config, and llocal's Settings panel applies to
   llama.cpp entries only.

Then the checks in ASSISTANT.md under "Check before you finish": `-validate`, the card reaches "ready", a short chat
answers. If the server never reaches ready, the Console in llocal shows its own output; the usual causes are a wrong
port, a ready path that answers before the model is loaded, or a start script that opens its own window.
