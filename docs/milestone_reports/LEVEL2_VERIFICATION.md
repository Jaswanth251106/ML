# Independent Verification Report — Level 2: H12 training datasets

## 1. Summary
- **Milestone ID:** Level 2 (operator roadmap "Build the training dataset"), commit `275a226`. The commit is local only; `origin/main` is still `18cd5c0`.
- **Responsible session:** a separate Claude Code verification session.
  - It did not write Level 2.
  - It did verify Level 1 earlier the same day (`LEVEL1_VERIFICATION.md`).
- **Role:** verification (ADR-0013). Read-only, except for this report and one correction to my own Level 1 report (§2).
- **Date and time:** 2026-12-11 IST (+05:30), in two passes.
  - First pass: 10:29–10:58. Checkpoint fingerprints at 10:30 and 10:50; report written 10:58.
  - Second pass: 10:59–11:15. Upstream Step 4 re-derivation (§D.5); fingerprints at 10:59 and 11:09.
  - An earlier draft of this line said "10:29–11:35" and gave the end fingerprint as "11:30". Those times were wrong; the times above come from the file timestamps.
- **Inputs:**
  - CLAUDE.md and ADR-0017;
  - `docs/handoffs/LEVEL2_DATASET.md`;
  - `git show 275a226`;
  - the built datasets in `data/processed/h12/step4_h12_20261210/`;
  - the pinned inputs (GWL export `reconciled_five_state_v1_20261209_v1`, rainfall v3 daily, Step 3 v3 eligibility, Step 4 audit release);
  - the reports.
- **Method:**
  - No number in the handoff was accepted as given.
  - The build and the report tool were re-run into a temporary folder.
  - Every test suite the commit touched (and all the others) was re-run.
  - Every feature value was recomputed with my own code, which does not import the builder.
- **Safety method:**
  - **Network:** every Python process ran under a `sitecustomize.py` guard (loaded through `PYTHONPATH`, inherited by children) that blocks and logs non-loopback connections and DNS lookups.
  - **Checkpoints:** fingerprinted (SHA-256, size, mtime of all 29 files) at the start and at the end. SQLite was never opened on them.
  - **Temporary files:** `logs/l2v_tmp/` (git-ignored), deleted at the end. C: has too little free space for scratch data.
- **Resulting status:** unchanged. This report recommends; the user authorizes.

---

## A. Verdict: **CONDITIONAL PASS**

The three datasets are exactly what the handoff says:
- the build is deterministic, and my rebuild is byte-identical;
- **every feature value of every row reproduces from the pinned inputs with independent code**: 30,005 cells, 0 mismatches;
- **the Step 4 logic upstream of the datasets also reproduces** (§D.5):
  - the station gate on all 53,191 pilot station-windows;
  - strict point-in-polygon assignment of all 22,561 usable stations;
  - all candidate station counts and eligibility flags, which select exactly 233 / 1,165 / 367 rows;
  - label and geography eligibility, identical to Step 2 v2;
- every count and EDA statistic I recomputed matches;
- leakage, cutoff, grouping and chronological rules hold on every row;
- no network request was made, no raw or checkpoint data changed, and nothing was trained.

It is not a full PASS for three reasons:
1. The EDA discloses the 2025 class counts of MANUAL_GE2 for the first time, while stating that all 2025 counts were "already published" (§E.3).
2. The legacy Recycle Bin copy of `E:\classification model` disappeared during the morning: after about 09:25, and before 10:09 IST, when Level 2's `logs/level2/test_tools.log` already shows the error. As a result, one M1 test errors and `verify_m1.py` crashes; the handoff mentions the test but not the verifier (§F.2). This is not caused by Level 2, but it is unresolved.
3. The blockers carried from Level 1 remain open (§H).

## B. Check table

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | No network calls | **PASS** | §C.1 |
| 2 | `data/raw` not modified | **PASS** (count and mtime; no per-file hash baseline exists) | §C.2 |
| 3 | `data/checkpoints` not modified (hashes) | **PASS** | §C.3 |
| 4 | Build reproducible; published hashes correct | **PASS** | §D.1 |
| 5 | Row, class, block, district and year counts match the handoff and dry run | **PASS** | §D.2 |
| 6 | Feature values correct (independent recompute) | **PASS** | §D.3 |
| 7 | No forbidden feature used | **PASS** | §E.1 |
| 8 | Leakage: every observation within 1 Apr T-2 .. C(T) = 31 Mar T-1 | **PASS** | §E.2 |
| 9 | No district in both train and test | **PASS** (no split built; grouping key verified) | §E.4 |
| 10 | Chronological rule (label available ≤ C(T*)) and persistence priors | **PASS** | §E.4 |
| 11 | 2025 test set opened only where allowed | **CONDITIONAL PASS** | §E.3 |
| 12 | Variants gated on their own approvals; never pooled | **PASS** (one Low gap) | §E.5 |
| 13 | EDA and summary numbers match their source files | **PASS** | §D.4 |
| 14 | Test suites | **PASS** (1 error each in two suites, both explained and not caused by Level 2) | §F.1 |
| 15 | Foundation verifiers | **CONDITIONAL PASS**: `verify_m0` PASS; `verify_m1` crashes (legacy copy gone) | §F.2 |
| 16 | No training or model artifacts | **PASS** | §E.6 |
| 17 | Every reported number matches its source | **PASS** (with 2 omissions) | §G |
| 18 | Upstream Step 4 logic (station gate, block assignment, candidate counts and flags, label and geography eligibility) | **PASS** | §D.5 |

**Totals:** 16 PASS, 2 CONDITIONAL PASS (#11, #15), 0 FAIL.

---

## C. Data safety

### C.1 No network (PASS)
- **Guard log:** 64 guarded processes and **0 blocked attempts**. These covered the rebuild, the report tool, all suites (including the collector-launching CLI-refusal tests), both verifiers and my recompute scripts.
- **Static check:** neither the builder nor `tools/level2_dataset_report.py` imports a network or ML library. Group Y (the whole-project network-import scan) passes.
- **Checkpoints:** byte-identical to the Level 1 state, so no request was recorded anywhere (§C.3).

### C.2 Raw data (PASS)
- **Count:** `data/raw` holds 387,342 files, the same as at Level 1.
- **Newest file:** 2026-12-10 09:52:19.
- **Changes:** 0 files modified since then.

### C.3 Checkpoints (PASS)
- **Hashes and sizes:** all 29 files are identical across:
  - my Level 1 end fingerprint (09:4x);
  - Level 2's own `logs/level2/checkpoints_before.json`, `checkpoints_after.json` and `checkpoints_after_tests.json`;
  - my fingerprints at 10:30, 10:50, 10:59 and 11:09.
- **mtime:** only `groundwater_labels.sqlite-shm` changed, and its content hash is unchanged. A read-only SQLite open by a test suite updates it (see §F.1).

---

## D. Datasets

### D.1 Reproducibility and hashes (PASS)
- **Rebuild:** `python -B -m offline_followup.step4_h12_dataset build --out <temp>` exits 0 with `inputs_unchanged: true`.
- **Result:** all 11 files of the rebuild are compared with `data/processed/h12/step4_h12_20261210/`.
  - **10 are byte-identical:** the three tables, three sidecars, three per-dataset manifests and the dictionary.
  - The top-level `manifest.json` differs only in `generated_utc`.
- **Code hash:** `offline_followup/step4_h12_dataset.py` = `b469b9fb…e3f2` = the manifest's `code_sha256`. The Level 2 files are unchanged since `275a226`.

| Dataset | SHA-256 (file = own manifest = top manifest = handoff) |
|---|---|
| PRIMARY | `b5de2986…f13a` |
| GWL_ONLY | `73de7f08…1a9f` |
| MANUAL_GE2 | `2209fc56…af7b` |
| Dictionary | `7379426a…eeee` (= Step 4 v1) |

### D.2 Counts (PASS)

| Dataset | Rows | S / SC / C / OE | Blocks / districts | Rows 2022 / 23 / 24 / 25 | Against dry run |
|---|---:|---|---|---|---|
| PRIMARY | 233 | 78 / 17 / 12 / 126 | 130 / 62 | 35 / 46 / 100 / 52 | 0 only-build, 0 only-dry, 0 label differences |
| GWL_ONLY | 1,165 | 854 / 100 / 22 / 189 | 495 / 97 | 146 / 180 / 477 / 362 | same |
| MANUAL_GE2 | 367 | 90 / 26 / 23 / 228 | 146 / 62 | 93 / 88 / 122 / 64 | same |

- No duplicate `candidate_id`.
- All values equal the handoff.

### D.3 Feature values: independent recompute (PASS)
I re-implemented the feature rules from ADR-0017 and the approved decisions, without importing project code.

| | How I computed it |
|---|---|
| Station → block | Step 4 published station manifest (`usable_for_block_matching`) |
| Gate | Step 3 v3 eligibility file (≥4 same-cycle; or, for MANUAL_GE2 Manual, ≥4 or ≥2 same-cycle), with sign class ALL_EXPECTED or MIXED_GE90 |
| Readings | Straight from the pinned export partitions: no quality flag; GGZ/HGZ only; GGZ < 0 → depth = −v; HGZ > 0; |v| ≤ 500; no zero or sentinel values |
| Seasons | Apr–May T-2, Oct–Dec T-2, March T-1 |
| Aggregation | Station medians, then the median over the block's stations |
| Rainfall | Manual Tier A days with the 08:30 period; ≥ ⌈0.9 × window days⌉; JJAS needs 90 % of June–September; wet day ≥ 2.5 mm |

| Dataset | GWL cells | RF cells | Mismatches |
|---|---:|---:|---:|
| PRIMARY | 2,796 | 1,165 | **0** |
| GWL_ONLY | 13,980 | 5,825 | **0** |
| MANUAL_GE2 | 4,404 | 1,835 | **0** |

This also confirms:
- GWL_ONLY rainfall columns are blank (never 0) where no ≥ 90 % station exists;
- MANUAL_GE2 uses the ≥ 2 rule only for Manual, while Telemetric keeps ≥ 4.

### D.4 EDA and summary (PASS)
- **Report tool re-run** into the temporary folder:
  - `reports/level2_summary.json` and all 12 PNGs are byte-identical;
  - `reports/level2_eda.md` differs only in image paths, because of my figure folder.
- **Independent recompute from the tables** (2022–2024 rows: 181 / 803 / 303):
  - missing % per feature: 48 cells, 0 differences;
  - per-class medians with counts: 192 cells, 0 differences;
  - pairwise Pearson r: 768 cells, 0 differences above rounding.
- **Handoff statements, all reproduced:**
  - 35.4 / 44.2 / 85.1 % missing (PRIMARY);
  - 77.5 % rainfall missing (GWL_ONLY);
  - 18.726 m vs 8.920 m pre-monsoon depth (OE vs Safe);
  - −0.149 m vs +2.107 m telemetric fluctuation;
  - all PRIMARY Critical (12) and Over-Exploited (126) rows in Rajasthan;
  - GWL_ONLY Odisha 430 development rows, of which 419 Safe and 11 SC.
- **Persistence:** 0 development rows have a prior. Every 2025 row has one (52/52, 362/362, 64/64), with prior years mostly 2023.

### D.5 Upstream Step 4 logic: independent re-derivation (PASS)
§D.3 took three inputs as given: the station-to-block assignment, the Step 3 v3 gate, and the candidate flags that select rows. Each was then re-derived independently, without importing project code (except shapely from `.venv_geo` for geometry).

1. **Station gate.** I rebuilt the Step 3 v3 eligibility file from the pinned GWL export for the three pilot states:
   - admissible readings: no quality flag; GGZ/HGZ; finite; not a sentinel; |v| ≤ 500; v ≠ 0;
   - sign class: share of empirical-sign readings over the station's whole history (ALL_EXPECTED, or MIXED_GE90 at ≥ 90 %);
   - per window: n_readings, n_days, Apr–May T-2 and Oct–Dec T-2 presence, first pre-monsoon day before last post-monsoon day, ≥ 4 (primary) and ≥ 2 (Manual variant).

   **Result:** 53,191 station-windows in the file and 53,191 in mine. 0 extra, 0 missing, **0 differences** in any of the 8 columns.
2. **Station-to-block assignment (S4-D2, strict point in the 2017 block polygon).**
   - **Method:** shapely `contains` with an STRtree over the 1,361 BM_BLOCK_2017 polygons, using the original coordinates. No coordinate correction is applied in the primary set (`correction_applied_in_primary` is False for all rows).
   - **Assigned stations:** all **22,561** (21,738 GWL and 823 rainfall) lie inside **exactly** their recorded block, in their filed state.
   - **Refused stations:** all **440** are correctly excluded:
     - 369 have invalid coordinates (zero-zero, out of range, lat = lon) and fall in no block;
     - 58 (outside the pilot states, near a boundary, or a proposed swap) fall in no block of any pilot state;
     - 13 quarantined stations (cross-state relocation or evidence conflict) fall in another pilot state.
3. **Candidate counts and flags.** From the verified gate (1), the verified assignment (2) and my own rainfall day counts (v3 daily: Manual, tier consistent with `primary_eligible`, 08:30 period, mm ≥ 0), I recomputed for all **2,183** geography-eligible candidates:
   - all 15 station-count columns (GWL located / gated / sign-restricted / ≥ 2; rainfall located / Tier A / Tier A ≥ 80, 90, 95 %; Tier A+B ≥ 80, 90, 95 %);
   - 7 flags: `scenario_gwl_eligible`, `scenario_rf_eligible`, `scenario_joint_gwl_rf_eligible`, the GWL-only selector, the ≥ 2 Manual selector, `sensitivity_joint_rf80` and `sensitivity_joint_rf95`.

   **Result:** 0 differences. No selector flag is set on a non-geography-eligible row. The three selectors give exactly **233 / 1,165 / 367**.
4. **Label and geography eligibility.**
   - The 3,757 candidates are exactly the Step 2 v2 pilot BLOCK rows for 2022–2025 (same `source_record_id` set).
   - Category and `earliest_verified_availability` are equal on all 3,757.
   - `geography_eligible` (2,183) is exactly the Step 2 `training_eligibility = YES` set. My rule (YES, four-class, LGD_BLOCK identity, polygon present) gives the same 2,183.
   - The 1,460 rows that are label-valid in Step 4 but `NO` in Step 2 all carry the Step 2 reason `BOUNDARY_NOT_VINTAGE_VERIFIED`, and Step 4 refuses them for geography. The outcome is identical.
   - **Not re-derived here:** the correctness of the Step 2 labels themselves against the official PDFs. That has its own independent verification (`AQUAVIZ_STEP2_INDEPENDENT_VERIFICATION.md`).

**Conclusion:** the chain from the pinned inputs (GWL export, rainfall v3 daily, Step 2 v2 labels, BM 2017 polygons) to the three Level 2 tables is independently reproduced end to end, with 0 differences at every stage.

---

## E. Leakage, splits and the 2025 test set

### E.1 Forbidden features (PASS)
- **Design predictors** in every manifest: only the 16 dictionary FEATURE columns (12 GWL columns for GWL_ONLY). My regex for `official_|stage|extraction|resource|recharge|category|label|future_` matches none of them.
- **Other columns:** the target `official_category`, `label_publication_date`, `baseline_persistence_prior_*` and `fit_eligible_*` are in the table as ID/target/audit/baseline columns. They are absent from `design_predictors`.
- **The guard** (prefix or substring) refuses them if anyone lists them as predictors; round 1 probed this with 12 names.
- **Note for M9:** the training code must read `design_predictors` from each manifest, never "all numeric columns". `baseline_persistence_prior_year` and the `fit_eligible_*` flags are numeric-looking.

### E.2 Leakage dates (PASS)
For all 1,765 rows I checked:
- the sidecar IDs equal the table IDs;
- `feature_window_start` = 1 Apr T-2 and `prediction_cutoff` = 31 Mar T-1 (my arithmetic);
- 0 observation dates before the start or after the cutoff;
- an observation date is present exactly where its feature values are (0 inconsistencies).

The dates are builder output. They are confirmed independently by §D.3: values that reproduce exactly from readings filtered to the window can only come from that window.

Probes on synthetic rows:
- `_feature_row` refuses an observation after C(T) (`ValueError … after cutoff`);
- it refuses one before the window start;
- it refuses a row with no source.

### E.3 2025 test set (CONDITIONAL PASS)
- **No 2025 statistic is computed from labels.** Medians, correlations, missing % and persistence use 2022–2024 only (`statistics_target_years: [2022, 2023, 2024]`). `--include-heldout-2025` was not used. My dev-only recompute matches every published value.
- **The 2025 persistence score was not computed** (`…_NOT_COMPUTED`).
- **2025 labels are read** by `verify_dataset` (label equality against the dry run, leakage checks) and for the class-count tables. That is data integrity, not scoring.
- **Defect E3-1 (Medium): new disclosure of 2025 counts.**
  - The tool docstring (lines 12–15) and the EDA text say that 2025 class counts are "already published in the Step 4 audit".
  - That is true for PRIMARY (= Step 4 `joint_gwl_rf_eligible`) and GWL_ONLY (= `gwl_eligible`).
  - It is **false for MANUAL_GE2**. Its 2025 counts (Rajasthan OE 40 / C 4 / SC 5; MP S 14 / SC 1) appear nowhere in the Step 4 audit. Level 2 disclosed them first.
  - No sealed-test protocol exists that would allow or forbid this.
  - **Fix:**
    1. correct the docstring and EDA wording;
    2. the operator records in the sealed-test protocol whether 2025 class counts are allowed, and acknowledges this disclosure.
    3. Optionally, have the tool print 2025 counts only for datasets whose counts were already published, unless a flag is given.

### E.4 Grouping and chronological rules (PASS)
- **No split** was built, and no split, fold, metric, prediction or model file was created after 09:48.
- **Grouping key** (`district_lgd_code`, declared `group_column` in every manifest):
  - never blank;
  - every block maps to exactly one district in every dataset.
  - So a district-grouped split cannot put one block in both train and test.
- **Chronological fit rows for held-out 2025:** PRIMARY 81, GWL_ONLY 326, MANUAL_GE2 181.
  - All have `earliest_verified_availability` ≤ 2024-03-31 and target year < 2025: **0 violations**.
  - Held-out 2023 and 2024 have 0 fit rows.
- **Persistence priors:** for all 478 rows that have one, the prior year < target, the prior label's availability ≤ C(T) (looked up in the Step 4 candidate manifest), and the prior category equals that label. 0 violations.
- **Omission (Low):** the handoff calls 2022–2024 the "development years" (PRIMARY 181 rows). It does not say that only 81 of those rows may be used to fit the chronological 2025 test, because the 100 rows from 2024 were posted after C(2025). Any M9 plan must use the `fit_eligible_when_heldout_2025` flag, not the year.

### E.5 Variant gating and separation (PASS; one Low gap)
- **Live decisions:** both variants are authorized (`authorized_variants` returns `[]` for each).
- **Refused:**
  - S4-D4 PENDING;
  - lowercase "approved";
  - wrong option;
  - blank approver;
  - garbage or None `approved_on`;
  - a missing record.
- **Accepted (Low, carried over as round 1 L-1):** an offset-less date (`2026-12-10`) or a future one (`2099-…`).
  - **Fix:** require a timezone offset, and `approved_on` no later than now.
- **Separation:**
  - each dataset has its own folder, manifest and sidecar;
  - `never_pool_with` names the other two;
  - the top manifest says `"pooling": "FORBIDDEN"`.

### E.6 No training (PASS)
- `config/m9_training_approval.json` does not exist.
- No model artifact, metrics or predictions file exists.
- Neither Level 2 module imports scikit-learn, XGBoost, LightGBM or Torch.

---

## F. Tests and verifiers

### F.1 Test suites (PASS)
Each suite was run with `.venv\Scripts\python.exe -B -m unittest discover -s <suite> -t . -v` under the guard.

| Suite | Result | Handoff |
|---|---|---|
| offline_followup | Ran 162, OK (includes the 9 new or changed Step 4 tests) | 162 OK |
| level2_rainfall | 27 OK | same |
| level3_evapotranspiration | 28 OK | same |
| level4_features | 33 OK (22 skipped) | same |
| level4_geography | 35 OK | same |
| level4_labels | 63 OK | same |
| offline_preparation | 22 OK | not listed |
| tools/tests | Ran 128: 127 OK, **1 ERROR** (the 5 new report tests pass) | same |
| level1_groundwater | Ran 590: **1 ERROR**, in `tearDownModule` of `test_x_m3_full_pipeline` | 590 OK |

- **tools/tests error:** `test_m1_audit…test_legacy_retry_after_requires_modification`, `FileNotFoundError` on `E:\$RECYCLE.BIN\…\$RKM3CNG\…\retry_policy.py`. This is the error the handoff reports (§F.2).
- **level1_groundwater error, caused by my session, not by Level 2:**
  - The M3 data guard saw `data/checkpoints/groundwater_labels.sqlite-shm` change.
  - I was running other suites in parallel; `level4_labels` opens that database read-only, which updates the `-shm` timestamp.
  - Re-run alone, `python -B -m unittest level1_groundwater.tests.test_x_m3_full_pipeline` exits 0.
  - The `-shm` content hash is unchanged.
  - Lesson for later verifiers: run `level1_groundwater` alone.

### F.2 Foundation verifiers (CONDITIONAL PASS)
- `tools\verify_m0.py`: exit 0, 19 of 19 PASS.
- `tools\verify_m1.py`: **crashes** (traceback, exit 1) with `FileNotFoundError` on `E:\$RECYCLE.BIN\S-1-5-21-…-1001\$RKM3CNG\data\checkpoints\groundwater_checkpoint.sqlite`.
- **What I found** (read-only listing):
  - `$RKM3CNG` and its `$IKM3CNG` metadata are gone from the Recycle Bin;
  - `E:\classification model` does not exist.
  - At about 09:25 IST my Level 1 run of `verify_m1 --full` reported `missing_roots=[]`. Level 2's `test_tools.log` (10:09:51) already has the error. So the copy disappeared between about 09:25 and 10:09.
  - I cannot determine who removed it.
- **Level 2's role:** none. Level 2 code does not touch the Recycle Bin. The handoff reports the test error and asks the operator to investigate, but it does **not** mention that `verify_m1.py` itself crashes.
- **Fixes:**
  1. **Operator:** establish what happened to `$RKM3CNG`. CLAUDE.md lists it as protected legacy data ("never delete previous AquaViz data").
  2. Record the outcome by ADR.
  3. Make `verify_m1.py` report FAIL with the missing path instead of crashing (round 1 asked for this too).
  4. Re-baseline the M1 tests only after the operator's decision.

---

## G. Reported numbers against their sources (PASS, 2 omissions)
- **Matched exactly:** every number in the handoff that I re-derived matches its source:
  - dataset hashes, rows, classes, blocks/districts, years;
  - dry-run equality;
  - all 1,765 rows passing leakage;
  - missing %, medians, correlations;
  - persistence coverage;
  - test counts;
  - the 29-file checkpoint equality;
  - the file hashes `4c88de3f…a571`, `0876f49d…6840`, `791fedd6…cab`, `09e82b2a…280a`, `b469b9fb…e3f2`, `1f66ccb8…9df9` and `b4066469…1a45`.
- **Omissions:**
  1. the `verify_m1.py` crash (§F.2);
  2. the 81-row chronological fit limit (§E.4).
- **Wording:** "already published" for the 2025 class counts is wrong for MANUAL_GE2 (§E.3).

## H. Blockers carried forward (not Level 2 defects, still open)
From Level 1 round 2, §J:
1. no off-disk copy of `data\raw`, and OneDrive cloud sync unconfirmed;
2. no remediation handoff (`LEVEL1_REMEDIATION.md`);
3. group W test weakness;
4. the ADR-0018 remediation still uncommitted, with 16 changed or untracked paths in the working tree;
5. **Step 4 verification: now largely covered by this report.**
   - §D.5 re-derives the Step 4 gate, station assignment, candidate counts and flags, and label/geography eligibility.
   - §D.3 covers the feature values.
   - Not covered: the Step 4 QA-only outputs that feed no dataset row (coordinate-correction proposals, rainfall state-assignment corrections, the coverage audit). Their correctness changes no row of the three datasets.
   - **Recommendation:** the user may accept §D.3 + §D.5 as the Step 4 verification for the dataset path, or ask for a separate review of those QA-only outputs;
6. no sealed-test protocol for 2025;
7. `train_baseline.py` lacks the `label_posted ≤ C(T*)` rule.

Class support remains thin:
- PRIMARY has 12 Critical rows, all in Rajasthan, of which 2 are in 2025;
- the chronological 2025 fit set is 81 rows.

## H2. Concurrent activity observed (outside Level 2; for the user)
- **What I saw:** at 11:01–11:04 IST, while this verification was running, another session created **`.venv_ml/`** inside the project. It contains scikit-learn 1.10.0, pandas 3.1.2, numpy, scipy, matplotlib, joblib and others.
- **Same session:** it added `/.venv_ml/` to `.gitignore`, with the comment "isolated ML training environment … Level 3, operator-approved 2026-12-11". At 11:11 two `verify_m0.py` processes from it were running.
- **Training has since run** (seen in a final file scan after 11:15):
  - `config/m9_training_approval.json` was written at 11:06:05. It records "Jaswanth (operator)", scope "Level 3 baselines and first models, 5-fold district-grouped CV on 2022–2024", and a `sealed_test` rule: "Rows with target_year 2025 must not be read by any training or evaluation code in Level 3".
  - The out-of-fold predictions (`data/processed/h12_level3/oof_predictions_*.csv`, 11:10–11:11) contain only 2022–2024 rows: 181 / 803 / 303, the Level 2 development counts.
  - `reports/level3_*.md`, `reports/level3_metrics.csv` and 18 confusion-matrix PNGs exist.
  - There is no Level 3 handoff and no commit yet. Checkpoints were still byte-identical at 11:09.
- **The 2025 rule:** the recorded `sealed_test` rule partly answers this report's §I item 1 for Level 3. It does not settle whether 2025 class counts may be shown (E3-1). **None of the Level 3 work is verified by this report.**
- **Network:** installing these packages normally means downloading them, a network action by that session. Level 2 itself made none (§C.1).
- **Scope:** this report's "no training / no network" findings apply to Level 2 (commit `275a226`) and to the tree as inspected up to 10:59. It does not cover the Level 3 session.
- **For the user:**
  - Confirm that the recorded Level 3 approval is yours.
  - Have Level 3 independently verified before relying on its metrics. The checks should include:
    - that no code path reads 2025 rows;
    - that predictors come only from `design_predictors`;
    - that the district-grouped folds share no district.
  - The Level 3 results describe themselves as spatial evaluation only, not chronological.
  - Under CLAUDE.md single-writer rules, the Level 3 session and any other session must not edit the same files at the same time.

## I. Exact fixes needed
**Before any training (M9):**
1. **Operator:** sealed-test protocol for held-out 2025. It should state whether class counts may be shown, and acknowledge the MANUAL_GE2 2025 counts already disclosed (E3-1).
2. **Implementation:** correct the "already published" statements in `tools/level2_dataset_report.py` (lines 12–15) and `reports/level2_eda.md` (E3-1).
3. **Implementation:** M9 code must select predictors from each manifest's `design_predictors`, and fit rows by `fit_eligible_when_heldout_<T*>` (E.1, E.4).
4. **Operator:** investigate the missing `$RKM3CNG`. **Implementation:** make `verify_m1.py` fail gracefully (F.2).
5. Level 1 §J items 1–4. The user decides whether §D.3 + §D.5 serve as the Step 4 verification (H item 5).
6. **User:** confirm the authorization of the concurrent Level 3 work (H2).

**Low:**
7. Require an offset and a non-future `approved_on` in `_record_problems` (E.5).
8. Add the `verify_m1` crash and the 81-row fit limit to the handoff (G).

**This report does not authorize training.**

---

## 2. Files created
| Path | Purpose |
|---|---|
| `docs/milestone_reports/LEVEL2_VERIFICATION.md` | This report |

## 3. Files modified
| Path | Change |
|---|---|
| `docs/milestone_reports/LEVEL1_VERIFICATION.md` | My own Level 1 report. I corrected its session time (it wrongly said 09:14–10:45; the real end was about 09:48) and added a concurrency note: the Level 2 session edited files 09:59–10:27, after that report's checks. |

The `groundwater_labels.sqlite-shm` timestamp was touched by a read-only open; its content is unchanged.

## 4. Files removed
Only my temporary `logs/l2v_tmp/` (rebuild and report re-run outputs).

## 5. Commands executed (key; all under the network guard)
```text
fp.py data/checkpoints (start / end) vs logs/level2/checkpoints_*.json      -> 29 files identical (hash, size)
python -B -m offline_followup.step4_h12_dataset build --out <temp>          -> exit 0; 10/11 identical, 1 timestamp-only
python -B tools/level2_dataset_report.py --out-md/--fig-dir/--summary <temp> -> exit 0; summary + 12 PNG identical
l2_counts.py / l2_leak.py / l2_gwl_recompute.py / l2_rf_recompute.py / l2_eda.py (own code) -> 0 mismatches
gate and _feature_row probes (synthetic, in memory)                           -> refusals as tabled in E.5/E.2
unittest discover (9 suites) + test_x_m3_full_pipeline alone                  -> see F.1
tools\verify_m0.py -> exit 0 (19/19); tools\verify_m1.py -> exit 1 (traceback, $RKM3CNG missing)
Recycle Bin: read-only listing (no restore, no change)
--- second pass (upstream, own code) ---
l2u_gate.py   (Step 3 v3 gate re-derived from the export)            -> 53,191 / 53,191 windows, 0 differences
l2u_pip.py    (.venv_geo shapely, strict point-in-polygon)            -> 22,561 / 22,561 assigned match; 440 refusals consistent
l2u_flags.py  (15 count columns, 7 flags, 2,183 candidates)           -> 0 differences; selectors 233 / 1,165 / 367
Step 2 v2 comparison (ids, category, availability, eligibility)       -> identical outcome (3,757 rows)
fp.py data/checkpoints (10:59 / 11:09)                                -> identical (hash, size, mtime)
```

## 6. Tests performed and actual results
See §F.1. Nothing was skipped.

## 7. Blockers
§I items 1–6.

## 8. Pending tasks
- User decision on this report, including whether §D.3 + §D.5 count as the Step 4 verification.
- Sealed-test protocol.
- `$RKM3CNG` investigation.
- Confirmation of the concurrent Level 3 work (H2).

## 9. Next recommended action
1. Confirm the Level 3 approval, and commission an independent Level 3 verification (H2).
2. Investigate `$RKM3CNG`.
3. Write the sealed-test protocol.
4. Fix E3-1.
5. Close Level 1 §J.
6. Before any 2025 evaluation: a written, pre-registered protocol for the single sealed-2025 test.

## 10. Changes requiring independent review
None. This is a verification report.
