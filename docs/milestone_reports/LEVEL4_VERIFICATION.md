# Verification Report — Level 4: Improve and validate

## 1. Summary
- **Milestone:** Level 4, "Improve and validate". It spans three commits:
  - `708a366`: selection rule;
  - `ebf96af`: nested CV, selection and code;
  - `c8dffe9`: the single 2025 scoring, the report and the handoff.
- **Handoff verified:** `docs/handoffs/LEVEL4_IMPROVE_VALIDATE.md`.
- **Session:** an independent Claude Code verification session.
  - It did not write the Level 4 work.
  - It worked read-only on the project.
  - It wrote this report, plus an erratum to its own `LEVEL3_VERIFICATION.md` (§6).
  - Scratch outputs went to `logs/l4v_tmp/` (git-ignored) and were deleted afterwards.
- **Role:** verification.
- **Date and time:** 2026-12-11, 12:40–13:31 IST (+05:30), taken from the system clock.
- **Result: CONDITIONAL PASS.**

| Result | Count | Checks |
|---|---:|---|
| PASS | 15 | |
| CONDITIONAL | 3 | #2 verifiers, #14 claim accuracy, #16 robustness of the one-shot guard |
| FAIL | 0 | |

- **Everything that produces a number reproduces exactly:**
  - all 45 nested-CV result files;
  - the selection;
  - `explain.json`;
  - the report, the CV summary and all 23 figures.
- **Every 2025 score recomputes** from the saved predictions.
- **The protocol order is confirmed by commit and file times:** the rule, then the CV, then the committed selection, then one scoring.
- **What remains:**
  - the known `.venv_ml` failure of `verify_m0`;
  - one wrong sentence in the conclusion, plus small inaccuracies in the handoff;
  - a guard against a second 2025 scoring that depends on an uncommitted marker file and does not pin the code.
- This report does not mark Level 4 COMPLETED.

## 2. Method
- I read `CLAUDE.md`, ADR-0017, the handoff, the three commits, `reports/level4_selection_rule.md`, `h12_level4.py`, `h12_level4_report.py` and the Level 4 tests.
- Every run except one used the network guard (`sitecustomize.py` through `PYTHONPATH`).
  - The one exception was a first CV launch that I started with `-I`. That flag ignores `PYTHONPATH`, so the guard did not load. I stopped that run within seconds, deleted its output and restarted it guarded.
- **The 2025 rows: I did not re-run `test` and did not refit any model on 2025.** As the protocol allows, I recomputed the 2025 scores from the saved prediction files.
  - I compared those files' IDs, labels and priors with the Level 2 tables.
  - I re-ran the final hyperparameter search on the fit rows only. No 2025 row is involved in that search.
- **Scripts** (in the scratchpad):
  - `l4_cv_rerun.py`: runs `cmd_cv` with `CVDIR` redirected to scratch;
  - `l4_select.py`: my own implementation of rule §3, from the confusion matrices;
  - `l4_test_check.py`;
  - `l4_explain_report.py`: `explain` and `report` redirected to scratch;
  - `l4_cv_compare.py`.

## 3. Checks

| # | Check | Result |
|---|---|---|
| 1 | Re-run of the listed commands (`cv`, `select`, `explain`, `report`) reproduces the outputs | **PASS** |
| 2 | Touched test suites and verifiers | **CONDITIONAL** |
| 3 | No network calls | **PASS** |
| 4 | `data/raw` unmodified | **PASS** |
| 5 | `data/checkpoints` unmodified (hashes) | **PASS** |
| 6 | No forbidden feature as a predictor | **PASS** |
| 7 | No district in both train and test (outer and inner) | **PASS** |
| 8 | 2025 opened only where allowed, and only once | **PASS** |
| 9 | Timeline: rule, then CV, then committed selection, then one scoring | **PASS** |
| 10 | Selection rule applied literally | **PASS** |
| 11 | Oversampling, ordinal wrapper and preprocessing inside the fit only | **PASS** |
| 12 | 2025 scores and baselines recomputed | **PASS** |
| 13 | Explainability numbers | **PASS** |
| 14 | Every number and claim in the handoff, results and conclusion matches its source | **CONDITIONAL** |
| 15 | Required metrics; no R²; chronological evaluation present | **PASS** |
| 16 | Robustness of the one-shot guard | **CONDITIONAL** |
| 17 | Level 3 errata (E13-1 to E13-4) and the Level 3 seal wording fixed; Level 3 outputs unchanged | **PASS** |
| 18 | File hashes stated in the handoff | **PASS** |

### #1 Re-run and reproducibility: PASS
- **`cv`:** re-run in full into `logs/l4v_tmp/cv`, 12:41:54–13:29:05 (47 min), exit 0.
  - **All 45 files are identical to `logs/level4/cv/`**, apart from the `seconds` timing field: 3 baseline files and 42 candidate results.
- **`select`:** my independent rule implementation, run on both the original and the re-run CV files, gives the same choices as `reports/level4_selection.json`. Every candidate's M, pooled Critical hits and eligibility agree, with 0 problems.
- **`explain` and `report`:** these outputs are byte-identical:

  | File | SHA-256 |
  |---|---|
  | `explain.json` | `6fb99be8…6ee1` |
  | `level4_results.md` | `3282ecef…c6d2` |
  | `level4_cv_summary.json` | `7d3753c9…c597` |

  - All 23 PNGs are byte-identical (`cmp`).
- **`test`:** not re-run, by design (#8, #12).

### #2 Test suites and verifiers: CONDITIONAL
| Suite | Result |
|---|---|
| `model3_classification/tests` (.venv_ml) | Ran 26, **OK** |
| `model3_classification/tests` (.venv) | Ran 26, OK (15 skipped: need scikit-learn) |
| `offline_followup/tests` | Ran 162, **OK** |
| `offline_preparation` | Ran 22, **OK** |
| `tools/verify_m0.py` | **FAIL**: the same 2 `.venv_ml` checks as Level 3 (343 files; one non-UTF-8 joblib test file) |

- The Level 4 tests mock `_git`, `unseal_problems` and `read_sealed_rows`. They cannot reach the real 2025 path: the hash of `logs/level4/test_scored.json` was unchanged after the runs.
- `verify_m0` and the `$RKM3CNG` M1 error are unchanged since Level 3. The handoff discloses them and did not re-run them.

### #3 Network: PASS
- The guard loaded in 24 processes (CV re-run, checks, explain and report, test suites) and logged **0 blocked attempts**.
- **No new package:** imbalanced-learn was not installed, and oversampling is implemented in project code.
- `h12_level4*.py` imports no network module. Its only subprocess call is `git`.

### #4 `data/raw`: PASS
- 387,342 files. The newest mtime is 2026-12-10 09:52:19, unchanged since Level 1.

### #5 `data/checkpoints`: PASS
- I fingerprinted all 29 files at 12:41 and again at 13:29.
- Both are **identical to the end of the Level 3 verification** (SHA-256, size and mtime_ns).

### #6 Forbidden features: PASS
- Every model gets only the manifest's `design_predictors`: 12 `gwl_*` columns, or 16 `gwl_*` and `rf_*` columns.
- The re-run with exactly these columns reproduces every result (#1).
- **Columns used only outside the predictors:**
  - `fit_eligible_when_heldout_2025` is added to `KEEP_COLS` only to choose the fit rows;
  - `baseline_persistence_prior_category` feeds only the persistence baseline.
- The state-proxy classifier predicts the state, not the class. It is diagnostic only.

### #7 District overlap: PASS
- **Outer folds:** the Level 3 folds via `make_folds`, which raises on any overlap. The re-run reproduces all fold assignments (`fold_of`).
- **Inner folds:** `inner_cv` uses `grouped_folds` with `check_no_group_overlap`, and raises on overlap. No run raised.
- **2025 test:** the fit rows are target years 2022–2023, and the test rows are 2025. This is a chronological split; a district may appear in both by design (see #15).

### #8 2025 opened only where allowed: PASS
- **Before `test`:** every Level 4 step loads data through `L3.load_dataset`, which skips 2025 records on `target_year`, and calls `assert_unsealed`. That covers `cv`, `explain` and `baselines_cv`.
- **Only `cmd_test` calls `read_sealed_rows`,** and only after `unseal_problems()` returns no problems. A test confirms that it reads nothing when refused.
- **One scoring:** a single marker.
  - `test_scored.json` has status DONE, started 12:34:06 and finished 12:34:41 IST, with head `ebf96af` and `selection_sha256` `79df1214…8e38`. That equals the committed `reports/level4_selection.json`.
  - The three prediction files are dated 12:34:06, 12:34:34 and 12:34:41, consistent with one run.
- **My own access:** I read the 2025 rows' IDs, labels and priors only to check the saved prediction files. I did not fit, select or tune anything on them.

### #9 Timeline: PASS
| Time | Event |
|---|---|
| 11:44:47 | Rule commit `708a366`. The rule file is unchanged since (`git diff`: none). |
| 11:48:36 | First CV file (`PRIMARY__baselines.json`). |
| 12:30:58 | Last CV file. **All 42 candidate files carry `code_sha256` `e414356a…96c6`**, which is the committed `h12_level4.py`. |
| 12:33:14 | `explain.json`. |
| 12:34:00 | Selection and code commit `ebf96af`. |
| 12:34:06 | Marker STARTED. |
| 12:34:41 | Marker DONE. |
| 12:36:48 | `c8dffe9`: results and handoff. It does not touch `h12_level4.py`, the rule or the selection. |

### #10 Selection rule: PASS
My recomputation, from the per-fold confusion matrices, of M, the gain over persistence, the pooled Critical true positives and eligibility:

| Dataset | Persistence (dev) | Eligible candidates | Chosen |
|---|---:|---|---|
| GWL_ONLY | 0.2134 (= majority) | none: 0 Critical true positives everywhere | **NO_MODEL_SELECTED** |
| PRIMARY | 0.1818 | 4, all ordinal | **`random_forest\|oversample\|ordinal`**: M 0.4045 ± 0.0682, 1/10 Critical |
| MANUAL_GE2 | 0.2034 | 5, all ordinal | **`hist_gradient_boosting\|none\|ordinal`**: M 0.4028 ± 0.0365, 1/19 Critical |

- Higher-ranked candidates were excluded by rule (b) alone, with 0 Critical hits: PRIMARY's best was 0.4336 and MANUAL_GE2's 0.4247.
- This is the rule applied as written. The conclusion's §3 discloses this weakness.

### #11 Fitting inside the training data: PASS
- **`RandomOverSampleClassifier`** resamples only the `y` passed to `fit`, and `predict` and `predict_proba` never resample.
  - Inside `RandomizedSearchCV`, it is cloned and fitted on the inner training split only, so the validation folds are untouched (tested).
- **`OrdinalClassifier`:** its probabilities are made monotone (`minimum.accumulate`), and a constant threshold is handled.
- **Imputer:** inside the pipeline.
- **Final 2025 model:** tuned on the fit rows only. My re-run of the search on the fit rows reproduces `best_params` and `inner_best_f1_macro` exactly for PRIMARY and MANUAL_GE2.

### #12 2025 scores: PASS
- **Prediction files:** they contain exactly the 2025 rows of each Level 2 table (362, 52 and 64), with identical IDs, state, block, district, label and prior.
- **Fit rows:** 326, 81 and 181. All satisfy year < 2025 and `earliest_verified_availability` ≤ 2024-03-31, and the class counts equal the JSON.
- **Baselines:** recomputed from the fit rows (fit majority; state-majority MP → Safe, Odisha → Safe, Rajasthan → Over-Exploited; persistence = prior, present on every 2025 row). The predictions are identical.
- **Every overall and per-state value in `level4_test2025.json` matches my recompute (0 problems):** macro-F1, balanced accuracy, per-class precision, recall and support, Critical and Over-Exploited recall, and the confusion matrices.

| Dataset | Majority | State-majority | Persistence | Model | Critical (persistence / model) |
|---|---|---|---|---|---|
| GWL_ONLY | 0.2052 / 0.2500 | 0.4134 / 0.4365 | 0.8674 / 0.8575 | — | 5/8 / — |
| PRIMARY | 0.1867 / 0.2500 | 0.4693 / 0.5000 | 0.8250 / 0.8250 | 0.2981 / 0.2700 | 1/2 / 0/2 |
| MANUAL_GE2 | 0.1923 / 0.2500 | 0.4661 / 0.5000 | 0.8607 / 0.8542 | 0.5583 / 0.5667 | 3/4 / 1/4 |

Cells are macro-F1 / balanced accuracy.

### #13 Explainability: PASS
- `explain.json` reproduces byte-for-byte.
- **State predicted from the features:** balanced accuracy 0.697, 0.633 and 0.745.
- **Agreement with state-majority:** 84.9 %, 60.2 % and 82.2 %.
- **Top importances:**
  - GWL_ONLY: `gwl_manual_pre_monsoon_depth_m`, +0.0552, 5/5 folds;
  - PRIMARY: `rf_wet_day_fraction`, +0.0834;
  - MANUAL_GE2: `gwl_manual_n_stations`, +0.0994.
- **Within-state:** Madhya Pradesh GWL_ONLY +0.0849 (4/5), and Rajasthan negative in all three datasets.
- All of these match the conclusion.

### #14 Accuracy of the written claims: CONDITIONAL
**Confirmed:**
- every number in handoff §2.1–2.3;
- the conclusion's §1–§6 figures:
  - MANUAL_GE2: +0.3660 over majority, +0.0922 over state-majority, −0.3024 below persistence; balanced accuracy +0.0667 and −0.2875; Rajasthan 0.4407 / 0.2996 / 0.8056;
  - PRIMARY: −0.1712, −0.5269, +0.1114, balanced accuracy +0.0200; 10/31 Over-Exploited predicted Critical; 6/14 Safe; fit 81 rows with 4 Critical;
  - the binary table (0.799 / 0.726 / 0.713; 0.965 / 0.774 / 0.774; 0.923 / 0.826 / 0.829);
  - "prior mostly the 2023 assessment" (2023 for 360/362, 51/52 and 63/64 rows).

**Errors:**

| ID | Where | What is written | What the data show |
|---|---|---|---|
| E14-1 | `reports/level4_conclusion.md` §1; embedded in `level4_results.md` | Persistence's "only errors are adjacent-class moves between Semi-Critical, Critical and Over-Exploited, and a few Semi-Critical → Safe changes" | **False for GWL_ONLY.** One Semi-Critical row is predicted **Over-Exploited**, a two-class jump. The GWL_ONLY persistence Semi-Critical row is 4 / 33 / 3 / 1. |
| E14-2 | Handoff §1 | Time "about 11:40–12:50 IST" | The handoff file and commit `c8dffe9` are dated 12:36:48, so the stated end is later than the handoff. This repeats Level 3's E13-4. |
| E14-3 | Handoff timeline | Nested CV "11:52–12:30" | The first CV file is 11:48:36. It is still after the rule commit, so this does not affect the protocol. |
| E14-4 | Handoff §4 | Lists `reports/level3_summary.json` as modified | Git shows it unchanged between `7399280` and `c8dffe9`. It was likely regenerated byte-identically. |

**Low:**
- Handoff §2.2 says persistence is best "by 0.30–0.53 macro-F1". That is its margin over the selected models (0.3024 and 0.5269). Its margin over the next-best method in each dataset is 0.30–0.45.
- The conclusion's §4 says ordinal "ranks first in GWL_ONLY and MANUAL_GE2". It also ranks first in PRIMARY (`random_forest|balanced|ordinal`, 0.4336).

### #15 Required metrics: PASS
- **Reported:** macro-F1, balanced accuracy, per-class precision and recall, Critical and Over-Exploited recall, confusion matrices, per state, district-grouped development CV, and **a chronological test:** fit on target years ≤ 2023 with labels available by C(2025), test on 2025.
- **No R²:** none in the code or reports.
- **Scope:** no nationwide or operational claim. The small-sample caveats (2 and 4 Critical test rows) are stated.

### #16 One-shot guard: CONDITIONAL
The guard worked: there was one scoring, and the protocol order is confirmed (#8, #9). It has two weaknesses for future use:

| ID | Weakness |
|---|---|
| G16-1 | **The "already scored" check rests only on `logs/level4/test_scored.json`.** That file is git-ignored and uncommitted. If it is deleted, a second scoring becomes possible, even though `reports/level4_test2025.json` is committed. |
| G16-2 | **`unseal_problems` checks the rule and the selection against `HEAD`, but not `h12_level4.py` itself,** and the marker does not record the code hash. I confirmed after the fact that the code is unchanged (the CV files' `code_sha256` equals the committed file, and `c8dffe9` does not touch it). The guard itself would not have caught an uncommitted code edit at test time. |

The handoff's "second-scoring attempt blocked by the permission system" cannot be verified from files. Nothing in the files shows a second scoring.

### #17 Level 3 follow-ups: PASS
- **E13-1 and E13-2:** corrected in `reports/level3_conclusion.md` with the right numbers, and `level3_results.md` regenerated.
- **E13-3 and E13-4:** corrected in `LEVEL3_BASELINES.md`.
- **Seal wording:** corrected in `h12_level3.py` (docstring, comment and report text).
- **Code change:** the only one is `fit_eligible_when_heldout_2025` added to `KEEP_COLS`, with the matching test fixture.
- **Level 3 outputs:** `level3_metrics.csv` and `level3_summary.json` are unchanged in git.
- **Still open from the Level 3 verification:** items 1 (`verify_m0` exemption) and 5 (network-approval note). The handoff lists both.

### #18 Handoff hashes: PASS
| File | SHA-256 |
|---|---|
| `h12_level4.py` | `e414356a…96c6` |
| `h12_level4_report.py` | `cd774fe7…d783` |
| `test_h12_level4.py` | `16410e7f…8955` |
| `level4_selection_rule.md` | `7fa56c1c…61de` |
| `level4_selection.json` | `79df1214…8e38` |
| `level4_test2025.json` | `0a448296…fe7b` |
| `level4_results.md` | `3282ecef…c6d2` |
| `level4_cv_summary.json` | `7d3753c9…c597` |
| `level4_conclusion.md` | `7e5e459a…0626` |
| `test2025_predictions_gwl_only.csv` | `00af6af5…` |
| `test2025_predictions_primary.csv` | `b0d7d1eb…` |
| `test2025_predictions_manual_ge2.csv` | `be215916…` |

All match.

## 4. Required fixes
For the Level 4 owner or the operator. I have changed no code.

1. **E14-1.** In `reports/level4_conclusion.md` §1, replace the persistence-error sentence with:
   > Its errors: GWL_ONLY 4 Semi-Critical → Safe, 3 Semi-Critical → Critical, 1 Semi-Critical → Over-Exploited, 2 Critical → Semi-Critical, 1 Critical → Over-Exploited; PRIMARY 1 Semi-Critical → Critical, 1 Critical → Semi-Critical; MANUAL_GE2 1 Semi-Critical → Safe, 1 Semi-Critical → Critical, 1 Critical → Semi-Critical.

   Then regenerate `level4_results.md` with the `report` command, which does not re-score 2025. This is a wording fix and changes no model, rule, feature or metric.
2. **E14-2 to E14-4.** In the handoff:
   - correct the session time to end no later than 12:36:48;
   - change the CV start to 11:48:36;
   - remove `reports/level3_summary.json` from the "modified" list, or state that it was regenerated byte-identically.
3. **G16-1.** Make `unseal_problems` also refuse when `reports/level4_test2025.json` exists, or is tracked in `HEAD`. Then a lost marker cannot allow a second scoring. Add a test for it.
4. **G16-2.** Before any future one-shot test, add `model3_classification/src/h12_level4.py` to the files checked against `HEAD`, and write its SHA-256 into the marker and into `level4_test2025.json`.
5. **Carried forward** (owner: the remediation owner or the operator):
   - the `.venv_ml` exemption in `tools/verify_m0.py` and `tools/tests/test_m0_foundation.py`;
   - the operator's written note on the Level 3 PyPI install;
   - the missing `$RKM3CNG`.

## 5. Observations (no fix required)
- **Persistence is now the honest reference** for 2025: 0.83–0.87 macro-F1. The 2025 rows are used, so any further 2025 number is post hoc. The handoff and conclusion both say so.
- **The two selected models each passed rule (b) on a single Critical hit.** The conclusion's §3 discloses this. Any future rule should require more Critical support, or should not use Critical recall as a gate at these sample sizes.

## 6. Erratum to my Level 3 verification report
- `docs/milestone_reports/LEVEL3_VERIFICATION.md` claimed that every Python run used the network guard. My independent recompute there ran with `-I`, so the guard was not loaded for that run.
- I added a dated erratum to §2 and §3 #3 of that report. The script makes no network call, and the pipeline's network-free status rests on the guarded re-run. No other content changed.

## 7. Commands run (evidence)
```text
date                                                     -> 12:40:28 start; 13:29:46 last check
scratchpad/fp.py data/checkpoints (12:41, 13:29)         -> 29 files; identical to the Level 3 end fingerprint
.venv_ml scratchpad/l4_cv_rerun.py (guarded)             -> 45/45 CV files identical except 'seconds'
.venv scratchpad/l4_select.py (original and re-run CV)   -> same choices; 0 problems
.venv_ml scratchpad/l4_explain_report.py                 -> explain.json, results.md, cv_summary.json, 23 PNG byte-identical
.venv_ml scratchpad/l4_test_check.py                     -> 2025 scores, baselines, fit rows, final tuning: 0 problems
unittest model3_classification/tests (.venv_ml, .venv), offline_followup/tests, offline_preparation; tools/verify_m0.py
sha256sum -c (test_scored.json before and after tests)   -> OK
os.walk data/raw                                         -> 387,342 files; newest 2026-12-10 09:52:19
network guard logs                                       -> 24 guarded processes; 0 blocked attempts
```
