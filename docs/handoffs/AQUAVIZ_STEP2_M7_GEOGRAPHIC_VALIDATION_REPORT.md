# Step 2 Report 2 — M7 Geographic Validation Report

**Date:** 2026-12-10 (IST) | **Status:** Implementation Complete — Pending Independent Verification (`ADR-0013`)

## 1. Historical Polygon Vintage Validity (Bharat Maps 2017 vs. 2022–2025 Labels)
From `data/processed/geography/nationwide/label_geography_crosswalk.csv` (`data/processed/geography/block_boundaries/bm_block_2017_4326.geojson`, `1,361` features):
- **`VINTAGE_VERIFIED`** (`GEOMETRY_CERTIFIED` + `LOW` temporal risk): **`2,183`** pilot `BLOCK` candidates (`994` MP, `836` OD, `353` RJ).
- **`IDENTITY_VERIFIED_BOUNDARY_UNCERTAIN`** (`GEOMETRY_REVIEW` + `MEDIUM` temporal risk): **`414`** pilot `BLOCK` candidates (`24` MP, `0` OD, `390` RJ — primarily Rajasthan 2023/2025 district/block reorganization uncertainty).
- **Disposition:** All `414` `IDENTITY_VERIFIED_BOUNDARY_UNCERTAIN` rows are **deferred/excluded** (`join_eligibility = NO`) from the strict certified `BLOCK` pilot in [step2_crosswalk_candidates.csv](file:///e:/classification/data/processed/groundwater_labels/step2_v1_20261210/step2_crosswalk_candidates.csv) and logged in [step2_exclusion_manifest.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/step2_exclusion_manifest.csv).

## 2. State-by-State & Year-by-Year Pilot Polygon Counts (`BLOCK`, `VERIFIED_FOUR_CLASS`)
| State | 2022 Certified | 2023 Certified | 2024 Certified | 2025 Certified | Total `VINTAGE_VERIFIED` | `GEOMETRY_REVIEW` (Deferred) |
|---|---:|---:|---:|---:|---:|---:|
| **Madhya Pradesh** | 248 | 248 | 249 | 249 | **994** | 24 |
| **Odisha** | 209 | 209 | 209 | 209 | **836** | 0 |
| **Rajasthan** | 89 | 87 | 89 | 88 | **353** | 390 |
| **Total** | **546** | **544** | **547** | **546** | **2,183** | **414** |
