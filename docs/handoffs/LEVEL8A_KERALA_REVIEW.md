# Handoff Report — Level 8A: Kerala Label Review, Urban-Unit Audit, Polygon 1-to-1 Check & Versioned Datasets

- **Session:** Implementation session (`ADR-0013`), 2026-12-11 IST (+05:30).
- **Authorization:** Operator approved Level 8A on 2026-12-11. No network requests, no checkpoint/raw edits, no model training.
- **Resulting Status:** **REVIEW PENDING** — awaiting independent verification (`ADR-0013`) and operator approval.

---

## 1. What Was Checked

### 1.1 Step 2 v2 Conflict, Duplicate, Rename & Four-Class Review (`1,035` Kerala Source Rows, 2022–2025)
Reviewed every Kerala record in `data/processed/groundwater_labels/nationwide/corrected_labels.csv` (`608` national blockwise rows from `CGWB-BLOCK-2022/2023/2024/2025` + `427` state-report rows from `PNM1288` 2023, `PNM1622` 2024, `PNM2110` 2025):

| Check | Scope Checked | Result | Evidence / Audit File |
|---|---|---|---|
| **Duplicate units within year** | `CGWB-BLOCK-2022..2025` (`152`/yr) + state reports | **`0`** | `kerala_unit_rename_and_duplicate_audit.csv` |
| **Unit renames / code changes** | Cross-year comparison `2022` vs `2023/2024/2025` | **`0`** (identical `152` blocks in all 4 years) | `kerala_unit_rename_and_duplicate_audit.csv` |
| **Saline / non-four-class labels** | All `1,035` rows | **`0`** (`Safe`, `Semi-Critical`, `Critical` only; `0` `Over-Exploited`, `0` `Saline`) | `kerala_label_conflict_review.csv` |
| **`PNM1288` (2023, 152 rows)** | Cross-source & stage-vs-category | **`0` conflicts** (`152/152` match `CGWB-BLOCK-2023`; `119/30/3`) | `kerala_label_conflict_review.csv` |
| **`PNM1622` (2024, 150 rows)** | Cross-source & cached PDF text (`pp. 80–85`) | **`0` true conflicts** (`27` raw `STAGE_CATEGORY_MISMATCH` rows are wrapped `semi_` above `critical` -> `semi_critical` agreeing with `CGWB-BLOCK-2024` `120/29/3`; `2` missing rows `Kunnamangalam`, `Chirayinkil` also wrapped `semi_`) | `kerala_label_conflict_review.csv` |
| **`PNM2110` (2025, 125 rows)** | Cross-source & cached PDF text (`pp. 88–93`) | **`0` true conflicts** (`125/125` match; missing `27` rows are wrapped `semi_crit`/`ical` matching `CGWB-BLOCK-2025` `123/27/2`) | `kerala_label_conflict_review.csv` |

### 1.2 Urban-Unit Review (`urban_units.py` Rules Applied to Kerala)
- Audited `PNM1288` pages 30–32 (`Table 6: List of Urban Habitations in Kerala which have been Combined with Adjacent Blocks`):
  - **Quote (`PNM1288` p. 30):** *"The ground water resources of urban habitations comprising 6 Municipal Corporations, 87 Municipalities and 1 Township have not been assessed separately due to constraints of data availability. Instead, they have been combined with one of the adjoining blocks based on their hydrogeologic setting."*
  - Extracted **all `94` urban habitations** (`6` Municipal Corporations, `87` Municipalities, `1` Township) into `data/audit/level8a_kerala/kerala_urban_unit_review.csv`.
  - **Ruling:** Unlike MP (`4` urban areas) and RJ (`7` urban areas), Kerala has **`0` separate `URBAN_AREA` assessment units** in official CGWB/state assessments (`0` rows changed or re-typed; all `152` units remain officially **`BLOCK`**).

### 1.3 Exclusions & Exact 1-to-1 2017 Block Polygon Verification
- Out of **`608`** Kerala candidate rows (`152` blocks × `4` years):
  - **`416` (`104` blocks × `4` years)** remain eligible (`training_eligibility = YES`).
  - **`192` (`48` blocks × `4` years)** remain **excluded** with documented reasons in `data/audit/level8a_kerala/kerala_exclusion_manifest.csv`:
    - **`176` rows** (`44` blocks): `HISTORICAL_GEOMETRY_UNRESOLVED` (`CANDIDATE` LGD fuzzy/unverified district).
    - **`12` rows** (`3` blocks): `UNIT_IDENTITY_CONFLICT` (`UNRESOLVED` — `Elam Desom`, `Panur`, `Chirayinkil` lack matching `LGD_BLOCK` entity).
    - **`4` rows** (`1` block): `IDENTITY_VERIFIED_BOUNDARY_UNCERTAIN` (`GEOMETRY_REVIEW` — `Kaduthuruthy`, ring self-intersection in source polygon).
- **1-to-1 Polygon Check (`BM_BLOCK_2017/Kerala.geojson`):** All `152` polygons in `Kerala.geojson` have unique `block_lgd` (`max = 1`). All **`104` / `104`** remaining certified Kerala blocks (`416` rows) match **exact `1` polygon** (`kerala_polygon_1to1_verification.csv`).

---

## 2. Level 7B Kerala Counts Before vs. After Review (`class × year`)

Because the Level 8A conflict, urban, and 1-to-1 polygon review found `0` additional exclusions among the `416` certified Kerala candidate rows, all Kerala counts remain unchanged (`Safe / Semi-Critical / Critical / Over-Exploited = Total`):

| Design | 2022 | 2023 | 2024 | 2025 | Kerala Total (Before -> After) |
|---|---|---|---|---|---:|
| **`GWL_ONLY`** | `69/9/2/0 = 80` | `48/8/1/0 = 57` | `58/13/2/0 = 73` | `73/12/2/0 = 87` | `297` -> **`297`** |
| **`GWL_IMD`** | `69/9/2/0 = 80` | `48/8/1/0 = 57` | `58/13/2/0 = 73` | `73/12/2/0 = 87` | `297` -> **`297`** |
| **`MANUAL_GE2_IMD`** | `69/9/2/0 = 80` | `49/8/1/0 = 58` | `63/14/2/0 = 79` | `73/12/2/0 = 87` | `304` -> **`304`** |

---

## 3. Two Versioned Dataset Builds (`data/processed/h12/level8a_20261211/`) — No Training Performed

- **`step4_gwl_only_reproduction_diffs = 0`** (`MAIN_WITHOUT_KERALA/GWL_ONLY` matches `step4_h12_20261210/GWL_ONLY` across all `1,165` rows and all `39` base columns).
- **`inputs_unchanged = true`**, **`no_model_trained = true`**, **`assert_no_leakage` verified on every row**.
- **Important ADR-0019 D3 Caveat:** All `IMD_RF25_GRIDDED` rows carry `imd_publication_date_status = UNKNOWN_REQUIRES_OPERATOR_RULING_ADR0019_D3`.

| Version | Design | Total Rows | Kerala Rows (`is_kerala=True`) | Classes (`S/SC/C/OE`) | SHA-256 |
|---|---|---:|---:|---|---|
| **`MAIN_WITHOUT_KERALA`** | `GWL_ONLY` | 1,165 | 0 | `854 / 100 / 22 / 189` | `67b888f6…fd84d` |
| **`MAIN_WITHOUT_KERALA`** | `GWL_IMD` | 1,165 | 0 | `854 / 100 / 22 / 189` | `67b888f6…fd84d` |
| **`MAIN_WITHOUT_KERALA`** | `MANUAL_GE2_IMD` | 1,354 | 0 | `886 / 109 / 36 / 323` | `6d9428de…a787` |
| **`MAIN_WITH_KERALA`** | `GWL_ONLY` | 1,462 | **297** | `1,102 / 142 / 29 / 189` | `0480797a…9990` |
| **`MAIN_WITH_KERALA`** | `GWL_IMD` | 1,462 | **297** | `1,102 / 142 / 29 / 189` | `0480797a…9990` |
| **`MAIN_WITH_KERALA`** | `MANUAL_GE2_IMD` | 1,658 | **304** | `1,140 / 152 / 43 / 323` | `6b5d43fc…662` |

---

## 4. Files Created & Tests
- **Code & Tests:** `level8a_kerala_review/__init__.py`, `level8a_kerala_review/kerala_label_audit.py`, `level8a_kerala_review/build_datasets.py`, `level8a_kerala_review/tests/test_level8a.py` (**5 tests in 0.071s, OK**).
- **Audits (`data/audit/level8a_kerala/`, git-ignored):** `kerala_label_conflict_review.csv`, `kerala_exclusion_manifest.csv`, `kerala_unit_rename_and_duplicate_audit.csv`, `kerala_urban_unit_review.csv`, `kerala_polygon_1to1_verification.csv`, `level8a_class_counts_after_review.csv`, `level8a_review_summary.json`, `level8a_datasets_manifest.json`.
- **Datasets (`data/processed/h12/level8a_20261211/`, git-ignored):** `MAIN_WITHOUT_KERALA/*`, `MAIN_WITH_KERALA/*`, `level8a_datasets_manifest.json`.
- **Report:** `docs/handoffs/LEVEL8A_KERALA_REVIEW.md` (this handoff).

## 5. Next Required Steps (`ADR-0013`)
1. Fresh independent verification session reviews Level 8A artifacts and reproduces counts/exclusions.
2. Operator decides on `ADR-0019 D3` IMD publication-date ruling (`UNKNOWN_REQUIRES_OPERATOR_RULING_ADR0019_D3`) and whether to use `MAIN_WITHOUT_KERALA` or `MAIN_WITH_KERALA` for downstream training.
