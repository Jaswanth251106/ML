# Handoff Report — ALL-INDIA Level 2: Build the all-India dataset

- **Session:** Claude Code implementation session, 2026-12-12. Status: **REVIEW PENDING** (independent verification
  by a separate session, ADR-0013). Nothing here is COMPLETED.
- **Authorization:** operator brief "I approve Level 2" (ADR-0020 APPROVED). No network requests. No training. `.venv_ml`.
- **Release:** `data/processed/allindia/level2_20261212/` + `data/processed/allindia/unit_registry.csv`
  (git-ignored data; SHA-256 of every input, code file and output in `manifest.json`).

## 1. Summary

| Output | Rows | SHA-256 (first 12) |
|---|---|---|
| `unit_registry.csv` (every verified label unit-year, 2020–2025) | 34,095 | `8502e6c7fdc6` |
| `TIER_A.csv.gz` (T = 2022–2025) | 9,098 | `06aa94e275ae` |
| `TIER_B.csv.gz` | 830 | `e18aefd20261` |
| `TIER_C.csv.gz` | 17,203 | `3d410c5c28e1` |
| `TRANSITIONS.csv.gz` (2017, 2020, 2022–2025 consecutive pairs) | 24,894 | `e0df239839be` |
| `station_qa.csv.gz` (audit) | 48,521 | `1289a452451d` |
| `h12_feature_dictionary_v3.csv` | 64 columns | `03ec4bcaf98e` |

Tiers are separate files and `manifest.json` says pooling is FORBIDDEN. TRANSITIONS is a label history, never a
feature table. EDA: `reports/allindia_l2_eda.md` (tables, plus 2 PNGs in `reports/allindia_l2/`).

## 2. What was built (brief items 1–7)

1. **Unit registry.** One row per crosswalk label row with `verified_eligibility` four-class or Saline. Columns:
   - state, assessment_year, official unit type, unit name, LGD code (+ type);
   - district LGD, poly_key, polygon source (geojson), vintage, status;
   - tier, downgrade_reason, category, label_availability.

   Tiers start from the ALLINDIA_L0 state tier and only move down:
   - no certified polygon → C (8,945 unit-years);
   - polygon shared by two label rows of one state-year → C (none occurred);
   - Tier A state with no station-window passing the GWL gate → B (888 unit-years in 10 states: Assam, Tripura,
     J&K, Nagaland, Mizoram, Arunachal, Meghalaya, Manipur, A&N, DNHDD).

   Result: A 11,216, B 916, C 21,963.
2. **Station matching.** This is Step 4 `station_location_qa` / `decide_location` / `assign_block`, unchanged. Two
   things are generalized:
   - The state test uses the district polygons of each state, merged as one MultiPolygon. The parts are not
     unioned; the even-odd test runs per part. Sources: BM_DISTRICT_CURRENT, nationwide plus the M7 file.
   - Assignment uses strict containment in one layer per LGD unit type (block / taluk / district), built from all
     2,779 certified polygons.

   Stations by source:

   | Source | Stations | Assigned to a certified unit |
   |---|---|---|
   | WRIS (MP/OD/RJ/KL) | 24,936 | 14,445 |
   | NWDP manual, unit m (all other states) | 23,585 | 8,864 |

   The by-state table by status is in EDA §4.
3. **Features v3** (`h12_feature_dictionary_v3.csv`). The Level 7C definitions, per unit:
   - GWL depth per mode and state-year z-scores;
   - Sen trends over 2020..T-2;
   - IMD water-year and JJAS T-2 with anomalies (now FEATURE per the ADR-0019 IMD note);
   - WorldCover with the vintage rule, WorldPop 2020, state_categorical.

   Added:
   - the four ADR-0020 priors;
   - `aquifer_type` and `mi_wells_per_km2`. These are **FEATURE_PENDING_SOURCE and empty in every row**: no aquifer
     map and no Minor Irrigation Census is on disk (`data/raw/static_layers/aquifer_probe` is empty), and downloads
     were not authorized.

   Station counts are QUALITY. Predictors: 35 (manifest `predictors`).
4. **TRANSITIONS.** One row per unit per consecutive pair of the unit's own available assessments. Columns:
   - prior/next category and SoE, years_between, changed, direction (better/worse; empty when unchanged;
     NA_SALINE when a side is Saline);
   - prior/next publication date (availability, else UNKNOWN), tier_next, next_holdout_status.

   Linking:
   - LGD_IDENTITY_VERIFIED where the crosswalk identity is verified, else NAME_MATCH_UNVERIFIED (state + district +
     normalized published name; descriptive use only);
   - 14 ambiguous name unit-years were dropped;
   - the 2017 rows come only from the Level 7A prior-only file (MP/OD/RJ).
5. **Release + manifest.** The output is written to `.__building__` and renamed; it is never overwritten. The
   registry refuses to overwrite with different content.
6. **Checks.** Each check raises on failure. Results are in `manifest.json` `checks`.
   - `assert_no_leakage` on every row. Observation dates used:
     - GWL station first/last dates, plus trend stations;
     - 31 Mar T-1 for IMD;
     - prior availability;
     - WorldCover/WorldPop publication dates.
   - Dictionary check with the v3 name guard (`rules.name_problems_v3`: ADR-0017/Step 4 patterns, ADR-0019 deny list,
     any other `soe` column, MS4/MSL; only the 4 prior names are allowlisted).
   - No column outside the dictionary.
   - One unit = one polygon in Tiers A/B (no poly_key or unit twice in a state-year).
   - Every 2025 row outside MP/OD/RJ is SEALED (5,826 rows).
   - Class × state × year × tier counts, prior-vs-current change counts and near-boundary counts are recorded in
     the manifest.
7. **EDA**: `reports/allindia_l2_eda.md`.

## 3. Findings the reviewer and operator should see

- **Tier B is almost all Safe** (827 of 830 four-class rows). Do not use it as a four-class training set.
- **GWL coverage in Tier A is thin and uneven**: 328 / 282 / 1,198 / 680 rows with a GWL depth for T = 2022–2025.
  Assigned stations often fail the ≥ 4 same-cycle gate (pre Apr–May and post Oct–Dec of T-2). That gate fits
  quarterly NWDP manual series poorly.
- **Priors follow the availability dates exactly:**
  - T=2022: none (the 2020 label is available 2022-01-31, after C(2022)).
  - T=2023: the 2020 label. T=2024: the 2022 label.
  - T=2025: mostly 2022. The 2023 label is available by C(2025) only for the 5 states with an early complete state
    document.
  - `prior_published_soe_pct` exists only where the prior is 2023+, i.e. only for T=2025 (457 Tier A rows), because
    no 2020/2022 SoE is in the label table. Near-boundary rows: 144 (A, 2025), 1 (C, 2025).
- **Label availability uses the `allindia` block of `config/label_availability_approved.json`**. That block is
  `IMPLEMENTED_PENDING_OPERATOR_DECISIONS` (L1 §4: 2017 date, 2023 national release, Kerala/Sikkim 2023).
  - The planned extra fail-closed check against each row's own source-document posting was **not** added.
  - shortcut: availability = state-year date only.
- **Kerala 2025 is SEALED** as the brief requires, although the Level 7D supplement already scored Kerala 2025 once.
  The operator decides whether it is SEEN_ONCE.
- **TRANSITIONS reveal sealed 2025 labels** (`next_holdout_status = SEALED`). Filter them before any analysis that
  must not see the 2025 test labels.
- **Missing by construction:**
  - Telemetric GWL outside the 4 WRIS states (NWDP telemetry excluded by the M8 ruling: 54.7 M rows skipped);
  - IMD for Karnataka taluks (no daily taluk release; shortcut in `imd_units`);
  - aquifer / MI columns.
- **NWDP manual semantics are provisional** (M8 ruling). The WRIS HGZ reading rule was applied: positive = depth;
  313 sign-ambiguous, 306 zero and 5 > 500 m readings dropped; 18 station-days with conflicting duplicate values
  dropped.
- Andhra Pradesh has 233 NWDP stations in QUARANTINED_EVIDENCE_CONFLICT (Tier C state; no effect on A/B).

## 4. Files

- **Created:**
  - `allindia_l2/__init__.py`, `rules.py` (tiers, holdout, boundary distance, priors, v3 name guard),
    `build.py`, `eda.py`;
  - `allindia_l2/tests/__init__.py`, `allindia_l2/tests/test_rules.py`;
  - `reports/allindia_l2_eda.md`, `reports/allindia_l2/*.png`;
  - this handoff.
- **Modified:** `docs/decisions/ADR-0020-all-india-contract.md`: status APPROVED 2026-12-12 per the operator's
  Level 2 brief.
- **Data (git-ignored):** the release dir, `unit_registry.csv`, `data/audit/allindia_l2/build_log.txt`.
- **Not mine, not committed:** `level8a_kerala_review/tests/__init__.py`, `graphify-out/`.

## 5. Commands executed

```
.venv_ml\Scripts\python.exe -B -m allindia_l2.build     # 2 runs; the first release was deleted (own output, same
                                                        # session) to blank `direction` on unchanged pairs; ~25 min
.venv_ml\Scripts\python.exe -B -m allindia_l2.eda
.venv_ml\Scripts\python.exe -B -m unittest discover -s allindia_l2/tests -t .
.venv_ml\Scripts\python.exe -B -m unittest discover -s tools/tests -t .
.venv\Scripts\python.exe tools\verify_m0.py
```

## 6. Tests (actual results)

- `allindia_l2/tests`: **Ran 8, OK**.
- `tools/tests`: **Ran 141, FAILED (failures=2, skipped=1)**. Both failures are the known `.venv_graphify` issue from
  L1: `test_no_collected_data_in_project` and `test_verify_m0_reports_pass`.
- `verify_m0.py`: **FAIL**, for the same `.venv_graphify` reason only. That fix still needs the operator's decision
  (delete it, or gitignore + SKIP_DIRS).

## 7. Blockers

None for verification. Aquifer and Minor Irrigation features need a source download (not authorized).

## 8. Pending (operator)

- L1 decisions still open: 2017 date, 2023 national release, Kerala/Sikkim 2023, Level 8A, `.venv_graphify`, the
  external robocopy MATCH/MISMATCH.
- Kerala 2025: SEALED or SEEN_ONCE.
- Whether to authorize aquifer / MI Census acquisition, and IMD for Karnataka taluks from the grid (`.venv_geo`).

## 9. Next recommended action

A fresh verification session reviews this handoff. It should:
- re-run `allindia_l2.build` into a scratch copy, or check hashes against the manifest;
- spot-check station assignment and priors;
- confirm the SEALED handling.

No modelling until that verification passes.

## 10. Changes requiring independent review

- `allindia_l2/` (all of it): especially `rules.unit_tier`, `rules.prior_features`, `rules.name_problems_v3`,
  `build.match_stations`, `build.stream_nwdp` and `build.imd_units`.
- ADR-0020 status change.
