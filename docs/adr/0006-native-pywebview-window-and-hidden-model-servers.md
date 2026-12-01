# ADR-0006: Native pywebview window, hidden model servers, in-app console

- Date: 2026-10-27
- Status: Accepted

## Context

With an Edge app window started by a batch file, llocal was two parts, and closing the window left the model running. The model servers also opened visible console windows, which cluttered the desktop.

## Decision

llocal opens its page in a native window through `pywebview`, which uses the WebView2 engine built into Windows 11. llocal is one process: the desktop shortcut runs `pythonw.exe llocal.py`, and closing the window stops every model. Model servers run without windows (`CREATE_NO_WINDOW`); their output is piped into llocal and shown in a "Console" panel in the app. The prompt history for the ↑/↓ keys is kept in `%LOCALAPPDATA%\llocal\history.json`. Panel sizes are kept in the window's own storage (`%LOCALAPPDATA%\llocal\webview`, `private_mode=False`).

## Consequences

- No Edge dependency and no batch file.
- pywebview does not pass the browser's fullscreen request to the window, so llocal switches the window to fullscreen itself for the full picture view.
- Browser shortcuts are off in the window; F5 and Ctrl+R reach the page and reload it without restarting llocal.
