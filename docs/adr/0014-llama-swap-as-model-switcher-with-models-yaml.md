# ADR-0014: llama-swap as the model switcher, models.yaml as its config

- Date: 2026-10-27
- Status: Accepted

## Context

llocal's own process code (its own model list, start and stop) duplicated what existing tools do. The user asked to reuse existing solutions where possible and to make the model list easy to extend without an agent. Open WebUI was considered and rejected: it is a chat app with one ComfyUI workflow, while llocal is a picture workshop plus a model switcher. llama-swap (Go, MIT, one Windows binary) starts the server named by a request, runs one model at a time, works with any runtime that is a start command (including ComfyUI), applies config changes live, and has its own page with logs and a playground.

## Decision

llocal starts llama-swap (`%LOCALAPPDATA%\llama-swap\llama-swap.exe`, v267 at the time) in the background on `127.0.0.1:8100` and closes it on exit. `models.yaml` in the llocal folder is llama-swap's config; it is written as JSON (valid YAML), so no YAML library is needed. llocal's own fields go under each entry's `metadata` (`kind`: text, coding or image; `note`; `badges`). Chat and status go through llama-swap.

- `ttl` is always 0: llocal decides when models stop. A timeout would unload ComfyUI in the middle of a long video, because llocal talks to ComfyUI directly and llama-swap sees no traffic.
- `captureBuffer` is 0, so llama-swap keeps no request bodies.
- All llama.cpp models listen on the fixed port 8090 (`proxy: http://127.0.0.1:8090`), because the user's existing OpenCode config points there; only one runs at a time, so they never collide. A `${llama-server}` macro holds the options every llama.cpp model gets. Strata uses 8095 and ComfyUI 8188.
- Paths use `${env.LOCALAPPDATA}` / `${env.USERPROFILE}`, not a user name.

## Consequences

- About 150 lines of process code went away.
- Saving `models.yaml` makes llama-swap reload its config, which stops the running model. Tests must use a separate llama-swap port, never the user's running one.
- Ending a private session restarts llama-swap, which also drops its in-memory logs and metrics.
- llama-swap's page (live logs, playground, a Help agent) is linked from llocal's menu.
