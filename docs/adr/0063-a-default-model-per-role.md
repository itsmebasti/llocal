# ADR-0063: A default model per role

- Date: 2026-10-29
- Status: Accepted

## Context

The assistant chat answered with whatever model was picked on the left, falling back to the last one it used
(`assistantModel`); a new agent session asked for a model unless a coding model was picked; the picture and
embedding models were simply the one entry of their kind. The user wants to say once which model does which job —
the assistant on the fast Qwen 3.6, sessions on another, each agent on a coding model — with a sensible default in a
fresh install and no surprise switches.

## Decision

`settings.json` holds `defaults`: `assistant`, `chat`, `picture`, `embedding`, and `agents` keyed by agent id.
`default_models()` fills what is not picked, or picked with a model that is gone, with the first model of the fitting
kind (text before coding for the assistant and sessions; coding only for an agent, so without a coding model the agent
asks), so a fresh install needs no setting. The Settings panel opens with a "Default models" section of dropdowns.

Behaviour: the assistant always answers with its default (its pill shows it; tapping a model card while the assistant
chat is open changes the default). The sessions default is picked at start and after `/clear`; a new session keeps the
model in use, so a deliberate pick is never undone. "+ OpenCode" starts with the agent's default unless a coding model
is picked on the left; only without either does it ask. Pictures and documents use the defaults of their kinds. No
notification on a switch: the model pill is the one truth.

## Consequences

- `assistantModel` is gone; the settings key is `defaults`.
- The defaults are per machine (settings.json), not in `models.yaml`: changing one must not make llama-swap reload its
  config, which would stop the running model.
- With one model of a kind the dropdown has one entry; it still shows which job the model has.
