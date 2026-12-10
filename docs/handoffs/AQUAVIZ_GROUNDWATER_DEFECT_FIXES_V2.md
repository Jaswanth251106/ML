# A. Groundwater Reconciliation Defect Fixes (v2)

**Date:** 2026-12-09 (IST)  
**Modified Implementation:** [m3_unresolved_reconcile.py](file:///e:/classification/level1_groundwater/src/m3_unresolved_reconcile.py)  
**Tests:** [test_z_unresolved_reconciliation.py](file:///e:/classification/level1_groundwater/tests/test_z_unresolved_reconciliation.py)

## 1. Defect A — Missing Five-State Filter on `r01_5`
- **Finding:** `r01_5` previously queried `groundwater_revisit_R01.sqlite` without `WHERE state_name IN (...)`.
- **Fix:** Added explicit parameterized `FIVE_STATES` filtering (`('Madhya Pradesh','Odisha','Rajasthan','Tamil Nadu','Kerala')`) on `MAIN`, `R01`, and `R02`, and reported `revisit_r01_other_states_verified` (`0`) and `revisit_r02_other_states_verified` (`5,454` Gujarat) separately.
- **Test:** `test_01_02_five_state_filtering_and_gujarat_exclusion` verifies Gujarat rows are excluded from five-state totals.

## 2. Defect B — Hardcoded Authorization & R02 Budget State
- **Finding:** `r03_plan` previously hardcoded `authorization_active=False` and `r02_budget_used=1500`.
- **Fix:** Added `_read_auth_state(root, con_r02)` to read `config/m3_authorizations.json` (`M3-D-R02-REVIEW` cap `1,500`, `M3-D-R03*` presence) and `COUNT(*) FROM attempts` in `groundwater_revisit_R02.sqlite` (`1,500` used, `0` remaining), failing closed on missing or invalid evidence.
- **Test:** `test_13_to_20_auth_idempotency_churu_ram_empties_and_readonly` verifies dynamic loading, exhausted budget refusal, and fail-closed behavior when `m3_authorizations.json` is absent.

## 3. Defect C — Missing Leaf-Window Filtering
- **Finding:** `main_unres` did not explicitly exclude non-leaf parent windows.
- **Fix:** Added `AND NOT EXISTS (SELECT 1 FROM windows c WHERE c.parent_window_id = w.window_id)` and explicitly reported `main_split_parents_all_states` (`5,219`) and `main_original_logical_unresolved` (`351`) alongside leaf unresolved (`570` all states, `551` five states).
- **Test:** `test_03_04_logical_parent_vs_leaf_and_split_windows` verifies non-leaf parent rows are excluded from leaf unresolved counts.
