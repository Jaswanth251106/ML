# Independent Verification Report — Groundwater Reconciliation v2

**Date:** 2026-12-09 (IST)  
**Role:** Independent verification session (read-only on all implementation files & checkpoints; per `AGENTS.md` and `ADR-0013`)  
**Decision:** **PASS — ready for operator-approved reconciliation** *(to a versioned downstream export, with internal `MAIN` deduplication applied at export)*

---

## 1. Defect Fixes Independently Verified
1. **Defect A (Five-state filtering on `r01_5`):** Verified in [m3_unresolved_reconcile.py](file:///e:/classification/level1_groundwater/src/m3_unresolved_reconcile.py) — `r01_5` and `r02_5` both filter `state_name IN FIVE_STATES`; `r01_other` (`0`) and `r02_other` (`5,454` Gujarat) are kept separate.
2. **Defect B (Dynamic authorization & ledger reading):** Verified `_read_auth_state()` reads [m3_authorizations.json](file:///e:/classification/config/m3_authorizations.json) and `attempts` in `groundwater_revisit_R02.sqlite` (`1,500 / 1,500` used, `0` remaining, `authorization_active=False`), failing closed when missing/invalid.
3. **Defect C (Leaf-window filtering):** Verified `main_unres` uses `NOT EXISTS (SELECT 1 FROM windows c WHERE c.parent_window_id = w.window_id)`, reporting `570` unresolved leaves (`551` five-state, `19` Gujarat), `5,219` split parents, and `351` original logical unresolved windows.

## 2. Deduplication & Count Semantics Verified
- Independently reproduced from `groundwater.sqlite`, `groundwater_revisit_R01.sqlite`, and `groundwater_revisit_R02.sqlite` (`?mode=ro`):
  - `R02` 5-state `VERIFIED_COMPLETE`: `358` leaf windows = **`102`** overlapping `MAIN` (casefold district) + **`256`** new eligible.
  - `R01` 5-state `VERIFIED_COMPLETE`: **`1`** Kerala window (`1,210` readings).
  - Total new eligible windows: `256 + 1` = **`257`**.
  - Cross-checkpoint deduplication (`groundwater_dedup_dry_run_v2.json`): `89,295` exact duplicates (`391,946` R02-only + `89,295` duplicates = `481,241` R02 total), `0` conflicts, `0` ambiguous identities, `1,210` R01-only → **`393,156`** net new observations, yielding **`29,599,259`**.
- **Important semantic qualification (Task 3):** `29,599,259` is **cross-checkpoint deduplicated (`MAIN` + `R01`/`R02` delta)**, **NOT** a globally unique count within `MAIN` itself: independent SQLite query found **`1,400` internal casefold-duplicate `VERIFIED_COMPLETE` window groups (`2,228,189` records)** inside `groundwater.sqlite` (e.g., `Betul` vs `BETUL`, `Dindori` vs `DINDORI`). Downstream export must deduplicate within `MAIN` as well.
- **Note on `_obs_identity`:** Uses `(agencyName, stationCode, dataTime, datatypeCode, dataAcquisitionMode, unit)` without `state`. In R01/R02 this produced `0` false collisions, though adding `state` is recommended for defense-in-depth.

## 3. Remaining Source Gaps & Safety
- **Odisha:** `72` `agency='Odisha'` `"GGZ"` server errors + `51` `Odisha GW` overlapping 1-day pages remain unresolved (`0` standard R03 retries).
- **Churu & Ramanathapuram:** Optional `0–4` requests (`8`-request cap), not yet authorized.
- **85 contradictory empties & 19 Gujarat windows:** Properly quarantined/excluded.
- **Tests:** `.\.venv\Scripts\python.exe -m unittest level1_groundwater.tests.test_z_unresolved_reconciliation level1_groundwater.tests.test_z_nationwide_report_recovery -v` → **Ran 10 tests in 0.180s, OK**.
- **Live safety:** Zero collector processes running (`Free RAM: 1,191.3 MiB`, `Free Disk: 59.24 GiB`); Rainfall (`STOPPED_SOURCE_SAFETY`) and ET untouched.
