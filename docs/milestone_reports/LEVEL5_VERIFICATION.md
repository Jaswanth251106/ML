# Verification Report — Level 5: Final model, packaging and integration

## 1. Summary
- **Milestone:** Level 5, "Final model, packaging and integration" (M12 work). Commit `d619cf2`, on top of Level 4 `c8dffe9`.
- **Handoff verified:** `docs/handoffs/LEVEL5_PACKAGING.md`.
- **Session:** an independent Claude Code verification session.
  - It did not write the Level 5 work.
  - It worked read-only on the project and wrote only this report, plus a one-line erratum to its own `LEVEL3_VERIFICATION.md` (§6).
  - All re-runs wrote to `logs/l5v_tmp/` (git-ignored), which was deleted at the end.
- **Role:** verification.
- **Date and time:** 2026-12-11, 14:30–14:46 IST (+05:30), taken from the system clock.
- **Result: CONDITIONAL PASS.**

| Result | Count | Checks |
|---|---:|---|
| PASS | 15 | |
| CONDITIONAL | 3 | #2 verifiers, #14 claim accuracy, #17 governance |
| FAIL | 0 | |

- **The package reproduces exactly:**
  - retraining gives a byte-identical `model.joblib` (`816469d8…a58b`), and the Level 4 reproduction is 64/64;
  - the model card, final report and slide numbers regenerate byte-identically;
  - every metadata count recomputes from the dataset.
- **Inference behaves as documented,** including validation, abstain rules and the API status codes.
- **What remains:**
  - `verify_m0` now also flags the committed model;
  - the model card omits the post-hoc dataset choice, although the handoff says it states it;
  - small inaccuracies in the handoff;
  - the milestone statuses still read NOT STARTED while a model is committed. The handoff explains why.
- This report does not mark Level 5 or M12 COMPLETED.

## 2. Method
- I read `CLAUDE.md`, ADR-0017, the handoff, `git show d619cf2`, `h12_level5_package.py`, `predict.py`, `api/app.py` and `test_h12_level5.py`.
- **Every Python run used the network guard.** `sitecustomize.py` was loaded through `PYTHONPATH`, with no `-I` flag this time.
- **Re-runs, redirected to scratch by small wrappers that do not modify the code:**
  - `train`: `MODEL_DIR`, `OUTDATA` and `GOLDEN` redirected;
  - `card` and `report`: run against a scratch root holding copies of the committed `metadata.json` and the source files.
- **Probes:** my own probes of `predict.Classifier` and of the FastAPI app, run in-process through ASGI, with no socket.
- **No live server:** I did not start uvicorn. The in-process ASGI calls cover the same endpoints without opening a port.

## 3. Checks

| # | Check | Result |
|---|---|---|
| 1 | `train` re-run: byte-identical model, 64/64 Level 4 reproduction | **PASS** |
| 2 | Touched test suites and verifiers | **CONDITIONAL** |
| 3 | No network calls (beyond the disclosed, operator-approved install) | **PASS** |
| 4 | `data/raw` unmodified | **PASS** |
| 5 | `data/checkpoints` unmodified (hashes) | **PASS** |
| 6 | No forbidden feature in the model or accepted by the API | **PASS** |
| 7 | No district in both train and test | **PASS** (N/A for the final fit; see below) |
| 8 | 2025 rows opened only where allowed | **PASS** |
| 9 | Model configuration equals the Level 4 choice; nothing re-tuned | **PASS** |
| 10 | `metadata.json` counts, ranges and copied metrics recomputed | **PASS** |
| 11 | `card` and `report` regenerate byte-identically; every table value matches its source | **PASS** |
| 12 | Input validation, abstain rules and warnings (`predict.py`) | **PASS** |
| 13 | API behaviour (`/health`, `/classify`, 422, 503) | **PASS** |
| 14 | Every claim in the handoff, card and report matches its source | **CONDITIONAL** |
| 15 | No R²; required metrics present (copied from Level 4) | **PASS** |
| 16 | File hashes in the handoff; Level 5 files unchanged since commit | **PASS** |
| 17 | Governance: commit scope, README partial commit, `MILESTONES.md`, statuses | **CONDITIONAL** |
| 18 | Environment: `.venv_ml` matches its pins; `.venv` untouched | **PASS** |

### #1 `train` re-run: PASS
- The re-run printed "Level 4 reproduction: 64/64 saved 2025 predictions equal" and "trained on 367 rows; model 193770 bytes sha256 816469d8b4e8".
- **`model.joblib` is byte-identical:** `816469d8b4e87110d41932994f357d993715920715713114ed33baf2a4bda58b`, both the committed file and my re-run.
- **`metadata.json`** differs only in `training.timestamp` (14:12:03 vs 14:31:54) and `git_head_at_training` (`c8dffe9` vs `d619cf2`).
- **`golden_requests.json`** is identical apart from its `generated` field.

### #2 Test suites and verifiers: CONDITIONAL
| Suite (guarded) | Result |
|---|---|
| `test_h12_level5` (.venv_ml) | Ran 19, **OK**, 0 skipped |
| `model3_classification/tests` (.venv_ml) | Ran 45, **OK** |
| `model3_classification/tests` (.venv) | Ran 45, OK (34 skipped: no scikit-learn) |
| `offline_followup/tests` (.venv_ml) | Ran 162, **OK** |
| `offline_preparation` (.venv_ml) | Ran 22, **OK** |
| `tools/tests` (.venv) | Ran 128: **3 failures, 1 error** (3 × `test_m0_foundation` caused by `.venv_ml`; the M1 `$RKM3CNG` error) |
| `tools/verify_m0.py` | **FAIL** |

- **`verify_m0` flags 348 unexpected files**, not counting one scratch file of mine that existed during the check:
  - 346 under `.venv_ml/`;
  - **`models/model3_h12_v1/model.joblib` (new in Level 5);**
  - `reports/level3_metrics.csv` (present since Level 3).
  - It also reports the non-UTF-8 joblib test file.
- The handoff discloses all of this.
- **Why CONDITIONAL:** the CLAUDE.md foundation check fails, and Level 5 adds a new finding to it.
- The protected files (the model folder, the Level 4 marker and the golden file) were unchanged after the tests (`sha256sum -c`).

### #3 Network: PASS
- **My runs:** the guard loaded in every run (train, card and report, the test suites, the probes) and logged **0 blocked attempts**.
- **The install:** the only Level 5 network use was the PyPI install of `fastapi==0.165.0` and `uvicorn==0.55.0`, with 12 dependencies.
  - The dist-info folders are dated 14:13:02–14:13:13, after the 14:12:03 training.
  - The handoff discloses it as operator decision D2. I cannot verify that decision from files.
- **Live smoke test:** it ran on 127.0.0.1 (loopback). I could not confirm it from files, and I did not repeat it.
- **No outbound code:** `opentelemetry-api` is installed but not configured; no code imports or sets up an exporter.

### #4 `data/raw`: PASS
- 387,342 files. The newest mtime is 2026-12-10 09:52:19.

### #5 `data/checkpoints`: PASS
- I fingerprinted all 29 files at 14:31 and again at 14:44.
- They are identical to each other and to the end of the Level 4 verification (SHA-256, size and mtime). The Level 5 code opens no checkpoint.

### #6 Forbidden features: PASS
- **Model inputs:** `metadata.feature_names` is exactly MANUAL_GE2's `design_predictors` (16 columns: `gwl_*` and `rf_*`). `forbidden_feature_check.violations` is `[]`.
- **Training guards:** `train` also runs `forbidden()`, whose prefixes include `baseline_`, `fit_eligible` and `earliest_verified`, and `leakage.assert_no_leakage`.
- **The API refuses forbidden inputs:** an unknown feature such as `official_category` or `stage_of_extraction_pct` gets "unknown feature … (not a model input)", and an unknown top-level key such as `label` is refused too.

### #7 District overlap: PASS (not applicable to the final fit)
- **Final model:** fitted on all 367 rows, with no train/test split. The handoff and model card state that it has no untouched test set.
- **Level 4 reproduction:** it uses Level 4's chronological split (fit on 181 rows of target years 2022–2023, test on 64 rows of 2025), which I verified in Level 4.
- No new district-grouped evaluation is claimed.

### #8 2025 rows: PASS
- **`train` reads 2025 rows only after `consumed_test_problems()` returns nothing:**
  - the Level 4 marker status is DONE;
  - `reports/level4_test2025.json` is tracked and equal to `HEAD`.
- **Two uses of the 2025 rows:**
  1. Fitting the deployed model. ADR-0017 §1.7 allows it: each label is used once published, and the latest `earliest_verified_availability` is 2026-01-02, which is not later than the training date.
  2. Re-predicting them with the Level 4 configuration to check reproduction. This compares predictions; it computes **no new 2025 score**.
- **Level 4 rules:** the protocol limited *scoring* of 2025 to the one Level 4 run. The 2025 metrics in the card, report and slide numbers are copied from `level4_test2025.json`; I checked them field by field (#10).

### #9 Model configuration: PASS
- **Candidate:** `level4_settings()` requires `level4_selection.json` and `level4_test2025.json` to agree on `hist_gradient_boosting|none|ordinal`.
- **Hyperparameters:** they equal `level4_test2025.json` → `MANUAL_GE2.model.best_params`, applied with `set_params`. No search is run.
- **Choice of dataset:** MANUAL_GE2 was chosen over PRIMARY after the 2025 results were known (D1). The handoff and `FINAL_MODEL_REPORT.md` disclose this; the card does not (#14).

### #10 `metadata.json`: PASS
I recomputed these from `MANUAL_GE2/h12_feature_table_manual_ge2_variant.csv.gz` (`2209fc56…af7b`):

| Field | Recomputed value | Matches |
|---|---|---|
| Rows | 367 | yes |
| By year | 2022: 93, 2023: 88, 2024: 122, 2025: 64 | yes |
| By state | MP 64, Odisha 18, Rajasthan 285 | yes |
| `classes_by_state`, `rows_by_state_year` | | yes |
| Classes (S / SC / C / OE) | 90 / 26 / 23 / 228 | yes |
| Blocks / districts | 146 / 62 | yes |
| Empty availability dates | 0 | yes |
| `feature_ranges` | min and max of all 16 features | yes |
| `level4_test_metrics.scores` | equal to `level4_test2025.json` MANUAL_GE2 (overall, confusion, per state) | yes |
| `hyperparameters` | equal to the Level 4 `best_params` | yes |

### #11 Card and reports: PASS
- **Byte-identical on regeneration:** `MODEL_CARD.md`, `FINAL_MODEL_REPORT.md` and `sih_slide_numbers.md`.
- **Spot checks against the sources:**
  - Plain accuracies from the Level 4 predictions: model 50/64, persistence 61/64, state-majority 54/64, majority 40/64; GWL_ONLY persistence 351/362 and state-majority 296/362. All equal the confusion-matrix diagonals.
  - Development: 0.4028 and 1 of 19 Critical.
  - State proxy: 0.745 and 82.2 %.
  - Per state: model MP 0.483, Rajasthan 0.441.
  - "2,614" candidates: ADR-0017 §1.3.

### #12 `predict.py`: PASS
My probes, run against the packaged model:

| Probe | Result |
|---|---|
| 10 golden v1 requests | responses identical |
| String number `"1.5"`, boolean, NaN, infinity, negative or fractional station count, missing feature, boolean `target_year`, non-object body | `InputError` |
| State Kerala | `ABSTAIN_OUT_OF_SCOPE` |
| All-null features; 0 GWL stations | `ABSTAIN_INSUFFICIENT_DATA` |
| All 367 training rows | all OK; prediction = argmax; probabilities ≥ 0 with \|Σp − 1\| ≤ 1e-6 |
| Year 2100 | far-year warning |
| Out-of-range depth (9999 m) | range warning |
| Odisha request | warning: no Semi-Critical, Critical or Over-Exploited rows in training for Odisha |
| `data_period` for T = 2026 | cutoff 2025-03-31; window 2024-04-01..2025-03-31, matching ADR-0017 |

- **Model file check:** the file's SHA-256 is checked against `metadata.json` before `joblib.load`, and the class order is checked after.
- **Low:** the state match is case-sensitive, so `rajasthan` abstains. That is safe, but worth documenting.

### #13 API: PASS
In-process ASGI calls inside the lifespan:

| Call | Result |
|---|---|
| `GET /health` | 200 |
| `POST /classify` with a golden request | 200, response identical |
| Malformed JSON | 422 |
| A `NaN` token | 422 |
| `{}` | 422, listing 3 errors |
| Model folder missing: `/health` and `/classify` | 503 and 503 |

### #14 Accuracy of the written claims: CONDITIONAL
**Confirmed:**
- every number in handoff §4 ("The packaged model");
- the Level 4 figures (0.5583 / 0.8607 / 0.4661 / 0.1923; Critical 1 of 4);
- "differs on 1 of the 10 rows (`Over-Exploited` → `Critical`)": confirmed on row `794|2025|RJ-2025:p134:l57`;
- "latest availability 2026-01-02; 0 excluded";
- the README numbers (0.558 / 0.861).

**Errors:**

| ID | Where | What is written | What the files show |
|---|---|---|---|
| E14-1 | Handoff §2 | "D1 … is a post-hoc choice, and the model card and final report say so" | **`MODEL_CARD.md` does not say so.** It contains no "post-hoc" statement and does not mention that MANUAL_GE2 was chosen after the 2025 results. Only `FINAL_MODEL_REPORT.md` §1 does. The card's evaluation section shows the 2025 figures of the dataset whose model happened to beat state-majority, without that caveat. |
| E14-2 | Handoff §1 | Time "about 13:55–14:35 IST" | The handoff file is dated 14:28:45, and commit `d619cf2` is 14:29:04. The stated end is again later than the handoff, as in Level 3 (E13-4) and Level 4 (E14-2). |
| E14-3 | Handoff §5 | verify_m0: "348 files under `.venv_ml/`" | 346 are under `.venv_ml/`. The total of 348 includes `model.joblib` and `level3_metrics.csv`. |
| E14-4 | Handoff §3.2 (D2) | One install "pinned to the versions `.venv` already uses" | True for fastapi, uvicorn, starlette, pydantic and anyio. But `opentelemetry-api` is 1.46.1 in `.venv_ml` and 1.45.3 in `.venv`. |

**Low:** the generator says "every number in the tables is read … none is typed by hand", which holds for the tables. The card's prose still contains typed constants: "2,614" (correct, from ADR-0017), "≥ 2 same-cycle readings" and "≥ 90 %". `check_explain_numbers()` also hard-codes 0.745 and 82.2 as its expected values.

### #15 Required metrics: PASS
- **No R²** anywhere in Level 5 code or outputs.
- **Copied 2025 metrics:** macro-F1, balanced accuracy, per-class recall, Critical and Over-Exploited recall, per state, and the confusion matrix (in metadata), shown against the majority, state-majority and persistence baselines.
- **Scope:** no nationwide or operational claim is made, and the disclaimer is present in the card, the report, the API output and the slides.

### #16 Hashes: PASS
| File | SHA-256 |
|---|---|
| `predict.py` | `58a8bc88…aca53` |
| `app.py` | `525dccc7…5845e` |
| `test_h12_level5.py` | `d323dced…650e5` |
| `model.joblib` | `816469d8…a58b` |
| `golden_requests.json` | `f7c58fd8…1f76` |

- All match the handoff.
- The models, `model3_classification`, `reports`, `requirements_ml.txt`, `.gitignore` and `MILESTONES.md` are unchanged since `d619cf2`.

### #17 Governance: CONDITIONAL
- **README partial commit:** correct. The commit contains only this session's hunk. The other session's three lines (42 authorizations CLOSED; OneDrive backup) remain uncommitted in the working copy (`git diff HEAD -- README.md`).
- **`MILESTONES.md`:** gained a dated note and four "Work done" lines. No status changed, and the lines cite the Level 3 and Level 4 verification results correctly.
- **`.gitignore`:** gained exactly three exceptions, for the model file, the metadata and the card under `models/model3_h12_v1/`.
- **Why CONDITIONAL:**
  - A trained model is now committed while M9–M12 and `training_status` read NOT STARTED, and `verify_m0` reports it as a model artifact.
  - The handoff discloses this and explains it: the statuses cannot change without the ADR-0018 remediation owner.
  - **M11 independence is not met:** the same session tuned, selected and ran the 2025 test. The operator authorized Level 5 anyway.
  - The project record is inconsistent until the operator resolves the statuses.
- **Low:** the regression tests that need `data/processed/h12_level5/golden_requests.json` skip on a fresh checkout, because that file is git-ignored. The skip reason is printed.

### #18 Environment: PASS
- **`.venv_ml`:** `pip freeze` equals `config/requirements_ml.txt` exactly, at 32 packages (apart from CRLF line endings).
- **`.venv`:** no Level 5 change. Its fastapi and uvicorn existed before.

## 4. Required fixes
For the Level 5 owner or the operator. I have changed no code.

1. **E14-1.** Add a "Model choice" line to `cmd_card()` in `h12_level5_package.py`, then re-run `card` (and `report`, so the hashes stay consistent). Suggested text:
   > Dataset MANUAL_GE2 was chosen over PRIMARY by the operator on 2026-12-11, after the 2025 results were known (post hoc); the 2025 figures below are therefore not an unbiased estimate for the chosen dataset.

   This changes text only. The model, the metadata metrics and `model.joblib` are not affected.
2. **E14-2 to E14-4.** In the handoff:
   - correct the session time to end no later than 14:29;
   - change "348 files under `.venv_ml/`" to "346 under `.venv_ml/` (348 in total, with `model.joblib` and `level3_metrics.csv`)";
   - qualify D2: `opentelemetry-api` 1.46.1 differs from `.venv`'s 1.45.3.
3. **Statuses and `verify_m0`** (owner: the ADR-0018 remediation owner, or the operator). Update together:
   - `current_milestone` and `training_status` in `config/project.json`;
   - the M9–M12 status lines;
   - `tools/verify_m0.py`: allow `models/model3_h12_v1/` once M12 is REVIEW PENDING, exempt `.venv_ml`, and decide on `reports/level3_metrics.csv`.

   Then re-run `verify_m0` and `tools/tests`.
4. **Optional (Low).**
   - Document in the card and API docs that state names are matched exactly (case-sensitive).
   - Either commit a small golden file, or have the golden-dependent tests fail rather than skip when the model is present but the golden file is missing.
5. **Carried forward, still open:**
   - Level 4 E14-1 to E14-4 and G16-1/G16-2;
   - the operator's written note on the Level 3 PyPI install;
   - the `$RKM3CNG` copy;
   - the upstream Step 4 independent verification (the dataset status is `BUILT_PENDING_INDEPENDENT_VERIFICATION`).

## 5. Observations
- **The packaged file has no untouched test set.** Its only external evidence is the Level 4 2025 test of the same configuration, on a different fit, where persistence was far better (0.861 vs 0.558). The card, the report, the README and the API disclaimer all say to show the model beside the last published category, never instead of it.
- **The deployed v1 and the validated Level 4 fit differ** on 1 of the 10 checked 2025 rows. The 2025 figures describe the configuration, not this file. The card says so.

## 6. Erratum to my Level 3 verification report
- In `LEVEL3_VERIFICATION.md` #2, I described the `verify_m0` failure as "343 binary or data files under `.venv_ml/Lib/site-packages`".
- `reports/level3_metrics.csv`, committed in Level 3, is also flagged by that check. It was among the 343, not a `.venv_ml` file.
- I added a one-line dated erratum there.

## 7. Commands run (evidence)
```text
date                                                       -> 14:30:55 start; 14:44:35 last check
scratchpad/fp.py data/checkpoints (14:31, 14:44)           -> 29 files; identical; equal to the Level 4 end fingerprint
.venv_ml scratchpad/l5_train_rerun.py (guarded)            -> 64/64; model.joblib 816469d8...a58b byte-identical
.venv_ml scratchpad/l5_card_report.py (guarded)            -> MODEL_CARD.md, FINAL_MODEL_REPORT.md, sih_slide_numbers.md byte-identical
.venv metadata recompute (inline)                          -> all counts, ranges, copied metrics and hyperparameters equal
.venv_ml scratchpad/l5_probe.py (guarded)                  -> validation, abstain, warnings, 367-row probabilities, API 200/422/503
unittest (5 suites) + tools/tests + tools/verify_m0.py     -> see #2
pip freeze .venv_ml vs config/requirements_ml.txt          -> equal
git show d619cf2 -- README.md; git diff HEAD -- README.md  -> partial commit correct
os.walk data/raw                                           -> 387,342 files; newest 2026-12-10 09:52:19
network guard logs                                         -> 0 blocked attempts
```
