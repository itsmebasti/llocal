# ADR-0030: Ten tool rounds per answer, then a forced final answer

- Date: 2026-10-28
- Status: Accepted

## Context

A research prompt on a slow model used all 8 allowed tool rounds of llocal's chat loop (ADR-0022) and ended without a conclusion, showing only "let me look further". The limit protects against models that search in circles and block the graphics card, and against filling the context with page text (each page read adds up to about 12,000 characters). A check on remaining context room instead of a fixed count was proposed; the user chose a fixed 10.

## Decision

A chat answer may use up to 10 tool rounds. After that the model gets one more turn without tools and the instruction to answer with what it found.

## Consequences

- Every answer ends with a real reply.
- Small-context models can still run out of room before 10 rounds; very thorough research may want more rounds.
