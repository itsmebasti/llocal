# ADR-0044: Coding harnesses run in a terminal inside llocal, also on the phone

- Date: 2026-10-28
- Status: Accepted

## Context

"Open in OpenCode / Claude Code" started the harness in a separate Windows Terminal window, which only works on the PC. A project chat that drives the harnesses headless through their APIs was considered and rejected by the user: a second interface to keep up that nobody needs. The question became whether the real command-line programs can simply run inside llocal.

## Decision

llocal hosts a real terminal: a Windows pseudo console (ConPTY) through `pywinpty`, shown with xterm.js and its fit addon, both vendored into `vendor/` so the app stays offline. `/api/terminals` opens one (a harness in a project folder, or a plain PowerShell from ☰ → Terminal), lists them, streams output as an event stream with a sequence number (a reconnecting page replays what it missed), takes keystrokes and resizes, and closes one by killing its whole process tree. Terminals outlive the page, show as tabs, and end with llocal. The harness command and environment are built as before; only the Windows Terminal launch is gone. On the phone the folder is typed (remembered on the device) and a key row supplies Esc, Tab, Ctrl+C, arrows and Enter.

## Consequences

- The harnesses work from the phone, in a 40-to-80-column terminal, with the full program rather than a reimplementation.
- `pywinpty` is a new Python dependency; xterm.js is vendored (about 300 KB).
- Anyone with the phone link gets a shell on the PC; the link must stay private.
- Windows Terminal's tabs and font settings are no longer available for these sessions.
