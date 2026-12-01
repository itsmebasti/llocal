# ADR-0035: The phone gets Settings and the whole menu

- Date: 2026-10-28
- Status: Accepted

## Context

Phone access (ADR-0023) kept Settings, Phone access and Shut down off the phone, because anyone with the phone link could otherwise change models and tool servers or shut down the PC side. The user missed the menu on the phone and wanted to manage llocal from there too, accepting that trade-off.

## Decision

Then Settings was allowed on the phone (☰ next to the logo in the models panel; the server accepts assistant requests from the phone), with Phone access and Shut down still PC-only. Later the whole ☰ menu followed: Settings, Phone access and Shut down everything work from the phone, and "New code" on the phone opens the new link itself, so the phone keeps its access. What stays PC-only is a short list: opening llama-swap's page, opening the pictures folder, the window fullscreen switch and "Save as default" for settings. The Settings panel was made to fit the phone screen.

## Consequences

- Anyone holding a valid phone link can change llocal's configuration and shut it down; the access code is the only barrier.
- The coding-harness launchers stay on the PC, since they open a terminal there.
