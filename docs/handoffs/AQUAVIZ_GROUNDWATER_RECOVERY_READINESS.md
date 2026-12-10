# AquaViz Groundwater Recovery Readiness

**Date:** 2026-12-09 (IST)  
**Reconciliation Script:** [m3_unresolved_reconcile.py](file:///e:/classification/level1_groundwater/src/m3_unresolved_reconcile.py)

## 1. Readiness Summary
- **Initial controller unresolved count (5 states):** `551` (`570` including `19` in Gujarat).
- **Reconciled by scope:** `345` (`341` in 5 states) already `VERIFIED_COMPLETE` in R01/R02 (`487,905` readings total; `482,451` in 5 states); `125` (`139` all states) unresolved in R02; `85` contradictory empty; `1` Kerala R01; `1` Gujarat `PARTIAL`.
- **Offline recovery candidates:** `345` (`FULLY_RECOVERABLE_OFFLINE`) + `2` (`PARTIALLY_RECOVERABLE_OFFLINE`: Churu + Ramanathapuram).
- **Source-review / provider items:** `85` contradictory empty + `65` overlapping 1-day pages (`51` Odisha, `14` Gujarat) + `72` Odisha `"GGZ"` server errors.
- **New API requests potentially required (5 states):** `0` (if Churu/Ramanathapuram are reconciled offline) to `4` (`8` cap with retries).

## 2. Tests Executed
- `.\.venv\Scripts\python.exe -m unittest level1_groundwater.tests.test_z_unresolved_reconciliation -v` → **Ran 1 test, OK** (verifies 551 vs 125, Gujarat out-of-scope, categories A–E, Churu/Ramanathapuram, 85 empties, exhausted R02 budget, R03 sizing, idempotency, and checkpoint non-modification).

## 3. Required Operator Approvals & Next Safe Steps
1. **Independent verification:** Have a fresh verification session inspect the `v2` manifests and [m3_unresolved_reconcile.py](file:///e:/classification/level1_groundwater/src/m3_unresolved_reconcile.py) read-only.
2. **Offline reconciliation approval:** Authorize merging/reconciling the `341` five-state (`345` total) `VERIFIED_COMPLETE` R01/R02 windows into `groundwater.sqlite` (or downstream export) without altering raw archives.
3. **Optional R03 approval:** Only if live re-probing of `CHURU` and `Ramanathapuram` is desired, authorize an `8`-request R03 scope.
