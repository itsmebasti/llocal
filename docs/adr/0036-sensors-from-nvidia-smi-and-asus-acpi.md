# ADR-0036: Sensors from nvidia-smi and ASUS's ACPI device

- Date: 2026-10-28
- Status: Accepted

## Context

The user wanted temperatures and fans in llocal, as G-Helper shows them. NVIDIA's tool reports GPU temperature and power, but no fan on laptops, because the laptop firmware controls the fans. Windows' standard ways to read CPU temperature need admin rights, and there is no standard fan reading. G-Helper reads CPU temperature and both fans from ASUS's firmware interface without admin rights.

## Decision

A sensor line at the top of the models panel shows GPU temperature and power from `nvidia-smi`, and CPU temperature and the CPU and GPU fans from ASUS's ACPI device (`\\.\ATKACPI`), using the same read-only status calls (DSTS) G-Helper makes; the codes were taken from G-Helper's public source. Readings are cached and taken at most every few seconds.

## Consequences

- No admin rights are needed and nothing is written to the firmware.
- The sensor code has no fallback for machines without an NVIDIA card or ASUS firmware; it is written for this machine.
