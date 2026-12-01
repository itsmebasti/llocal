# ADR-0026: Memory bars measured from Windows' per-process counters

- Date: 2026-10-28
- Status: Accepted

## Context

Model cards got two bars for graphics card memory and RAM. The first version measured the whole card's used memory minus an idle baseline, and the working set of the process on the model's port. That was wrong: the working set counted the model file Windows keeps cached after loading as used RAM, and the GPU reading was sometimes taken while a model was still loading. Strata also runs its model in a child process, which was not counted.

## Decision

llocal measures every 10 seconds while a model runs, using Windows' own counters: dedicated GPU memory per process (`GPUProcessMemory` performance counters through CIM) and the private working set as RAM, summed over the model server's whole process tree. No GPU baseline. The highest value per model is kept in `%LOCALAPPDATA%\llocal\memory.json` and reset when that model's settings change. The old wrong values were deleted.

## Consequences

- The bars show measured peaks, so a card stays empty until its model has run once; the picture model fills in only after its first job.
- Layers llama.cpp keeps on the CPU through its file mapping do not show in RAM.
- Badges that only restated what a bar shows ("Experts in RAM") were removed.
