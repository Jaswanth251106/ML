# Step 3 Report F — Evapotranspiration (ET) Scientific Contract Review

**Date:** 2026-12-10 (IST) | **Status:** **`SCIENTIFIC_DEFINITION_UNVERIFIED`** (Disabled in mandatory pilot; optional only after verification)

## 1. Source Identity & Coverage
- **Dataset:** `data/processed/evapotranspiration/collection/partitions/` (`30` `.jsonl.gz` files, `319,173` observations across `165` districts in 5 states: MP `98,583`, OD `58,020`, RJ `63,822`, TN `71,644`, KL `27,104`).
- **Period:** `2020-01-01` through `2025-06-30` (`et_four_state_summary.json`; `complete: true`, `0` unresolved windows; months after June 2025 confirmed empty).
- **H12 Cutoff Compatibility:** All four H12 look-back windows (`2020-04-01..2024-03-31` for target years `2022–2025`) fall strictly before `2025-06-30`, though `et_missing_data.csv` records `2,906` district missing-date ranges (`SOURCE_RETURNED_NO_ROW_FOR_DATE`).

## 2. Scientific Contract Assessment (`ET_VERIFICATION_20261206.md`)
- **API Payload:** `{stateName, stateCode, districtName, date, dataValue}` — **no `unit` field and no `quantity` type** are returned by `POST /Dataset/Evapo Transpiration`.
- **Supporting Evidence (Not Endpoint-Verified):** NRSC Bhuvan VIC-3L documentation and seasonal behavior (`0.21–4.41 mm` monthly means peaking in monsoon) support `mm/day` simulated actual (moisture-limited) ET, **but** no official India-WRIS endpoint specification confirms this layer's exact unit, grid resolution (`9 arc-min` vs `5.5 km`), or actual-vs-reference status, and district maxima reach `12.61–13.66 mm/day`.
- **Step 3 Ruling:** Retain ET as `SCIENTIFIC_DEFINITION_UNVERIFIED` and **disabled** in the mandatory `GWL + RF` pilot (`ADR-0017`). Optional ET sensitivity experiments may run only if separately approved.
