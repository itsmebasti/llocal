# ADR-0053: One setup skill that follows the project's own instructions

- Date: 2026-10-29
- Status: Accepted (builds on ADR-0042)

## Context

After ADR-0042 the recipes for ComfyUI and Strata were two skills, each a hand-written list of download links, file
names, folders and the entry. Such a list is right on the day it is written and wrong at the next release; every new
engine would need another one. The projects themselves keep install instructions that are kept up by the people who
know. The user also plans to expose llocal's skills over MCP, so that any model, not only the assistant inside llocal,
can be asked to "add an MCP server to llocal" or "make this project run in llocal"; a skill has to stand on its own for
that, as a procedure rather than a snapshot.

Installing needs a shell and the web. The assistant has neither: it edits copies of the config files and
runs the checks, nothing else, which is what makes its proposals safe to apply.

## Decision

- One skill, `setup-environment`, replaces `setup-pictures` and `setup-strata`. It says how to fit a model server into
  llocal (where it goes, how to find the serve command, port and ready check, what the entry needs, the checks), and
  points to the project's own instructions for the install itself.
- The install is done by a coding harness session inside llocal, by the user, or by any agent with a shell that holds
  the skill. The assistant does the entry once the program is installed; asked earlier, it says what is still open.
- What llocal's code depends on stays in `ASSISTANT.md`: the ComfyUI entry and the weight files it is built for ("Pictures
  and video"), the port conventions, and the ready paths of the engines in use.

## Consequences

- Setting up a new engine starts with "start a session in the llocal folder" rather than with the assistant; the
  assistant can do both.
- A skill no longer carries download links or file names, except for ComfyUI, whose files the code fixes.
- The skills folder is what an MCP for llocal exposes: `app.assistant_work.list_skills()` reads the front matter, the
  body is the instruction.
