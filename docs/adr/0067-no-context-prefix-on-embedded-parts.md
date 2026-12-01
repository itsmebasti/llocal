# ADR-0067: No context prefix on embedded document parts

- Date: 2026-10-29
- Status: Accepted

## Context

Anthropic's "contextual retrieval" puts a short context in front of each chunk before embedding it and reports about a
third fewer failed retrievals. llocal already writes a summary per part, so the document's name and the part's summary
could go in front of each part at no extra cost.

## Decision

Tried and reverted. On the document evals (a frozen 43k-character document, Qwen 3.6 and EmbeddingGemma
on the processor) the question about the whole document passed every run with plain parts and only one of three with the
prefix: every part then carries similar context, and the matching gets blurrier. Parts stay embedded as they are.

## Consequences

- Before trying it again, measure it on a larger document set where single-part questions dominate; the eval decides.
