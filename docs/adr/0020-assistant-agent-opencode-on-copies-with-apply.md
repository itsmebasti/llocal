# ADR-0020: Assistant agent: OpenCode run headless on copies, with Apply

- Date: 2026-10-27
- Status: Accepted

## Context

The user wanted to integrate new things by asking in plain words ("integrate X") instead of filling forms. A coding test with OpenCode showed that local models handle file edits and command calls cleanly inside OpenCode. The job needs an agent that edits files, runs a few commands and loops until a check passes, inside a fence.

## Decision

llocal does not build its own agent for this. "Ask an agent" in Settings runs OpenCode headless (`opencode run`, started as its executable directly, because `cmd` misreads `<`, `>` and `&` in the request) with a local model, on copies of the config files in `%LOCALAPPDATA%\llocal\assistant-work`, with `ASSISTANT.md` as its instructions. Its permissions allow edits only in the work folder and deny every command except a short list (GGUF inspection, llama-swap's validation, later the Hugging Face and Ollama lookups). llocal then lists what would change, and only "Apply" writes the copies into the real files; "Discard" drops them. The assistant cannot download or install anything itself.

## Consequences

- A request in plain words cannot install software or touch files outside the copies.
- OpenCode is a dependency; a run takes about a minute to start, and its steps are visible only in the Console.
- At first it covered `models.yaml` and the harness list; `mcp.yaml` was added on 2026-10-28, and the instructions later moved into skills (ADR-0042).
- Replacing OpenCode with llocal's own tool loop was proposed on 2026-10-28 but not decided.
