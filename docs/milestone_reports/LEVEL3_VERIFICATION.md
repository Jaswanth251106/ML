# Verification Report — Level 3: Baselines and first models

## 1. Summary
- **Milestone:** Level 3, "Baselines and first models". It covers commit `7399280`, which builds on Level 2 commit `275a226`.
- **Handoff verified:** `docs/handoffs/LEVEL3_BASELINES.md`.
- **Session:** an independent Claude Code verification session.
  - It did not write the Level 3 work.
  - It worked read-only. The only file it wrote is this report.
  - Scratch outputs went to `logs/l3v_tmp/` (git-ignored) and were deleted afterwards.
- **Role:** verification.
- **Date and time:** 2026-12-11, 11:24–11:41 IST (+05:30), taken from the system clock.
- **Result: CONDITIONAL PASS.**

| Result | Count | Checks |
|---|---:|---|
| PASS | 13 | |
| CONDITIONAL | 4 | #2 test suites and verifiers, #3 network, #13 accuracy of the written claims, #14 required metrics |
| FAIL | 0 | |

- **The numbers are correct.**
  - The pipeline reproduces byte-for-byte.
  - My independent refit reproduces every out-of-fold prediction.
  - All 1,152 metric cells match.
  - The 2025 seal holds.
- **The conditions are about the record, not the results:**
  - `verify_m0` and 3 `tools/tests` fail because of the new `.venv_ml`;
  - the approval for the PyPI install was recorded after the install ran;
  - the conclusion contains two wrong statements, and the handoff two more;
  - no chronological evaluation was possible. This is disclosed.
- This report does not mark Level 3 COMPLETED. That needs the operator's final authorization.

## 2. Method
- I read `CLAUDE.md`, ADR-0017, the Level 3 handoff, `git show 7399280`, `config/m9_training_approval.json` and `model3_classification/src/h12_level3.py`.
- I also read the reused modules `offline_preparation/modeling/{metrics,splits,gates}.py` and the Level 3 tests.
- No number in the handoff was taken on trust.
- The pipeline re-run and every test suite used the network guard (`sitecustomize.py` loaded through `PYTHONPATH`). It blocks and logs any non-loopback connect and any DNS lookup.
  - **Erratum (added 2026-12-11, during the Level 4 verification):** my own recompute script ran with `-I`, which makes Python ignore `PYTHONPATH`, so the guard was **not** loaded for that one run. The script imports only csv, gzip, json, numpy and scikit-learn, and makes no network call. The pipeline's network-free status rests on the guarded re-run.
- I recomputed everything with my own script: `scratchpad/l3_recompute.py`, run in `.venv_ml` with `-I`. The script:
  - reads the three Level 2 tables directly;
  - skips each 2025 record by its `target_year` field alone;
  - takes the fold assignment from the out-of-fold files;
  - recomputes the baselines;
  - refits the three models with its own pipeline construction (`make_pipeline`, using the hyperparameters stated in the handoff);
  - scores every fold with `sklearn.metrics`. This is a different implementation from the project's `metrics.summary`.

## 3. Checks

| # | Check | Result |
|---|---|---|
| 1 | The listed commands re-run, and the outputs reproduce | **PASS** |
| 2 | Every touched test suite and verifier re-run | **CONDITIONAL** |
| 3 | No network calls | **CONDITIONAL** |
| 4 | `data/raw` not modified | **PASS** |
| 5 | `data/checkpoints` not modified (hashes) | **PASS** |
| 6 | No forbidden feature used as a predictor | **PASS** |
| 7 | No district in both train and test | **PASS** |
| 8 | The 2025 test set opened only where allowed (sealed) | **PASS** |
| 9 | Preprocessing fitted inside the training folds only | **PASS** |
| 10 | Baselines correct (majority, state-majority, persistence) | **PASS** |
| 11 | Every metric recomputed independently | **PASS** |
| 12 | Confusion matrices and figures | **PASS** |
| 13 | Every number and claim in the handoff, results and conclusion matches its source | **CONDITIONAL** |
| 14 | Required metrics reported; no R² | **CONDITIONAL** |
| 15 | File hashes stated in the handoff | **PASS** |
| 16 | `.venv` unchanged; `.venv_ml` isolated and matches its pins | **PASS** |
| 17 | Governance: approval record, status, scope | **PASS** (with notes) |

### #1 Re-run and reproducibility: PASS
- **Command:**
  ```text
  .venv_ml\Scripts\python.exe -B -m model3_classification.src.h12_level3 --out-dir logs/l3v_tmp/out --oof-dir logs/l3v_tmp/oof --conclusion reports/level3_conclusion.md
  ```
- It exited 0 in 38 s. It printed GWL_ONLY 803 / 362, PRIMARY 181 / 52 and MANUAL_GE2 303 / 64 (development rows / sealed rows discarded).
- These scratch outputs are **byte-identical** to the published files:

| File | SHA-256 |
|---|---|
| `level3_metrics.csv` | `06fd5d6e…f385` |
| `level3_summary.json` | `2c8f1ffa…184f` |
| `level3_results.md` | `8fdf0b84…1d12` |
| `oof_predictions_gwl_only.csv` | `3034cd6d…ee1d` |
| `oof_predictions_primary.csv` | `86abf767…3ece0` |
| `oof_predictions_manual_ge2.csv` | `eb99944d…d541` |

- All 18 confusion-matrix PNGs are byte-identical too (`cmp`).

### #2 Test suites and verifiers: CONDITIONAL
All runs used the network guard. Logs are in the scratchpad (`l3_t_*.log`, `l3_m0.log`, `l3_m1.log`).

| Suite | Result |
|---|---|
| `model3_classification/tests` (.venv_ml) | Ran 13, **OK** |
| `model3_classification/tests` (.venv) | Ran 13, OK (2 skipped: scikit-learn absent, as designed) |
| `offline_followup/tests` | Ran 162, **OK** |
| `offline_preparation` (reused modeling modules) | Ran 22, **OK** |
| `tools/tests` | **FAILED (failures=3, errors=1)** |
| `tools/verify_m0.py` | **RESULT: FAIL** (2 checks) |
| `tools/verify_m1.py` | **crashes**: `FileNotFoundError` on `$RECYCLE.BIN\…\$RKM3CNG\…` |

- **The 3 `tools/tests` failures come from `.venv_ml`:**
  - `test_no_collected_data_in_project` and `test_python_sources_compile` flag 343 binary or data files under `.venv_ml/Lib/site-packages`;
  - one joblib test file is not UTF-8 (`test_func_inspect_special_encoding.py`);
  - `test_verify_m0_reports_pass` fails for the same reasons.
- **The single `tools/tests` error** (`test_m1_audit…retry_after`) and the `verify_m1` crash are the pre-existing missing Recycle Bin copy, reported in Level 2. Level 3 did not cause them.
- **Erratum (added 2026-12-11, during the Level 5 verification):** the 343 files flagged by `verify_m0` include `reports/level3_metrics.csv`, a Level 3 output. They are not all under `.venv_ml/`.
- **The handoff's description of these failures is accurate.** The timing flake it mentions did not occur in my run.
- **Why CONDITIONAL:** the foundation check, a CLAUDE.md verification command, now fails, and Level 3 caused it.

### #3 Network: CONDITIONAL
- **Re-run and every test suite** (not my recompute; see the erratum in §2): the guard loaded in 51 processes and logged **0 blocked connection or DNS attempts**.
- **Source code:** `h12_level3.py` and the reused modeling modules import no `socket`, `urllib`, `requests` or `http`.
- **The `.venv_ml` installation used the network** (PyPI). The handoff discloses it (§3.1) and calls it operator-approved. The evidence:
  - `.venv_ml/pyvenv.cfg` was created 11:01:24, and `site-packages` was written 11:01–11:05:51;
  - `config/m9_training_approval.json`, which records the approval, is dated `11:06:05`. **It was written after the download.**
  - I cannot verify the operator's instruction from the repository. The record was written by the implementation session (`recorded_by`).
- **The Level 3 run logs** (`logs/level3/*`) contain no guard log lines. Its network-free claim therefore rests on my re-run, which showed 0 attempts.

### #4 `data/raw`: PASS
- 387,342 files. The newest mtime is 2026-12-10 09:52:19, and no file is newer than 2026-12-10 09:53.
- This is identical to the end of the Level 1 and Level 2 verifications.

### #5 `data/checkpoints`: PASS
- I fingerprinted all 29 files (SHA-256, size, mtime_ns) at 11:26 and again at 11:39.
- **Both fingerprints are identical to the Level 2 end fingerprint** (`l2b_fp_end.json`), mtimes included.
- So nothing touched the checkpoints during Level 3 or during this session.

### #6 Forbidden features: PASS
- **Predictors come only from each manifest's `design_predictors`:**
  - PRIMARY and MANUAL_GE2: 16 columns (12 `gwl_*` and 4 `rf_*`);
  - GWL_ONLY: the 12 `gwl_*` columns.
- **None matches** `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*` or `future_*`.
- **None is a baseline-only column** (`baseline_*` or `fit_*`). The state is not a predictor.
- `baseline_persistence_prior_category` is read only by the persistence baseline.
- **Strongest evidence:** my refit uses exactly these columns, and it reproduces 100 % of the published model predictions (#9).

### #7 District overlap: PASS
- No district appears in more than one fold in any dataset:
  - GWL_ONLY: 97 districts, folds of 161 / 161 / 160 / 161 / 160 rows;
  - PRIMARY: 61 districts, folds of 37 / 36 / 36 / 36 / 36;
  - MANUAL_GE2: 61 districts, folds of 61 / 61 / 61 / 60 / 60.
- So no district is in both train and test of any fold.
- The per-fold train and test row counts, district counts and train class counts equal `level3_summary.json`.

### #8 2025 seal: PASS
- **No 2025 row reaches evaluation:**
  - the out-of-fold files hold only 2022–2024;
  - GWL_ONLY years: 2022 146, 2023 180, 2024 477;
  - PRIMARY: 35, 46, 100;
  - MANUAL_GE2: 93, 88, 122.
- **The sealed counts are consistent:** 362 / 52 / 64 equal the Level 2 table rows minus the development rows (1,165 − 803, 233 − 181, 367 − 303).
- **The code enforces the seal:**
  - `load_dataset` checks `target_year` and skips a 2025 record before building a row from it;
  - `assert_unsealed` guards `make_folds`, `baseline_predictions` and `evaluate_dataset`;
  - the spy test, the refusal tests and the real-data test all pass (#2);
  - `level3_summary.json` mentions 2025 only as `"sealed_year": 2025`.
- **Two notes on wording (no violation):**
  - (a) `csv.reader` tokenises the whole line, and the approval check hashes the whole file. So 2025 bytes are parsed, though no field is used. "Nothing else of this record is read" is accurate only at field level.
  - (b) `load_dataset` loads each Level 2 manifest. The manifests contain all-year `class_counts` and `rows_by_target_year`. These are unused here, and Level 2 had already published them. 2025 class counts could be derived from them by subtraction.

### #9 In-fold preprocessing: PASS
- The code applies `clone(pipe).fit(Xtr, ytr)` per fold.
- The imputer and scaler sit inside the `Pipeline`, so nothing is fitted on test rows.
- **My independent refit gives identical out-of-fold predictions** for logistic regression, random forest and gradient boosting in all three datasets. That is 803 + 181 + 303 rows each, with 0 differences.

### #10 Baselines: PASS
- I recomputed the training-fold majority, the per-state majority and persistence. They match the out-of-fold columns exactly (0 differences).
- **Persistence:** no 2022–2024 row in any dataset has a prior (0 present), so persistence equals majority everywhere. The handoff discloses this.
- **State-majority** predicts Madhya Pradesh → Safe, Odisha → Safe and Rajasthan → Over-Exploited in every fold, with 0 fallback rows.

### #11 Metrics: PASS
- **What I recomputed,** with `sklearn.metrics`, macro over the classes present in each test fold (as documented), and sample standard deviation:
  - macro-F1;
  - balanced accuracy;
  - per-class precision, recall and support;
  - Critical and Over-Exploited recall;
  - every value per fold and per state.
- **All 1,152 rows of `level3_metrics.csv` match:** mean, std, `n_folds` and `per_fold`, within rounding (5e-7 on mean and std, 5e-6 on `per_fold`).
- **0 problems.**

### #12 Confusion matrices: PASS
- The confusion matrices summed over the five folds equal `confusion_summed` in `level3_summary.json` for all 18 dataset × method pairs.
- The PNGs are byte-identical on re-run.
- **Spot check**, logistic regression on GWL_ONLY (rows = true class, columns = predicted, order Safe / Semi-Critical / Critical / Over-Exploited):
  ```text
  Safe            327 / 123 / 85 / 67
  Semi-Critical    14 /  24 / 15 /  6
  Critical          2 /   4 /  3 /  5
  Over-Exploited   17 /  17 / 41 / 53
  ```

### #13 Accuracy of the written claims: CONDITIONAL
**Confirmed from my recompute:**

| Claim | Status |
|---|---|
| Every model beats majority and persistence in 5 of 5 folds, by +0.0948 to +0.2173 macro-F1 | all nine gains confirmed |
| State-majority macro-F1: 0.4101 ± 0.0772, 0.4941 ± 0.0662, 0.4664 ± 0.0252 | confirmed |
| Best models: random forest 0.3716 (−0.0385, 1/5); logistic regression 0.3726 (−0.1215, 0/5); gradient boosting 0.4208 (−0.0456, 1/5) | confirmed |
| Balanced accuracy against state-majority: −0.0370 (2/5), −0.1544 (0/5), −0.0546 (1/5) | confirmed |
| No model beats state-majority on average in macro-F1 or balanced accuracy | confirmed |
| Logistic regression Critical: 3/14, 2/10 and 4/19, from 144, 35 and 60 Critical predictions (precision 0.021, 0.057, 0.067) | confirmed |
| Random forest and gradient boosting Critical: 0 on GWL_ONLY and PRIMARY; 1/19 each on MANUAL_GE2 | confirmed |
| Over-Exploited recall: state-majority 0.748 / 1.000 / 1.000; models 0.346–0.843 | confirmed |
| Madhya Pradesh, GWL_ONLY: gradient boosting +0.0830 (5/5), random forest +0.0878 (3/5) | confirmed |
| Madhya Pradesh, PRIMARY and MANUAL_GE2: models lose by −0.0774 to −0.2933 | confirmed |
| Every training fold has fewer than 30 Critical rows (maximum 19); conclusion's "0–8 per test fold" | confirmed |
| Logistic regression GWL_ONLY: 123 Safe rows predicted Semi-Critical | confirmed |

**Errors found:**

| ID | Where | What is written | What the data show |
|---|---|---|---|
| E13-1 | `reports/level3_conclusion.md` §4, Semi-Critical; embedded in `level3_results.md` | "0–2 rows per dataset by any model, except logistic regression on GWL_ONLY (24 of 59)" | **False for GWL_ONLY.** Random forest recovers **20/59** and gradient boosting **7/59**. 0–2 holds only for PRIMARY and MANUAL_GE2. |
| E13-2 | `reports/level3_conclusion.md` §4, Rajasthan | "every method scores about 0.20–0.33 macro-F1" | The majority and persistence baselines score **0.011** in Rajasthan on GWL_ONLY: they predict Safe there. The range holds for the models and state-majority. |
| E13-3 | Handoff §7.4 | Critical has "only 2–8 per test fold" | Test-fold Critical counts are GWL_ONLY 4/3/1/4/2, PRIMARY 0/2/3/2/3, MANUAL_GE2 0/3/6/8/2, so the range is **0–8**. The conclusion says 0–8 correctly. |
| E13-4 | Handoff §1 | Time "about 11:00–11:55 IST" | The handoff file is dated 11:20:56, and commit `7399280` is 11:21:06. The stated end time is later than the handoff itself. |

**Low:** the handoff §2 Rajasthan wording ("no method exceeds about 0.33") is correct. The maximum is 0.3342 (logistic regression, GWL_ONLY).

### #14 Required metrics; no R²: CONDITIONAL
- **No R²:** grep finds no `r2_score` or R² in the code or the Level 3 reports.
- **Reported:** macro-F1, balanced accuracy, per-class precision and recall, Critical and Over-Exploited recall, confusion matrices, and geographic (district-held-out) generalization.
- **Missing: chronological generalization.** It is not evaluated.
  - The documents say so honestly: 2025 is sealed, and 2023/2024 have no fit rows under the `label_posted` rule.
  - This is acceptable as "not applicable yet", but it is a required metric before any claim is made.
  - The reports make no chronological, operational or nationwide claim. Confirmed.

### #15 File hashes stated in the handoff: PASS
| File | SHA-256 |
|---|---|
| `h12_level3.py` | `15e72436…e1f6` |
| `test_h12_level3.py` | `f79d3948…1a0f` |
| `m9_training_approval.json` | `9df3aca0…2c1c` |
| `requirements_ml.txt` | `9990d92c…e8a` |
| `level3_conclusion.md` | `cc5903de…d850` |

- All §3.3 output hashes match (#1).
- The dataset hashes in the approval file equal the files: PRIMARY `b5de2986…f13a`, GWL_ONLY `73de7f08…1a9f`, MANUAL_GE2 `2209fc56…af7b`. The build manifest is `b4066469…1a45`.
- The Level 3 files are unchanged since commit `7399280`. `git status` shows only the pre-existing ADR-0018 remediation and the untracked verification reports.

### #16 Environments: PASS
- **`.venv`:** no file under it was modified on 2026-12-11.
- **`.venv_ml`:** base is `E:\classification\.python313`, and `include-system-site-packages = false`.
  - `pip freeze` equals `config/requirements_ml.txt` (18 packages; the only difference is CRLF line endings).
  - It is git-ignored (`/.venv_ml/`).
- No model file is written by the code: there is no `dump`, `pickle` or `save`.

### #17 Governance: PASS (with notes)
- The status is "DONE — REVIEW PENDING", and it was not self-approved.
- `MILESTONES.md`, `config/project.json` and README were not touched by Level 3.
- `train_baseline.py` and `offline_preparation/*` are unchanged.
- **Approval record:**
  - `config/m9_training_approval.json` was entered by the implementation session on the operator's instruction (`recorded_by`). It was written after the install (#3).
  - The handoff discloses that the Level 2 verification said "This report does not authorize training", and that the written sealed-test protocol is still open (§7.1).
- **Commit authorization:** commit `7399280` exists, and nothing was pushed. I cannot see from the repository whether the operator authorized this commit. The operator should confirm.

## 4. Required fixes
For the Level 3 owner or the operator. I have changed no code.

1. **verify_m0 and `tools/tests`.** Add `.venv_ml` to the environment exemptions next to `.venv_geo`, in two places:
   - `tools/verify_m0.py`: the collected-data scan and the source-compile scan;
   - `tools/tests/test_m0_foundation.py`.

   Both files carry the uncommitted ADR-0018 remediation, so the single writer for those files should make the change. Then re-run `verify_m0` (expect 19/19) and `tools/tests` (expect only the pre-existing `$RKM3CNG` error).
2. **E13-1.** In `reports/level3_conclusion.md` §4, replace the Semi-Critical sentence with the true counts:

   | Dataset | Logistic regression | Random forest | Gradient boosting |
   |---|---:|---:|---:|
   | GWL_ONLY | 24/59 | 20/59 | 7/59 |
   | PRIMARY | 2/12 | 1/12 | 0/12 |
   | MANUAL_GE2 | 1/20 | 1/20 | 0/20 |

   Then re-run the pipeline so that `level3_results.md`, which embeds the conclusion, is regenerated.
3. **E13-2.** In the same section, say that the range 0.20–0.33 applies to the models and state-majority. The majority and persistence baselines score 0.011 in Rajasthan on GWL_ONLY.
4. **E13-3 and E13-4.** In the handoff, change "2–8 per test fold" to "0–8", and correct the session time so it ends no later than the handoff and commit time (about 11:21).
5. **Network approval.** The operator should confirm in writing that the PyPI install of 11:01–11:05 was approved before it ran. The approval file's timestamp (11:06:05) is later than the install. A dated note from the operator is enough. If the approval came later, record that.
6. **Sealed-test protocol (still open; carried from Level 2).** The operator writes it before any 2025 evaluation. Also correct the `load_dataset` docstring and the results text: "discarded before any other field is accessed" is accurate, while "nothing else of this record is read" or "unread" is not, because the line is tokenised.
7. **Optional (Low).** Have `load_dataset` read only the manifest keys it needs, or document that the manifests carry all-year `class_counts`. Add a test that checks `design_predictors` against the forbidden patterns at load time.

## 5. Items carried forward, not caused by Level 3
- The Recycle Bin copy `$RKM3CNG` is missing, so `verify_m1` crashes (Level 2 report, items F/H).
- The Level 2 open items: E3-1 wording, the `approved_on` validation, and the Level 1 §J items.
- **Class support** is too thin for reliable Critical estimates: at most 19 Critical rows per training fold, and 0–8 per test fold.

## 6. Commands run (evidence)
```text
date                                                    -> 11:25:28 start; 11:39:23 last check
scratchpad/fp.py data/checkpoints (start, end)          -> 29 files; identical to l2b_fp_end.json; 0 diffs
.venv_ml ... -m model3_classification.src.h12_level3 --out-dir logs/l3v_tmp/out --oof-dir logs/l3v_tmp/oof   -> exit 0, byte-identical
.venv_ml -B -I scratchpad/l3_recompute.py               -> OOF identical (6 methods x 3 datasets); 1152 cells; 0 problems
unittest model3_classification/tests (.venv_ml, .venv), offline_followup/tests, offline_preparation, tools/tests
tools/verify_m0.py, tools/verify_m1.py
pip freeze (.venv_ml) vs config/requirements_ml.txt     -> equal (CRLF only)
os.walk data/raw                                        -> 387,342 files; newest 2026-12-10 09:52:19
network guard logs (l3_net.log, l3_net_tests.log)       -> 0 blocked attempts
```
