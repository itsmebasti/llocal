# ADR-0046: A package `app/`, a `web/` folder and `tests/`

- Date: 2026-10-28
- Status: Accepted

## Context

`llocal.py` had grown to about 2300 lines and `index.html` to 2100 (styles and script inline). Finding a function meant searching one file, and a test had to import the whole program and overwrite its paths afterwards.

## Decision

llocal is one Python process and one page: a standard-library `ThreadingHTTPServer` on `127.0.0.1:7878` serves the page and a small JSON API (`/api/...`) and talks to the model servers, with no web framework and no build step. The server is a package `app/`, cut by concern in dependency order: `config`, `state`, `console`, `pictures`, `chats`, `queue`, `models`, `comfy`, `assistant`, `mcp`, `assistant_work`, `terminal`, `sensors`, `phone`, `sessions`, `server`. A module imports only modules above it; the two places that would have pointed downwards are turned around: the queue asks ComfyUI to interrupt through a hook list (`state.interrupters`, filled by `comfy`), and the shared stores are created on first use inside `Session`. `llocal.py` keeps the start-up and the command-line helpers. The page is `web/index.html` with `web/app.css` and `web/app.js`, served next to `vendor/`. Tests live in `tests/`, each a plain script; `tests/conftest.py` sets `LOCALAPPDATA` and `LLOCAL_SWAP_PORT` before the app is imported, which is how the data folder and the llama-swap port are chosen.

## Consequences

- One place per concern; a change to pictures does not touch the chat code.
- The import order is the architecture: a new module goes where its imports allow, and a cycle is a design error, not something to patch with a late import.
- The data folder and swap port come from the environment, so a test needs no monkey-patching.
- Still one process, one page, no build step; the page is reloaded with F5 as before.
