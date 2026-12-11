# Handoff Report — Level 5: Final model, packaging and integration

## 1. Summary
- **Milestone ID:** Level 5 of the operator roadmap, "Final model, packaging and integration". It maps to M12 and builds on Level 4.
- **Responsible session:** Claude Code implementation session. The same session implemented Levels 2–4. It verifies none of them.
- **Role:** implementation
- **Date and time:** 2026-12-11, about 13:55–14:35 IST (+05:30), from the system clock. Model trained 14:12:03.
- **Authorization:** the operator approved Level 5 on 2026-12-11.
  - Conditions: use `.venv_ml`, make no network requests, and do not change the Level 4 model choice.
  - The operator answered three questions in this session (§2).
- **Resulting status: DONE — REVIEW PENDING.**
  - Packaged: `models/model3_h12_v1/`.
  - Built: inference module, API, tests, generated reports and slide numbers.
  - The M9–M12 status lines in `MILESTONES.md` are deliberately unchanged (§6, item 1).

## 2. Operator decisions taken in this session (2026-12-11)
| # | Question | Answer |
|---|---|---|
| D1 | Level 4 selected **two** models, one per dataset. The brief says "the selected dataset". Which one becomes v1? | **MANUAL_GE2** (`hist_gradient_boosting\|none\|ordinal`). |
| D2 | The brief says both "no network requests" and "add fastapi and uvicorn to `.venv_ml`". | **Allow one PyPI install**, pinned to the versions `.venv` already uses. |
| D3 | `README.md` carries uncommitted ADR-0018 remediation edits by another session. | **Commit only this session's hunk.** |

D1 is a choice between datasets made after the 2025 results were known. It is a post-hoc choice, and the model card and final report say so. Within MANUAL_GE2, the Level 4 choice is used exactly.

## 3. Interpretations of the brief (for the verifier to check)
1. **"Same settings":** the hyperparameters Level 4 tuned on the 2025 fit rows. They are recorded in `reports/level4_test2025.json` → `datasets.MANUAL_GE2.model.best_params`.
   - They are applied with `set_params`. Nothing is re-tuned.
   - The model is the same `h12_level4.build()` pipeline: ordinal (Frank & Hall) HistGradientBoosting, no class weights, no resampling.
2. **"All eligible rows 2022–2025":** ADR-0017 §1.7 says a label may be used for fitting once it is published.
   - Eligible means: the official category is present and `earliest_verified_availability` ≤ the training date.
   - All **367** MANUAL_GE2 rows qualify (latest 2026-01-02); 0 are excluded.
3. **"Predictions for 10 saved rows equal the Level 4 predictions":** the v1 file is refitted on 2025, so it cannot reproduce Level 4's predictions. It differs on 1 of the 10 rows checked. The equality is therefore tested in two ways:
   - **Level 4 configuration:** fitted the Level 4 way on the 181 fit rows, then served through `predict.py`, it returns the saved Level 4 predictions for 10 rows (test).
   - **Training run:** the same reproduction covers all **64/64** rows (recorded in `metadata.json` → `level4_reproduction`).
   - **v1 regression test:** a golden file of 10 v1 responses, with prediction and probabilities to 6 decimals.
   - Only predictions are compared. No 2025 score is computed anywhere in Level 5. The 2025 metrics in the outputs are copied from Level 4.
4. **Minimum required features:** the training dataset's own admission gate (`step4_h12_dataset._feature_row`, line 1553, with the V3-D4 groups):
   - at least 1 GWL group (Manual or Telemetric) with at least 1 station and its pre-monsoon, post-monsoon, fluctuation and window-median depths;
   - and at least 1 rainfall station with `rf_mean_daily_mm` and `rf_wet_day_fraction`.
   - All 367 training rows pass this gate. `train` refuses to run otherwise.
   - March recession and JJAS rainfall may be null; HistGradientBoosting handles NaN natively.
5. **Added beyond the brief:**
   - **`ABSTAIN_OUT_OF_SCOPE`** for states outside MP, Odisha and Rajasthan, so the model never returns a category for an unseen state.
   - **Warnings:** a class never seen in that state (Odisha: only Safe; MP: only Safe and Semi-Critical), a value outside the training range, and a target year far from 2022–2025.
   - A **disclaimer** field.
6. **Strict validation:**
   - all 16 names are required, and null is allowed;
   - unknown keys are refused, which blocks forbidden names such as `official_category`;
   - strings, booleans, NaN and infinity are refused;
   - station counts must be non-negative integers.
   - The API does not use pydantic models, so nothing is coerced. A string `"1.5"` gets a 422, not a conversion.
7. **API tests without httpx:** FastAPI's `TestClient` needs httpx, which was not approved. The tests call the ASGI app in-process, inside its lifespan. A live uvicorn smoke test on 127.0.0.1 was also run (§5).

## 4. What was built
| Path | What |
|---|---|
| `model3_classification/src/h12_level5_package.py` | The packaging script. It has three commands. |
| | `train`: checks that Level 4's 2025 scoring is finished **and committed** before reading any 2025 row; checks the dataset approval and the forbidden-name guard; reproduces the Level 4 predictions (64/64); fits v1 on 367 rows; writes `model.joblib`, `metadata.json` and the golden file. |
| | `card`: writes `MODEL_CARD.md` from `metadata.json`. |
| | `report`: writes `FINAL_MODEL_REPORT.md` and `sih_slide_numbers.md` from the metric files. Every table value is read, not typed. Before writing, it cross-checks the copied metrics against the MANUAL_GE2 table in `level4_results.md`, and the quoted explainability figures against `explain.json`. |
| `model3_classification/src/predict.py` | `Classifier`, which loads once and checks the model SHA-256 and the class order; `get_classifier()`, a process-wide singleton; `classify()`; and a CLI. |
| | Output: `status`, `geography`, `target_year`, `prediction`, `probabilities` (4 classes), `label_basis`, `data_period` (cutoff and window from ADR-0017), `data_quality {coverage, warnings}`, `model_version`, `disclaimer`. |
| `model3_classification/api/app.py`, `__init__.py` | FastAPI app. `POST /classify` returns 200, or 422 `INVALID_INPUT`. `GET /health` returns 200, or 503 if the model failed to load. The model loads at start-up (lifespan). `AQUAVIZ_MODEL3_DIR` overrides the model folder. |
| `model3_classification/tests/test_h12_level5.py` | 19 tests (§5). |
| `models/model3_h12_v1/model.joblib` | 193,770 bytes, SHA-256 `816469d8…a58b`. **Byte-identical when retrained** (`train` was run twice). |
| `models/model3_h12_v1/metadata.json` | Fields required by the brief: version, features in order, class order, dataset and SHA-256, label source, cutoff rule, training timestamp (+05:30), versions, Level 4 test metrics. Also: minimum-input rule, feature ranges, training counts by state, year and class, the reproduction record, and the forbidden-name check. |
| `models/model3_h12_v1/MODEL_CARD.md` | Generated. Covers purpose, scope, the model, Level 4 metrics against baselines, per-class and per-state limits, state confounding, and the disclaimer. |
| `reports/FINAL_MODEL_REPORT.md`, `reports/sih_slide_numbers.md` | Generated. Each slide number is listed with its source file and field. |
| `data/processed/h12_level5/golden_requests.json` | Git-ignored. Holds the 10 Level 4 rows and 10 v1 rows, with their requests and expected outputs. |

### The packaged model (from `metadata.json`)
- **Training data:** 367 BLOCK-years (2022: 93, 2023: 88, 2024: 122, 2025: 64), 146 blocks in 62 districts.
- **By class:** Safe 90, Semi-Critical 26, Critical 23, Over-Exploited 228.
- **By state:** MP 64 rows (Safe and Semi-Critical only), Odisha 18 (Safe only, none in 2025), Rajasthan 285 (all Critical and all Over-Exploited rows).
- **Level 4 test of this configuration** (fit 181 rows, test 64), macro-F1:

  | Method | Macro-F1 |
  |---|---:|
  | Model | 0.5583 |
  | Persistence | **0.8607** |
  | State-majority | 0.4661 |
  | Majority | 0.1923 |

  - Model Critical recall: 1 of 4.
  - **The packaged file includes these 64 rows, so it has no untouched test set.**

## 5. Tests performed and actual results
| Command (all under the network guard `sitecustomize.py`) | Result |
|---|---|
| `.venv_ml … unittest model3_classification.tests.test_h12_level5 -v` | Ran 19, **OK** |
| `.venv_ml … unittest discover -s model3_classification/tests -t .` | Ran 45, **OK** |
| `.venv … unittest discover -s model3_classification/tests -t .` | Ran 45, OK (34 skipped: no scikit-learn) |
| `.venv_ml … discover -s offline_followup/tests` | Ran 162, **OK** |
| `.venv_ml … discover -s offline_preparation` | Ran 22, **OK** |
| `.venv … discover -s tools/tests` | Ran 128: **3 failures, 1 error**, the same as Levels 3 and 4 (detail below) |
| `.venv tools/verify_m0.py` | **FAIL** (detail below) |
| `h12_level5_package train` (×2) | Level 4 reproduction 64/64. `model.joblib` SHA-256 identical across both runs. |
| uvicorn on 127.0.0.1:8765 | `/health` returned 200. `/classify` returned 200 OK for a golden request (Odisha, Safe 0.997), and 422 with 4 clear errors for an empty request. The server was stopped by PID. |
| `collect_rainfall.py --check-groundwater` | GROUNDWATER NOT ACTIVE, checked before `MILESTONES.md` was edited. |
| `scratchpad/fp.py data/checkpoints` | 29 files fingerprinted at the end. Level 5 code never opens a checkpoint. |

- **tools/tests failures:** 3 `test_m0_foundation` failures caused by `.venv_ml`, and the M1 `$RKM3CNG` error.
- **verify_m0 failures:**
  - the two `.venv_ml` checks already known: 348 files under `.venv_ml/` (more since the FastAPI install), and one non-UTF-8 joblib test file;
  - **new:** `models/model3_h12_v1/model.joblib` is flagged as a model artifact, because M12 is NOT STARTED;
  - `reports/level3_metrics.csv` is also listed as unexpected.

**Mutation check:**
- The v1 model differs from Level 4 on 1 of the 10 Level 4 rows (`Over-Exploited` → `Critical`).
- So the Level 4 reproduction test fails if the v1 file is served instead of the Level 4 fit.

**Network:**
- One approved PyPI install (D2): `fastapi==0.165.0`, `uvicorn==0.55.0`.
- It added 12 dependencies, most of them from pip's cache: annotated-doc 0.0.7, annotated-types 0.8.0, anyio 4.16.0, click 8.5.1, h11 0.16.0, idna 3.22, opentelemetry-api 1.46.1, pydantic 2.14.4, pydantic_core 2.50.5, starlette 1.10.0, typing-inspection 0.4.5, typing_extensions 4.16.0.
- `opentelemetry-api` is a dependency of fastapi 0.165. It emits a DeprecationWarning; nothing sends telemetry, and the guard logged no connection attempt.
- `config/requirements_ml.txt` was regenerated.
- No other network use.

## 6. Blockers and open items
1. **The M9–M12 status lines stay NOT STARTED.**
   - `tools/verify_m0.py` requires every milestone after `current_milestone` (M8) to stay NOT STARTED, and requires `training_status` to stay NOT STARTED.
   - `config/project.json` and `verify_m0.py` both carry another session's uncommitted ADR-0018 remediation.
   - `MILESTONES.md` therefore gained dated "Work done" notes, and the README table explains this.
   - Changing the statuses needs the remediation owner or the operator to update `current_milestone`, `training_status`, the M9–M12 statuses and the verifier together, which also clears the `model.joblib` finding.
2. **M11 independence is not met.** The same session ran M9, M10 and the 2025 test. The operator authorized Level 5 anyway.
3. **No untouched test.** The 2025 rows are used. The next fair test is the next official assessment (T ≥ 2026), with features from 1 April T-2 to 31 March T-1.
4. **Persistence dominates** (0.861 vs 0.558 on 2025). AquaViz should show the model beside the last published category.
5. **Upstream status:**
   - The Step 4 table is `BUILT_PENDING_INDEPENDENT_VERIFICATION`.
   - The top manifest says `training_blocked_until` "independent verification and acceptance of the Step 4 class-support report". Training proceeds under the operator's Level 3–5 approvals.
6. **Level 4 verification fixes not done here** (not in the Level 5 brief): E14-1 to E14-4 (wording) and G16-1/G16-2 (one-shot guard).
7. **Carried forward:**
   - the `.venv_ml` exemption in `verify_m0`;
   - the operator's written note on the Level 3 PyPI install. This Level 5 install is covered by D2.
   - the missing `$RKM3CNG`;
   - the uncommitted ADR-0018 remediation.

## 7. Next recommended action
- **Independent Level 5 verification** by a separate session. It should check:
  - re-run `train` (byte-identical `model.joblib`, 64/64);
  - run the tests;
  - review the validation and abstain behaviour;
  - check every number in the card and reports against its source.
- **Operator:** decide how M9–M12 statuses are recorded (§6, item 1).

## 8. Changes requiring independent review
- Every file in §4.
- **`.gitignore`:** three new exceptions so that the `model3_h12_v1` model files can be committed.
- **`config/requirements_ml.txt`.**
- **`MILESTONES.md`:** a note above the table, plus "Work done" lines in M9–M12. No status changed.
- **`README.md`:** this session's hunk only.
  - Content: a `.venv_ml` environment line; "Models: trained…" replacing "No model has been trained"; the *Model 3 classifier* section; the M9–M12 table note.
  - It was staged with `git apply --cached` from a patch made against `HEAD`. The other session's three uncommitted lines (42 M3 authorizations CLOSED; the OneDrive backup) are **not** in the commit, and stay as they were in the working copy.

### File hashes (SHA-256)
| File | SHA-256 |
|---|---|
| `model3_classification/src/predict.py` | `58a8bc88…aca53` |
| `model3_classification/api/app.py` | `525dccc7…5845e` |
| `model3_classification/tests/test_h12_level5.py` | `d323dced…650e5` |
| `models/model3_h12_v1/model.joblib` | `816469d8…a58b` |
| `data/processed/h12_level5/golden_requests.json` | `f7c58fd8…1f76` |

`h12_level5_package.py`, `metadata.json`, `MODEL_CARD.md` and the reports are regenerated by the commands above; take their hashes from the commit.
