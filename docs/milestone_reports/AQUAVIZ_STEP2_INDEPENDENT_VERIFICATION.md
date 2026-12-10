# Independent Verification Report — Step 2: M6 Official Label Corrections & M7 Geographic Mapping

- **Verification Session:** Fresh independent review (`ADR-0013`), strictly read-only on all implementation-owned files, raw PDFs, original labels, checkpoints, `ADR-0017`, and `MILESTONES.md`.
- **Date (local, with UTC offset):** 2026-12-10T11:20:00+05:30
- **Verdict:** **CONDITIONAL PASS — Step 2 outputs can be used only under specified restrictions.**

---

## Section A — Overall Outcome
**CONDITIONAL PASS.** All Step 2 counts (`8,870 = 2,183 + 6,687`; `2,614 -> 2,183` pilot reconciliation), parser fixes (`6,553` `CGWB-BLOCK-2023` rows, `0` unresolved), conflict exclusions (`RJ-2023` 5 units / 11 `EVIDENCE_FAVOURS`, `MP-2025` `Shahgarh`/`Chachoda`, `80` urban overlay rows), and unit tests (`153` tests across `offline_followup`, `level4_labels`, `level4_geography`, all exit `0`) independently reproduce. The **conditional** restriction is required because the `2,183` `VINTAGE_VERIFIED` `BLOCK` candidates rely on Bharat Maps **2017** polygons (`BM_BLOCK_2017`) applied to **2022–2025** labels via absence of detected district-move/new-block flags rather than direct comparison against 2022–2025 official block boundary shapefiles.

---

## Section B — Parser Review (`level4_labels/nationwide/list_parser.py`)
- Independently re-parsed all `115` cached pages of `CGWB-BLOCK-2023` (`data/interim/official_groundwater_assessments/text/CGWB-BLOCK-2023/page_*.txt`) and compared against `data/processed/groundwater_labels/nationwide/raw_extracted_labels.csv`:
  - **Row count & unresolved:** `6,553` before = `6,553` after; `0` unresolved.
  - **Wrapped unit-name corrections:** All `10` affected AP/HR/HP rows (`p1:l41`, `p1:l45`, `p1:l81`, `p1:l85`, `p1:l119`, `p1:l123`, `p8:l39`, `p8:l43`, `p38:l43`, `p38:l47`, covering all `7` rows in `wrapped_name_defects_2023.csv` + `3` paired rows) are cleanly corrected with `original_record` preserved.
  - **Chhattisgarh wrapped-district rows (page 29):** `10` rows changed (`p29:l41..p29:l107`), `8` gaining the wrapped district prefix and `2` (`p29:l41` Kanker, `p29:l83` Mahasamund) dropping the spurious trailing prefix.
  - **Header guard & isolation:** Table-header guard (`District|Assessment Unit|Categorization|Sl.No`) prevents row 0 on every page from absorbing column headers. Zero pilot-state (MP/OD/RJ) or `CGWB-BLOCK-2020/2022/2024/2025` rows were altered.

---

## Section C — Label Inventory (`step2_label_candidates.csv`)
Independently verified from `data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv` and `data/audit/step2_m6_m7_20261210/step2_exclusion_manifest.csv`:
- **Total 5-state 2022–2025 rows:** **`8,870`** (`2,183` `training_eligibility == 'YES'` + `6,687` `training_eligibility == 'NO'`).
- **Disjointness & uniqueness:** `len(eligible) + len(ineligible) == 8,870`, `len(ineligible) == len(exclusion_manifest) == 6,687`, `eligible` and `exclusion_manifest` `source_record_id` sets are strictly disjoint, and `0` duplicate `(state, district, unit_name, unit_type, assessment_year)` targets exist in `eligible`.

---

## Section D — Three-State Pilot (`2,614` -> `2,183` Reconciliation)
Independently reproduced from `forecasting_row_plan.csv` (`2,614` `UNIT`+`BLOCK` rows in MP/OD/RJ) and `step2_label_candidates.csv`:
- **Madhya Pradesh:** `1,033` -> **`994`** (`248` in 2022, `248` in 2023, `249` in 2024, `249` in 2025). Reduction `-39`: `24` `GEOMETRY_REVIEW` + `15` MP-2025 duplicate/conflict exclusions.
- **Odisha:** `836` -> **`836`** (`209` per year, 2022–2025; `0` `GEOMETRY_REVIEW`).
- **Rajasthan:** `745` -> **`353`** (`89` in 2022, `87` in 2023, `89` in 2024, `88` in 2025). Reduction `-392`: `390` `GEOMETRY_REVIEW` + `2` duplicate/non-verified exclusions.
- **Total:** `2,614 -> 2,183` (`-431` = `414` `GEOMETRY_REVIEW` + `17` non-geometric conflicts/duplicates). Tier A (`BLOCK`) and Tier B (`DISTRICT_ONLY`) remain strictly separate.

---

## Section E — Polygon-Vintage Findings (Critical)
Inspection of `level4_geography/nationwide/geometry_check.py` and `level4_geography/nationwide/build.py` confirms:
- `GEOMETRY_CERTIFIED` + `geometry_temporal_risk == "LOW"` (`2,183` rows) means: (1) `IDENTITY_VERIFIED` (LGD block code matched), (2) a topologically valid `BM_BLOCK_2017` polygon exists (`geometry_validity.csv`), and (3) no district-reassignment or new-block flag was detected.
- **Scientific limitation:** `BM_BLOCK_2017` is a **2017** vintage applied to **2022–2025** labels. No 2022–2025 official block shapefile is present to independently prove boundary invariance for units that kept the same name and district. Therefore, `2,183` is **conditionally verified** (identity + valid 2017 geometry + no detected split/move), and Step 3/4 must preserve `geometry_source_vintage = 2017` as an explicit limitation.

---

## Section F — Source Conflicts
- **Rajasthan 2023 (`5` units / `11` `EVIDENCE_FAVOURS` rows):** Independently verified in `label_conflict_review.csv` (`Keshorai Patan`, `Sayla`, `Udaipurwati`, `Kota_Urban`, `Reodar`). All `5` units are absent from `eligible` (`0` promoted) and remain quarantined awaiting operator adjudication.
- **Madhya Pradesh 2025 (`Shahgarh`, `Chachoda`/`Chachaura`, `Shahnagar`):** Independently verified that `GUNA/CHACHODA` (`CGWB-BLOCK-2025:p44:l109`) & `GUNA/Chachaura` (`MP-2025:p219:l21`), and `SAGAR/SHAHGARH` (`CGWB-BLOCK-2025:p46:l107`) & `SAGAR/Shahnagar` (`MP-2025:p227:l59`, distinct from `PANNA/Shahnagar` LGD `3934`) are all excluded (`training_eligibility = NO`).

---

## Section G — Urban Overlay
Independently reproduced from `urban_unit_correction_overlay.csv`:
- `80` rows (`49` RJ, `31` MP): **`45`** `URBAN_AREA` (`19` `SUPPORTED_UNIT_LEVEL_SAME_YEAR` + `26` `CONFIRMED_UNIT_LEVEL_SAME_DOCUMENT`), **`21`** `REVIEW_REQUIRED` (`UNRESOLVED_REVIEW`), **`14`** `QUARANTINED_CONFLICTING_EVIDENCE` (`QUARANTINED`). `45 + 21 + 14 = 80`.
- `0` of `80` urban overlay rows appear in `eligible` `BLOCK` pilot rows; authoritative M7 mapping was untouched.

---

## Section H — Tamil Nadu and Kerala
- **Tamil Nadu:** `FIRKA` (`2020/2022`) and `TALUK` (`2023–2025`) remain separate with **`0` certified polygons** in `state_year_mapping_coverage.csv` (`geometry_unavailable = 100%`). Note: `0` certified polygons in M7 reflects unavailable/unverified polygon layers in the repo, not proof that TN boundaries do not exist externally. Remains deferred outside Contract A.
- **Kerala:** Nationwide M6/M7 (`state_year_mapping_coverage.csv` & `label_geography_crosswalk.csv`) confirms `152` `VERIFIED_FOUR_CLASS` `BLOCK` labels/yr (`2022–2025`), with **`104/yr` (`416` total)** `IDENTITY_VERIFIED` + `GEOMETRY_CERTIFIED` (`BM_BLOCK_2017`, same 2017-vintage caveat as MP/OD/RJ) and `0` duplicate unit-years. Earlier `0` rows in `forecasting_row_plan.csv` resulted from its 4-state baseline scope. Preserved as `OUTSIDE_PILOT_SCOPE(Kerala)` pending operator scope decision.

---

## Section I — Temporal Policy (`ADR-0017`)
Verified `C(T) = 31 March T-1`, target years `2022–2025`, `label_publication_date` provenance recorded per document, target labels not rejected for post-cutoff publication, and `0` target-category/extraction-stage predictors in the Step 2 outputs.

---

## Section J — Tests
Executed read-only after implementation:
- `.\.venv\Scripts\python.exe -m unittest discover -s offline_followup/tests -t . -q` -> **55 tests in 0.288s, OK (exit 0)** (includes `test_step2_m6_m7.py` 8 test methods).
- `.\.venv\Scripts\python.exe -m unittest discover -s level4_labels/tests -t . -q` -> **63 tests in 1.096s, OK (exit 0)**.
- `.\.venv\Scripts\python.exe -m unittest discover -s level4_geography/tests -t . -q` -> **35 tests in 1.168s, OK (exit 0)**.
- `.\.venv\Scripts\python.exe tools\verify_m0.py` -> **exit 1** solely on the expected post-M0 `no collected data, checkpoints or model artifacts` check; all governance, `MILESTONES.md`/`config/project.json` parity, and `AGENTS.md`/`CLAUDE.md` checks **PASS**.
- **Coverage note:** `test_step2_m6_m7.py` uses synthetic fixtures for `above` wrapping and checks generated CSVs; it does not directly assert idempotent re-execution of `step2_build.py` (though `step2_build.py` is deterministic given identical inputs).

---

## Section K — Preservation
- `data/processed/groundwater_labels/m6_original_20261203/SHA256SUMS.txt`: **`5/5` files PASS**.
- `MILESTONES.md`, `config/project.json`, `ADR-0017`, and `groundwater.sqlite` / `rainfall.sqlite` / `evapotranspiration.sqlite` remain unmodified. (Note: for raw PDFs without a separate pre-Step-2 manifest hash file, non-modification is supported by unchanged directory/mtime state rather than a fresh whole-tree SHA256 diff.)

---

## Section L — Remaining Owner Decisions
`step2_decision_register.csv` (`6` items): `D-RJ-2023` (5 units), `D-MP-2025` (Shahgarh/Chachoda), `D-URBAN-80` (80 urban rows), `D-POLY-REV` (414 `GEOMETRY_REVIEW` rows), `D-TN-DEFER`, `D-KL-DEFER` (416 certified Kerala `BLOCK` candidates).

---

## Section M — Final Eligible Pilot Candidates
**`2,183` conditionally verified `BLOCK` candidates** (`994` MP + `836` OD + `353` RJ across `2022–2025`), subject to the 2017 Bharat Maps polygon-vintage restriction (`Section E`).

---

## Section N — Step 3 Readiness
The versioned Step 2 outputs ([step2_label_candidates.csv](file:///e:/classification/data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv), [step2_crosswalk_candidates.csv](file:///e:/classification/data/processed/groundwater_labels/step2_v1_20261210/step2_crosswalk_candidates.csv)) are **ready as conditional M6/M7 inputs for Step 3/4**, provided Step 3/4 preserve `geometry_source_vintage = 2017`, keep Tier A/Tier B separate, and do not promote any of the `6,687` excluded/deferred rows without operator approval.
