# ADR-0023: Phone access on a second port with an access code

- Date: 2026-10-27
- Status: Accepted

## Context

The user wanted to use llocal from the phone while the PC runs the models, ideally as an app. A web page in the home network was chosen as the start, since the same page could later become a home-screen icon or an APK. Without protection, anyone in the Wi-Fi could use the models and read chats and pictures.

## Decision

Phone access is off by default and switched on in llocal (kept in `%LOCALAPPDATA%\llocal\settings.json`). When on, llocal runs a second server on `0.0.0.0:7880` (`PhoneHandler`) next to the PC's `127.0.0.1:7878`. The phone opens a link with an access code once; the server then sets it as an `HttpOnly` cookie (`SameSite=Lax`, since Chrome does not send `Strict` cookies when the link comes from another app). "New code" invalidates old links. Some endpoints answer 403 to the phone, and the page hides `.pc-only` elements. The same page gets a phone layout (drawers for models and chats, upload and camera buttons instead of Ctrl+V). `crypto.randomUUID` was replaced because browsers only offer it on secure origins.

## Consequences

- The connection inside the Wi-Fi is plain HTTP; the access code is a weak barrier on untrusted networks, so the setting should be off outside home.
- Windows must allow `pythonw.exe` through the firewall on the network profile in use.
- Which functions are PC-only was later narrowed (ADR-0035). An APK was later dropped.
