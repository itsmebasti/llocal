# ADR-0038: Model downloads from Hugging Face and Ollama's library, done by llocal

- Date: 2026-10-28
- Status: Accepted

## Context

The user wanted to tell the assistant "get the latest Qwen" and not have to download anything outside llocal. The assistant (ADR-0020) must not download or install anything itself, so a request in plain words cannot pull arbitrary software onto the PC. The assistant can only add llama.cpp models on its own, and those are GGUF files, mostly published on Hugging Face; one of the models in use came from Ollama's library, which serves plain GGUF files from its registry.

## Decision

The assistant gets read-only lookup commands, built into `llocal.py`: `hf-search` and `hf-files` (Hugging Face's public API) and `ollama-files` (Ollama's registry manifests; its library has no search, so it needs a `name:tag`). It writes a model entry with `metadata.download`, naming the Hugging Face repo and file or the Ollama `name:tag`. Before "Apply" llocal lists the file, its size and source, and refuses when the disk is too full. After "Apply" llocal itself downloads into `%LOCALAPPDATA%\llama.cpp\models` as a queue job with progress on the model's card; stop cancels and removes the partial file. Ollama's model and mmproj layers are saved as `<name>-<tag>.gguf` and `<name>-<tag>-mmproj.gguf`. Entries whose file is missing are downloaded again at startup.

## Consequences

- Downloads are visible, stoppable and approved with their size.
- Strata's models stay with Strata's own setup, and picture models need code, so neither is downloadable this way.
- A download that is interrupted starts over at the next start.
