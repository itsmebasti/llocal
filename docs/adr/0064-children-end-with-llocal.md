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
