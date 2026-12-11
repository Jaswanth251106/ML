# Handoff Report — Level 7E: package v2 = persistence + change-risk score

## 1. Summary
- **Milestone ID:** Level 7E (M12 packaging, training phase).
- **Responsible session:** Claude Code implementation session (the same session as Levels 7C and 7D).
- **Role:** implementation.
- **Date and time:** 2026-12-11, IST (+05:30).
- **Resulting status:** **REVIEW PENDING.** Milestone statuses are unchanged; nothing was set COMPLETED.
- **Branch taken (brief step 1):** the Level 7D selected model **did not beat persistence in the rolling test**.
  - 2024 backtest: macro-F1 0.001 against persistence's 0.920.
  - 2025 (previously seen once): 0.867, equal to persistence.
  - So, as the brief requires, the package is **"persistence + change-risk score"**, not the selected model.
- **Model choice unchanged:** `random_forest|two_stage|none`.
  - It was refit, with the Level 7D inner grouped-CV tuning, on the 802 MP/OD/RJ rows whose own label was published by 2025-03-31 = C(2026).
  - Its stage 1 supplies the change-risk score.
  - The category returned is always the published prior. The model never overrides it.

## 2. What the package does (`models/model3_h12_v2/`: `model.joblib`, `metadata.json`, `MODEL_CARD.md`)
- **Version:** `classification-h12-v2-persistence-changerisk`. Model sha256 `87de77e56f46d93b6be04dd3bc0b341e8aa76deae8277efc58a52f6e89884951`.
- **Request:**
  - `geography`, `target_year`;
  - `prior` = {`category`, `assessment_year`, `available_date`}, or null;
  - `features` = the 26 numeric Level 7C v2 predictors. No station counts and no IMD columns.
- **Validation:**
  - A prior published after C(T) = 31 March T-1 is **refused (422)**. This enforces ADR-0019 D1.
  - Unknown keys, string numbers and bad categories are refused.
- **Output:**
  - `prediction` = the prior; `method` = `persistence`;
  - `change_risk` = P(category changes), from stage 1;
  - `most_likely_class_if_changed`;
  - coverage, warnings, `data_period`, and a not-official disclaimer.
- **Abstains:**
  - `ABSTAIN_NO_PUBLISHED_PRIOR` when no prior exists. It does not guess.
  - `ABSTAIN_OUT_OF_SCOPE` for any state other than MP/OD/RJ, including Kerala (Level 8A is not approved).
- **The change-risk score is unvalidated.** In Level 7D development the same model predicted 3 changes, none correct, and found 0 of 13 real changes. The card and every response say so.
  - Of the 10 golden rows, 9 have a risk of 0.01 or less and one has 0.71.
- **Training rows:**
  - 802 rows: 2022: 146, 2023: 180, 2024: 476.
  - 651 have a published prior; 13 of those changed category.
  - Classes: Safe 602, Semi-Critical 58, Critical 14, Over-Exploited 128.
  - 487 blocks in 97 districts.

## 3. Brief items

| Item | Done | Where |
|---|---|---|
| 1. Package per the rolling-test outcome | persistence + change-risk score; the outcome stated plainly in the card, the metadata `decision`, the README and both reports | `models/model3_h12_v2/`, `model3_classification/src/h12_level7e_package.py` |
| 1. `predict.py` and `/classify` updated for v2 | `ClassifierV2`, `load_classifier` (picks v1 or v2 from `metadata.json`), default package v2; API `version="2"`; v1 still served when `AQUAVIZ_MODEL3_DIR=models/model3_h12_v1` | `predict.py`, `api/app.py` |
| 2. v1 unchanged, marked SUPERSEDED | `model.joblib` and `metadata.json` byte-identical (sha checked before and after, and tested against commit `d619cf2`); only a delimited banner prepended to `MODEL_CARD.md` | `models/model3_h12_v1/MODEL_CARD.md` |
| 3. Card contents | post-hoc choices of every level; states and years; rolling test vs persistence (overall and per state, with accuracy); Critical support; not an official CGWB/GEC assessment | `models/model3_h12_v2/MODEL_CARD.md` |
| 4. Reports regenerated from result files only | accuracy next to macro-F1 and persistence in every metrics table | `reports/FINAL_MODEL_REPORT.md`, `reports/sih_slide_numbers.md` |
| 5. Tests, README, MILESTONES, handoff, commit, push | see §5 and §6 | this file |

**Post-hoc choices listed in the card:**
- **Level 5:** MANUAL_GE2 was chosen after the 2025 results, and v1 was refit on the test rows.
- **Level 7A:** ADR-0019 and the revised 2022 label date were decided with the 2025 results known.
- **Level 7D:** the design change came after the 7B row counts, plus the hash re-pin. The findings were written after the results.
- **Level 7E:** this packaging choice was made after the 7D results.

## 4. Other changes, and why

| File | Change |
|---|---|
| `model3_classification/src/h12_level5_package.py` | `MODEL_DIR = P.MODEL_DIR_V1`, because the default package moved to v2 and a v1 rebuild must still target v1 |
| `model3_classification/tests/test_h12_level6.py` | **v1 card:** the demo bundle is a Level 6 snapshot, so the card must now equal the bundle **after stripping the SUPERSEDED banner**; model and metadata stay byte-identical. **`predict.py`:** the bundle copy is compared with commit `30ff016` instead of the working copy. |
| `tools/verify_m0.py` | `MODEL_PACKAGE_DIRS` = v1 and v2. Each package must hold exactly the three files, with a model sha matching its metadata. Without this, verify_m0 failed on `models/model3_h12_v2/model.joblib`. |
| `README.md`, `MILESTONES.md` | Model section rewritten for v2. MILESTONES gains a Levels 7C–7E note at the top and work notes under M10–M12. **No status changed**, so `config/project.json` is untouched. |

## 5. Tests (actual results, 2026-12-11)

| Suite | Command | Result |
|---|---|---|
| Project | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t .` | **OK**: 139 tests, 1 skipped |
| Model 3 (Levels 3–7E) | `.venv_ml\Scripts\python.exe -m unittest discover -s model3_classification/tests -t .` | **OK**: 65 tests |
| Level 7C | `.venv_geo\Scripts\python.exe -m unittest discover -s level7c_features/tests -t .` | **OK**: 19 tests |
| Level 7D | `.venv_ml\Scripts\python.exe -m unittest discover -s level7d_model/tests -t .` | **OK**: 11 tests |
| Level 7B, 8A (other sessions' suites) | `.venv_geo ... -s level7b_more_data/tests`, `... -s level8a_kerala_review/tests` | **OK**: 13 and 5 tests |
| Foundation | `.venv\Scripts\python.exe tools\verify_m0.py` | **PASS** |

**What `test_h12_level7e.py` covers:**
- the prediction is always the prior, and the alternative class is never the prior;
- abstaining without a prior, and outside the pilot states;
- a prior dated after the cutoff is refused, and one dated exactly at the cutoff is accepted;
- strict validation;
- metadata: the selected candidate, no forbidden or station-count or IMD inputs, and the "did not beat persistence" flags;
- the card contains the required items;
- the 10 golden requests reproduce;
- the default loader returns v2, and v1 still loads;
- v1's `model.joblib` and `metadata.json` are identical to commit `d619cf2`;
- the v1 banner is present;
- the API serves v2 by default (health, OK, 422 for a late prior, abstain).

## 6. Commit and push
- **Committed:** Level 7C, 7D and 7E work by this session:
  - code, tests, configuration, reports, handoffs and the v2 package;
  - `README.md`, `MILESTONES.md`, `tools/verify_m0.py`.
- **Not committed (not this session's files):**
  - **Level 7B (another session):** `level7b_more_data/`, `config/level7b_imd_collection_plan.json`, `docs/handoffs/LEVEL7B_MORE_DATA.md`.
  - `level8a_kerala_review/tests/__init__.py`, which has a local modification not made by this session.
- **Consequence on a fresh clone:** `level7c_features/build_v2.py` imports `level7b_more_data.h12_extension` and cannot run until Level 7B is committed. Its dictionary test skips in that case.
  - The v2 package, `predict.py`, the API and the Level 7D code do not depend on Level 7B.
- **Data:** `data/`, `logs/` and the golden requests are git-ignored, as before. Tests that need them skip.

## 7. Open items for the operator and the verifier
1. **Independent verification** of Levels 7C, 7D and 7E. No milestone is COMPLETED.
2. **Commit the Level 7B files** (owner: the 7B session), so that `build_v2` runs on a clean clone.
3. **The change-risk score is unvalidated.** Validating it needs held-out rows with priors and real changes, which means the next official assessment.
4. **Carried over from 7C/7D:**
   - amend ADR-0019 decision 4 (the evaluation design);
   - rule on IMD publication dates (D3);
   - decide on a labelled post-hoc rerun of the two-stage fallback;
   - approve Level 8A (Kerala).
5. **The demo bundle (Level 6)** still demonstrates v1. Rebuilding it for v2 was not in the brief.
