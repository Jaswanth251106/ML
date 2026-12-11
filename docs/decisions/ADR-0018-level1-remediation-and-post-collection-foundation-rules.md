# ADR-0018 — Level 1 remediation: closed collection authorizations, restored legacy folders and post-collection foundation rules

- **Status:** PROPOSED (implemented 2026-12-10; awaiting independent verification under ADR-0013 and the user's authorization)
- **Decided by:** the user (operator), 2026-12-10, in answer to four explicit questions after `docs/milestone_reports/LEVEL1_VERIFICATION.md`
- **Relates to:** ADR-0003 (milestone-aware foundation checks), ADR-0012 (M3 collector integration), ADR-0013, ADR-0015 (common transmission boundary), `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md`, `docs/handoffs/LEVEL1_REMEDIATION.md`

## Context

The independent Level 1 verification found one FAIL (no external backup) and several failing checks:

- 42 M3 collection authorizations were still `ACTIVE`, although the operator had closed collection (V3-D7, run 477 ABANDONED).
- `E:\Aqua` and `E:\MODEL` had been moved to the Recycle Bin on 2026-12-03. The M1 audit therefore could not run.
- The M0 foundation verifier still enforced rules written before any collection: no collected data in the project, no git remotes, `collection_status` `NOT STARTED`. These rules can no longer be true. Data was collected under authorization, and the user set up the GitHub remote.
- Several group G and Y tests failed for reasons that were not defects in the collectors.

## Decisions

1. **All 42 ACTIVE M3 authorizations are CLOSED.**
   - Tool: `tools/level1_close_m3_authorizations.py --apply`.
   - It refuses to write while a groundwater runner holds the lock or a run is RUNNING. It copies the register to `logs/level1/` first, and it recomputes each record's `gate.record_sha256`.
   - Only `status` and `record_sha256` change.
   - New collection needs a new authorization record.
2. **`E:\Aqua` and `E:\MODEL` were restored** from the Recycle Bin to their original locations, unchanged.
   - Afterwards `verify_m1.py` reproduces the M1 inventory: 0 added, 0 removed, 0 modified.
   - Both folders remain strictly read-only.
   - `E:\classification model` stays in the Recycle Bin, as before.
3. **Post-collection foundation rules** (`tools/verify_m0.py`, `tools/verify_m1.py`). They replace three M0-era rules:
   - **`collection_status`**: must equal its value derived from the milestone register.
     - NOT STARTED before M3 starts.
     - COMPLETED only when M3, M4 and M5 are all COMPLETED.
     - IN PROGRESS otherwise.
     - Each `collection_stages[].status` must equal its milestone's status.
     - `config/project.json` now records `IN PROGRESS`, and stage statuses M3 IN PROGRESS, M4/M5/M6 REVIEW PENDING.
     - `training_status` must still be `NOT STARTED`.
   - **Collected data**: once collection has started (consistent config), the git-ignored areas may hold collected data. These are `data/`, `logs/`, `data_backup/` and `Manual/`. Still flagged:
     - model artifacts (`.joblib`, `.pkl`, `.pt`, `.onnx`, …) anywhere;
     - executables anywhere;
     - data files in any other folder;
     - anything but small plan files in `models/`.
     - Without a consistent config, the strict M0 behaviour applies.
   - **Git remote**: at most one remote, named `origin`. It must use https, embed no credentials in the URL, and use the same URL for fetch and push. `.gitignore` must ignore the new areas (`data_backup/`, `Manual/`, `.venv_geo/`, `data/interim/`, `data/coverage/`, WAL files). The verifier proves this with `git check-ignore`.
4. **Test corrections.** The intent of each test is kept; only obsolete expectations change.
   - **Group W (register tests):** the register must hold no ACTIVE record. Every record must be CLOSED, validate, and match its draft or its continuation handoff.
   - **Group G (subprocess ban):** `collect_nationwide.py` may call `subprocess.run` in exactly two functions. One starts `m3_collect.py` with an argument list. The other runs a fixed PowerShell process scan. `shell=True` is banned. Every other file keeps the ban.
   - **Group Y (network imports):**
     - `.venv_geo` is skipped, like `.venv`.
     - The other datasets' approved clients are listed with exactly the network modules each may import.
     - Inside `level1_groundwater/`, only `transport.py` may import network modules.
   - **Group X (revisit plan):**
     - The revisit-plan test runs against its own workspace instead of the real project.
     - A new test proves that orphaned round storage is refused.
     - The real orphaned R01/R02 storage is an open item; no round records were invented.
   - **Pacer test (`tools/tests/pipeline_fake_collector.py`):** slot times are logged at full precision (`repr`). Rounding to microseconds made spacing checks fail by 1 µs.

## Consequences

- `verify_m0.py` still fails on data outside the allowed areas, model artifacts, executables, inconsistent status values, extra or credential-bearing remotes and un-ignored data folders.
- Pre-collection behaviour is unchanged for a workspace whose config says collection has not started.
- Closing the authorizations does not alter any checkpoint, raw file or run. Restarting groundwater collection requires a new user authorization.
- These changes do not change any milestone definition or status, and they do not authorize Level 2.

## Amendment — training phase (Level 7A, 2026-12-11)

- **Decided by:** the user (operator), Level 7A brief, step 1: "fix the milestone record (current_milestone,
  training_status, M9-M12) together with tools/verify_m0.py (exempt .venv_ml, allow models/model3_h12_v1/)".
- **Record:** `current_milestone` M8 → **M12**; `training_status` NOT STARTED → **IN PROGRESS**; M9–M12 NOT STARTED →
  **REVIEW PENDING** (Levels 3–5, each verified CONDITIONAL PASS; COMPLETED still needs the user's authorization).
  M11's "independent of the M9/M10 sessions" criterion is not met and stays recorded as such in `MILESTONES.md`.
- **Rules added to `tools/verify_m0.py`** (mirroring decision 3 for collection):
  - `training_status` must equal its value derived from M9–M12: NOT STARTED until M9 starts; COMPLETED only when
    M9–M12 are all COMPLETED; IN PROGRESS otherwise. `verify_m1.py` applies the same rule.
  - `.venv_ml` (isolated ML environment, operator-approved installs in Levels 3, 5 and 6) is skipped like `.venv`
    and `.venv_geo`.
  - Once training has started (consistent config and M12 started), model artifacts are allowed **only** as the
    exact files of `models/model3_h12_v1/` (`model.joblib`, `metadata.json`, `MODEL_CARD.md`), and `model.joblib`
    must match the SHA-256 recorded in `metadata.json`. The git-ignored Colab bundle `demo_bundle/` may hold its
    copies (its `model.joblib` must be byte-identical to the package), and small `.csv` report tables may live
    under `reports/` (e.g. `reports/level3_metrics.csv`). Every other model artifact, data file or executable is
    still reported.
- **`tools/verify_m1.py`:** a legacy root that no longer exists is reported as one clear FAIL ("every legacy root
  still exists") and its files are skipped, instead of crashing. This concerns CLSMODEL, the Recycle Bin copy of
  `E:\classification model` (`$RKM3CNG`), which vanished on 2026-12-11 from outside the project. How M1 should refer
  to it is an open operator decision.
- **Status of this ADR** is unchanged: PROPOSED until the user authorizes it.

