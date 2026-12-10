# ADR-0001: Workspace root, read-only legacy folders, and write boundaries

- **Status:** Accepted (M0). Subject to Codex review.
- **Date:** 2026-12-02
- **Deciders:** Project owner; Claude Code (implementation)

## Context
AquaViz has earlier experiments in `E:\Aqua` (Tamil Nadu datasets, ET collector, pilot models)
and `E:\MODEL\AquaViz_ML` (Tamil Nadu groundwater collector). The project brief also names
`E:\classification model`; that path does not exist on disk as of 2026-12-02. Those
experiments were Tamil-Nadu-only, mixed code with outputs, and are referenced by earlier
reports. Model 3 now targets all of India and will be developed by two agents: Claude Code
implements, and Codex verifies.

## Decisions

### 1. `E:\classification` is the new project root
A fresh root gives Model 3 a clean structure, its own Git history and its own config, without
inheriting Tamil-Nadu-specific assumptions. Every path in `config/project.json` must resolve
inside this root, and `tools/verify_m0.py` enforces this.

### 2. Old project directories are read-only
Earlier results, reports and handover packages depend on the exact files in `E:\Aqua` and
`E:\MODEL`. Editing them would silently invalidate that work and its checksums. Useful code is
**copied** into this repository with its provenance noted. It is never imported from, run
against, or written into the legacy folders. No symlinks or junctions may point into them,
because a junction would let ordinary writes reach a legacy folder.

### 3. Separate code and data directories
Code (`level*/`, `gec_labels/`, `model3_classification/`, `tools/`) is small, reviewed and
version-controlled. Data (`data/`), model artifacts (`models/`) and logs (`logs/`) are large,
generated and partly immutable. Keeping them apart:
- Keeps Git small and free of data or secrets (enforced by `.gitignore`).
- Makes raw-data immutability easy to audit.
- Lets either agent review code without touching data.

### 4. No simultaneous writes by both agents
SQLite checkpoints and append-only exports are not safe under concurrent writers from
separate processes and agents. Concurrent writes could corrupt a checkpoint, duplicate pages
or interleave records. Rules:
- One agent owns a task.
- One process at a time holds a checkpoint lock.
- The reviewing agent reads but does not write the same data files during review.

### 5. Data collection and model training are separate milestones
Collection (M3–M6) produces immutable, audited raw datasets. Matching and features (M7–M8)
and training (M9–M10) consume them. Separating them:
- Keeps a modelling bug from corrupting raw data.
- Lets training be repeated without re-downloading.
- Makes temporal cutoffs and leakage controls checkable.
- Stops a milestone from being treated as permission to start the next one.

## Consequences
- Legacy code that is reused must be copied and adapted, with a provenance note.
- Each milestone ends with a handoff and independent verification before it can be COMPLETED.
- Coverage that has not been measured is reported as UNKNOWN.
