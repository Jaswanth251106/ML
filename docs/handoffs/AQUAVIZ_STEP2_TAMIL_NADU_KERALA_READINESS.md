# Step 2 Report 4 — Tamil Nadu & Kerala Readiness Report

**Date:** 2026-12-10 (IST) | **Status:** Both States Deferred Outside Initial 3-State `BLOCK` Pilot (`ADR-0017`)

## 1. Tamil Nadu Readiness (`DEFERRED — 0 Certified Polygons`)
- **Labels:** `2020` & `2022` use **`FIRKA`** (`1,165` & `1,166` primary; `1,131` & `1,128` 4-class; `0` unit identity verified). `2023–2025` use **`TALUK`** (`313` in 2023, `1,513` in 2024/2025; `308` 4-class/yr; `231` unit identity verified/yr).
- **Geography:** **`0` certified polygons** for either `FIRKA` or `TALUK` (`geometry_unavailable = 100%`). `FIRKA` and `TALUK` are never merged or converted.
- **Conditions for Tier A:** Acquire and verify official `TALUK` (and/or `FIRKA`) polygons and establish unit-system policy.

## 2. Kerala Readiness (`CANDIDATE CROSSWALK READY — REQUIRES SCOPE APPROVAL`)
- **Why `0` rows in `forecasting_row_plan.csv`:** `forecasting_row_plan.csv` was built from the 4-state M6/M7 baseline (`official_labels_corrected.csv`), not the nationwide M6/M7 tables.
- **Actual Nationwide M6/M7 Status (`2022–2025`, `BLOCK`):** `152` `VERIFIED_FOUR_CLASS` labels per year (`608` total). Of these, **`104` per year (`416` total across `2022–2025`)** already have `IDENTITY_VERIFIED` + `GEOMETRY_CERTIFIED` (`LOW` temporal risk, Bharat Maps 2017 `BLOCK` polygons), `1/yr` (`4`) is `GEOMETRY_REVIEW`, `44/yr` (`176`) are `CANDIDATE` (`GEOMETRY_UNAVAILABLE`), and `3/yr` (`12`) are `UNRESOLVED`.
- **Disposition:** Preserved in [step2_crosswalk_candidates.csv](file:///e:/classification/data/processed/groundwater_labels/step2_v1_20261210/step2_crosswalk_candidates.csv) as `OUTSIDE_PILOT_SCOPE(Kerala)`, ready for future pilot-scope expansion if operator-approved.
