# Step 3 Report B — Groundwater Scientific Eligibility Audit

**Date:** 2026-12-10 (IST) | **Primary Source:** `data/processed/groundwater/reconciled_five_state_v1_20261209_v1` (35 partitions; `28,207,703` accepted observations; `28,343` stations; `165` canonical districts; `2020-01-01` .. `2026-10-31`)

## 1. Datum & Acquisition-Mode Separation (`step3_gwl_qa_summary.json`)
| Datum Group | `datatype_code` | Manual | Telemetric | Total | Policy |
|---|---|---:|---:|---:|---|
| **Depth below ground (`m`)** | `GGZ` | 208,307 | 26,638,821 | **26,847,128** | **Primary accepted datum** (normalize sign; filter `abs > 500` / `±999`) |
| **Depth below ground (`m`)** | `HGZ` | 157,888 | 16,983 | **174,871** | **Primary accepted datum** (keep mode separate) |
| *Subtotal Depth* | `GGZ + HGZ` | *366,195* | *26,655,804* | ***27,021,999*** | Never mix with elevation without ground-level datum |
| **Elevation AMSL (`m`)** | `MS4` | 0 | 1,176,624 | **1,176,624** | **Separate feature family** (no ground-elevation conversion) |
| **Elevation AMSL (`m`)** | `MSL` | 5,026 | 4,054 | **9,080** | **Separate feature family** |
| *Subtotal Elevation* | `MS4 + MSL` | *5,026* | *1,180,678* | ***1,185,704*** | Excluded from raw depth pooling |
| **Total Accepted** | All | **371,221** | **27,836,482** | **28,207,703** | **`0` station overlap** between `Manual` & `Telemetric` in all 5 states |

## 2. Sign Conventions, Outliers & Conflicts
- **Negative depths:** `25,774,676` `GGZ` rows and `284` `HGZ` rows store depth as negative; Step 4 must normalize depth sign per agency/datatype rather than dropping negatives.
- **Extreme/sentinel values (`abs > 500` or `±999`):** `149,521` (`GGZ`), `1` (`HGZ`), `372,576` (`MS4`), `201` (`MSL`) — must be filtered as invalid before aggregation.
- **Quarantined conflicts:** `627` Rajasthan `CONFLICT_FLAGGED` observations in `quarantined_conflicts.csv.gz` remain **excluded**.
- **Unresolved source windows:** `72` Odisha `GGZ` 500-error windows, `51` Odisha overlapping-page windows, `85` contradictory empty windows, Churu (`RJ`), and Ramanathapuram (`TN`) remain **unresolved** (never zero-stress).

## 3. H12 Historical-Window Station Coverage (`step3_gwl_h12_coverage.csv`, `DEPTH` only)
| State | Year | Manual `>=4` & Pre+Post | Telemetric `>=4` & Pre+Post | Key Scientific Finding |
|---|---|---:|---:|---|
| **Madhya Pradesh** | 2022 | 19 | 0 | `6,476` Manual stations have `<4` readings (2–3/yr) |
| **Madhya Pradesh** | 2023 | 2 | 300 | Telemetric dominates; Manual sparse at `>=4` |
| **Madhya Pradesh** | 2024 | 955 | 588 | Both modes well represented |
| **Madhya Pradesh** | 2025 | 0 | 1,194 | `1,334` Manual stations have `<4` readings in WRIS |
| **Odisha** | 2022 | 268 | 193 | Both modes represented |
| **Odisha** | 2023 | 298 | 363 | Both modes represented |
| **Odisha** | 2024 | 887 | 523 | Strongest coverage |
| **Odisha** | 2025 | 352 | 744 | Both modes represented |
| **Rajasthan** | 2022 | 53 | 96 | `6,935` Manual stations have `<4` readings |
| **Rajasthan** | 2023 | 55 | 102 | `6,893` Manual stations have `<4` readings |
| **Rajasthan** | 2024 | 441 | 102 | Strongest Manual coverage |
| **Rajasthan** | 2025 | 425 | 448 | Both modes well represented |

**Critical Step 4 Implication:** Requiring `>=4` readings on India-WRIS `Manual` stations drops thousands of valid semi-annual (pre+post monsoon) wells in MP/RJ; Step 4 should evaluate **both** `>=4` and `>=2` (pre+post monsoon pair) for `Manual` wells, while keeping `Manual` and `Telemetric` strictly separate!
