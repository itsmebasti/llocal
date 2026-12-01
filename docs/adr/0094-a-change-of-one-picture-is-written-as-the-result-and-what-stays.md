# ADR-0094: A change of one picture is written as the result and what stays

- Date: 2026-11-23
- Status: Accepted

## Context

Qwen-Image changes a picture by editing it (ADR-0091, ADR-0093). Its prompt writer used the combining instruction for
one picture too (`COMBINE_INSTRUCTIONS`: who comes from which picture, at most 60 words), so "lass es regnen" became
"Add rain to the scene from picture 1." On this machine Qwen followed a bare "make it rain" on only one of two seeds,
and a description of the finished picture that named what stays on both, as third-party Qwen editing guides advise.

## Decision

`combine_workflow` gives the prompt writer `EDIT_INSTRUCTIONS` when there is one reference and
`COMBINE_INSTRUCTIONS` when there are several. The edit instruction asks for 30 to 100 words: first the change as the
finished picture shows it, concretely, then what stays ("Keep the composition, the camera framing and everything else
exactly as it is"), changing only what was asked and keeping asked-for words verbatim. The eval family `edit`
(`EDIT_CASES`) checks the length, the change, that what stays is named and that German words are translated.

## Rejected

- Raising the combining instruction's word limit alone: its answers for a change were 8 to 13 words, far below the
  limit; what was missing was the ask for the result and what stays, not room.
- Telling the writer the number of pictures in its input: a second instruction chosen by code is plainer than a rule
  the model has to apply.

## Consequences

- With "Use my words exactly" nothing is rewritten; the WIKI tells the user to describe the result there.
- Deep snow stays faint with Qwen however it is described.
