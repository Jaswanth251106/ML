# Handoff Report — Level 2: Build the H12 training datasets

## 1. Summary
- **Milestone ID:** Level 2 (operator roadmap "Build the training dataset"). It builds on Step 4 `step4_h12_20261210` and the Level 1 approvals.
- **Responsible session:** Claude Code implementation session. It did not implement Step 4, Level 1 or the ADR-0018 remediation, and it verified none of them.
- **Role:** implementation
- **Date and time:** 2026-12-11, about 09:50–10:40 IST (+05:30)
- **Authorization:** the operator (Jaswanth) explicitly authorized the Level 2 build on 2026-12-11. The conditions were no network requests and no model training.
- **Resulting status:** **BUILT — REVIEW PENDING.**
  - Three datasets are built, verified by this session's own checks and described in the report.
  - No model was trained or fitted, and no preprocessor was fitted.
  - Training stays blocked (§7).
- **Context the operator should know:**
  - The Level 1 round 2 verification (`docs/milestone_reports/LEVEL1_VERIFICATION.md`, written 2026-12-11 09:48) lists §J items 1–5 "before Level 2" and states "This report does not authorize Level 2".
  - The operator authorized Level 2 directly, which ADR-0013 allows.
  - Those items are still open and are carried into §7.

## 2. Results

### 2.1 Build
`python -B -m offline_followup.step4_h12_dataset build` gave exit 0 in 5 min 18 s, and `inputs_unchanged = true`. The run log is `logs/level2/build_run.log`.

**Checkpoints:**
- I computed byte-level SHA-256 of all 29 files in `data/checkpoints` before and after the build: `logs/level2/checkpoints_before.json` and `checkpoints_after.json`.
- The two files are byte-identical (`cmp` OK).
- No SQLite file was opened.

| Dataset | Decision | File (`data/processed/h12/step4_h12_20261210/<DATASET>/`) | Rows | SHA-256 | S / SC / C / OE | Blocks / districts |
|---|---|---|---:|---|---|---|
| **PRIMARY** | mandatory set | `h12_feature_table_gwl_rf_primary.csv.gz` | 233 | `b5de2986…f13a` | 78 / 17 / 12 / 126 | 130 / 62 |
| **GWL_ONLY** | S4-D4 | `h12_feature_table_gwl_only_sensitivity.csv.gz` | 1,165 | `73de7f08…1a9f` | 854 / 100 / 22 / 189 | 495 / 97 |
| **MANUAL_GE2** | V3-D4 | `h12_feature_table_manual_ge2_variant.csv.gz` | 367 | `2209fc56…af7b` | 90 / 26 / 23 / 228 | 146 / 62 |

**Separate datasets, never pooled.**
- Each dataset has its own folder with three files: the table, a `manifest.json`, and a `feature_observation_dates.csv` sidecar.
- Each manifest records `never_pool_with`, `design`, `design_predictors`, `class_counts`, the table's hash and the sidecar's hash.
- The top-level `manifest.json` (`b4066469…1a45`) states `"pooling": "FORBIDDEN"`.
- The same BLOCK-year can appear in more than one dataset.

**Columns in every row:**
- `candidate_id`, `block_lgd`, `district_lgd_code` (GROUP), `state`, `target_year`;
- `official_category` (the TARGET: the four-class label; dictionary v1 names it this way, so no `label` alias was added);
- the 16 FEATURE columns of `h12_feature_dictionary.csv`;
- `baseline_persistence_prior_category` and `baseline_persistence_prior_year` (BASELINE_ONLY);
- publication and audit columns, `fit_eligible_when_heldout_*`, and the STATUS labels.
- The dictionary is byte-identical to Step 4 v1 (`7379426a…eeee`).

**Leakage checks (on every row of every file):**
- In the builder and again in `tools/level2_dataset_report.py`:
  - `check_predictor_columns` on the 16 FEATURE columns;
  - `offline_preparation.features.leakage.assert_no_leakage(features, observation dates, C(T) = 31 March T-1)`;
  - a window-start check: no observation before 1 April T-2.
- Result: all **1,765** rows passed, and the report tool found 0 problems.

### 2.2 Comparison with the Step 4 dry run (233 / 1,165 / 367)
**There are no differences.** I compared row by row by `candidate_id` against `data/audit/step4_h12_20261210/h12_candidate_abstention_manifest_DRY_RUN.csv`:

| Dataset | Dry run | Built | Only in build | Only in dry run | Label differences |
|---|---:|---:|---:|---:|---:|
| PRIMARY | 233 | 233 | 0 | 0 | 0 |
| GWL_ONLY | 1,165 | 1,165 | 0 | 0 | 0 |
| MANUAL_GE2 | 367 | 367 | 0 | 0 | 0 |

- **Rows by target year** equal the feasibility report's §6 table:
  - PRIMARY: 35 / 46 / 100 / 52;
  - GWL_ONLY: 146 / 180 / 477 / 362;
  - MANUAL_GE2: 93 / 88 / 122 / 64.
- **Class totals** are also identical. This was expected: the build re-runs the same candidate logic on the same pinned inputs, under options identical to the recommended dry-run policy.

### 2.3 Persistence rate (publication-gated prior, label_posted ≤ C(T))
- **2022–2024 (development years): undefined in all three datasets.**
  - **0 rows have a prior.** It is not a 0 % rate.
  - No 2022 or 2023 assessment was posted by C(2023) = 2022-03-31 or by C(2024) = 2023-03-31.
  - The pilot series has no 2020/2021 label (ADR-0017).
  - This is the same fact that leaves held-out 2023 and 2024 with 0 fitting rows.
- **2025:** every 2025 row has a prior: PRIMARY 52/52, GWL_ONLY 362/362, MANUAL_GE2 64/64. The prior year is mostly 2023.
  - Their prior-equals-label rate was **not computed**: it is the 2025 test-set score of the persistence baseline.
  - 2025 is the only chronological test year, and no sealed-test protocol exists (Level 1 round 2, §E.3).
  - `tools/level2_dataset_report.py --include-heldout-2025` computes it, overall and by state and class, once the operator decides.
- **This departs from the brief, task 5.** The brief asked for the rate overall, per state and per class. On the years where it can be computed without touching the test set, it does not exist.

### 2.4 EDA (`reports/level2_eda.md`, 12 PNGs in `reports/figures/level2/`)
- **Class counts:** state × year, all years.
- **Development years only (2022–2024):** missing % per feature, per-class medians, Pearson correlations, and persistence.
- **Main observations:**
  - **Class and state are still confounded.** In PRIMARY, every Critical (12) and Over-Exploited (126) row is in Rajasthan.
    - GWL_ONLY dilutes this, but Odisha (430 development rows) is almost all Safe.
  - **PRIMARY missing values (2022–2024):**
    - Manual depth features 35.4 %;
    - Telemetric 44.2 %;
    - Manual March recession 85.1 %;
    - rainfall 0 % (required by the design).
    - The `*_n_stations` counts are never missing.
  - **GWL_ONLY:** the rainfall features are missing on 77.5 % of development rows. They are never zero-filled, and `design_predictors` lists only the 12 GWL columns.
  - **Per-class medians (PRIMARY, development years):** Over-Exploited blocks are deeper:
    - Manual pre-monsoon median 18.7 m vs 8.9 m for Safe;
    - Telemetric fluctuation about −0.15 m vs +2.1 m.
    - Critical has only 5–10 non-missing values per feature.
- **Charts:** drawn by a stdlib + numpy PNG writer. No plotting library is installed, and installing one would need the network.

## 3. Files created
| Path | SHA-256 | Purpose |
|---|---|---|
| `tools/level2_dataset_report.py` | `4c88de3f…a571` | Re-verifies each dataset (hashes, columns, labels, leakage on every row, dry-run comparison); writes the EDA, persistence and PNG charts |
| `tools/tests/test_level2_dataset_report.py` | `0876f49d…6840` | 5 tests: persistence rule, blank ≠ 0, correlation minimum, PNG validity, font |
| `reports/level2_eda.md` | `791fedd6…cab` | EDA report |
| `reports/level2_summary.json` | `09e82b2a…280a` | Machine-readable counts, persistence and dry-run comparison |
| `reports/figures/level2/*.png` (12) | in the report folder | Class counts, missing %, correlation, persistence per dataset |
| `docs/handoffs/LEVEL2_DATASET.md` | — | This report |
| `data/processed/h12/step4_h12_20261210/**` (git-ignored) | §2.1 | The three datasets, sidecars, manifests and dictionary |
| `logs/level2/*` (git-ignored) | — | Build log, checkpoint fingerprints, test logs |

## 4. Files modified
| Path | SHA-256 now | Change |
|---|---|---|
| `offline_followup/step4_h12_dataset.py` | `b469b9fb…e3f2` (= build manifest `code_sha256`) | `build` writes PRIMARY, GWL_ONLY and MANUAL_GE2 (§5) |
| `offline_followup/tests/test_step4_h12_dataset.py` | `1f66ccb8…9df9` | Build test reads `PRIMARY/`; 7 new tests (§6) |

### 5. Builder changes (`offline_followup/step4_h12_dataset.py`)
- **Approval gating.**
  - `VARIANT_OPTIONS` and `authorized_variants()`: a variant is built only if its decision (V3-D4 or S4-D4) is `APPROVED` with exactly the implemented option, an approver and an ISO timestamp.
  - Otherwise the variant is recorded as `NOT_AUTHORIZED` and no file is written.
  - The mandatory gate is unchanged (refactored into `_record_problems`).
- **The `DATASETS` table** reuses the existing candidate flags, gates and feature dictionary v1:
  - **PRIMARY:** `scenario_joint_gwl_rf_eligible`.
  - **GWL_ONLY:** `sensitivity_gwl_only_eligible_NOT_AUTHORIZED`.
    - This candidate-manifest flag keeps its Step 4 name for compatibility. It now means "eligible under S4-D4".
  - **MANUAL_GE2:** `sensitivity_joint_manual_ge2_variant`. The Manual group uses stations that pass the ≥ 4 gate or the ≥ 2 same-cycle gate (sign-restricted, located). Telemetric keeps ≥ 4.
- **`_feature_row()`:**
  - computes one row;
  - refuses a row with no admissible source;
  - runs `assert_no_leakage` with that row's observation dates, and refuses any observation before the window start.
- **Observation-date tracking.** `stream_gwl(collect_values=True)` and `rain_station_features()` now carry each station-window's first and last observation dates. These feed the per-row leakage check and the sidecar.
- **Unchanged:** the feature values for PRIMARY (same formulas), the QA path and its outputs.

## 6. Commands executed and test results
```text
fp.py data/checkpoints (before / after build)                           -> 29 files; byte-identical
python -B -m offline_followup.step4_h12_dataset build                   -> exit 0; inputs_unchanged true; 233 / 1165 / 367
python -B tools/level2_dataset_report.py                                -> exit 0; problems {}
python -B -m unittest discover -s <suite> -t .  (each suite, network guard via sitecustomize on PYTHONPATH)
```
All suites were run with `.venv\Scripts\python.exe -B -m unittest discover -s <suite> -t .` under a `sitecustomize.py` socket and DNS guard on `PYTHONPATH`. The guard was tested first and blocked `example.com`. Logs are in `logs/level2/test_<suite>.log`.

| Suite | Result | Time | Notes |
|---|---|---:|---|
| offline_followup | **Ran 162, OK** | 3 s | Includes the 37 Step 4 tests: 30 earlier, plus 2 build tests updated and 7 new (5 for `_feature_row`/authorization, 2 end-to-end) |
| level1_groundwater | **Ran 590, OK** | 979 s | |
| level2_rainfall | **Ran 27, OK** | 5 s | |
| level3_evapotranspiration | **Ran 28, OK** | 9 s | |
| level4_features | **Ran 33, OK (22 skipped)** | 1 s | The skips are pre-existing and gated on `.venv_geo` |
| level4_geography | **Ran 35, OK** | 1 s | |
| level4_labels | **Ran 63, OK** | 5 s | |
| tools/tests | **Ran 128: 127 OK, 1 ERROR** | 159 s | Includes the 5 new Level 2 report tests (pass). The error is below. |
| **Total** | **1,066 run: 1,065 pass, 1 error, 22 skipped** | | |

**The one error is not caused by Level 2.**
- **Test:** `tools.tests.test_m1_audit.ParsingTests.test_legacy_retry_after_requires_modification`.
- **Error:** `FileNotFoundError` for `E:\$RECYCLE.BIN\S-1-5-21-…-1001\$RKM3CNG\level1_groundwater\src\retry_policy.py`.
- **Cause:** the Recycle Bin copy of the deleted legacy folder `E:\classification model` (`$RKM3CNG`) **no longer exists**. It is not in the bin and not restored at `E:\classification model`.
  - The Level 1 round 2 verification (2026-12-11, about 09:14–09:48) ran this suite with no errors and ran `verify_m1.py --full`. The copy therefore disappeared after that.
  - **This session did not touch the Recycle Bin.**
  - CLAUDE.md lists that copy as read-only legacy data whose restoration is the operator's decision. **The operator should find out what happened to it.** Possible copies remain on `D:\` (`D:\AquaViz_Data*`, `D:\ML_data`) and in the M1 inventory hashes.

**Checkpoints after all tests:** byte-identical to before the build (`logs/level2/checkpoints_after_tests.json`).

## 7. Blockers (training stays blocked)
1. **Step 4 independent verification (Level 1 round 2, §J.5; round 1, M-6).** Still missing. It now also covers the Level 2 builder changes.
2. **Sealed-test protocol for held-out 2025 (§J.6).** It must exist before any 2025 metric. That includes the persistence rate in §2.3.
3. **`train_baseline.py`.** It does not apply `label_posted ≤ C(T*)`. Retire it or fix it before M9 (§J.7).
4. **Class support.**
   - PRIMARY Critical has 12 rows, all in Rajasthan; the 2025 test has 2.
   - A state-majority baseline is mandatory, and no Critical recall can be generalized beyond Rajasthan.
5. **Legacy data:** the Recycle Bin copy of `E:\classification model` (`$RKM3CNG`) has disappeared since this morning (§6). The operator should check this.
6. **Operator items from Level 1 round 2, §J.1–4:**
   - the off-disk copy of `data\raw` and confirmation of the OneDrive sync;
   - the remediation handoff;
   - the group W test fixes;
   - authorizing the remediation commit.
   - The ADR-0018 remediation is still uncommitted in the working tree. This session did not touch or commit it.

## 8. Pending tasks
- The operator decides the 2025 sealed-test protocol, then the persistence rate on 2025 is computed (`--include-heldout-2025`).
- The operator decides whether a `label` alias column is wanted. Dictionary v1 calls the target `official_category`.

## 9. Next recommended action
1. A fresh session runs the Step 4 + Level 2 verification:
   - rerun `build` into a scratch `--out` and confirm the three SHA-256 values in §2.1 (the writers are deterministic);
   - rerun `tools/level2_dataset_report.py --build <scratch>`;
   - independently recompute feature values for a sample of rows per dataset.
2. Write the sealed-test protocol.

## 10. Changes requiring independent review
- Every item in §4/§5 and `tools/level2_dataset_report.py`.
- The MANUAL_GE2 Manual-station rule (≥ 4 or ≥ 2 same-cycle).
- The GWL_ONLY treatment of the rainfall columns: present only where a ≥ 90 % station exists, never zero.

## Source preservation
- No network request. Every test ran under a socket and DNS guard.
- No collector, no SQLite open, and no model or preprocessor fitted.
- Raw data, checkpoints, the Step 2 and Step 4 audit releases, `config/*`, `MILESTONES.md` and `config/project.json` are unchanged. The two status files hold the uncommitted ADR-0018 remediation, and this session left them alone.
- No file was removed.
