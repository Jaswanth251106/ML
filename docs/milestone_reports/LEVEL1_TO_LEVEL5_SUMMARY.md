# AquaViz Model 3: what happened from Level 1 to Level 5

- **Period covered:** 2026-12-10, 21:10 IST, to 2026-12-11, 14:46 IST.
- **Written by:** the independent Claude Code verification session that verified all five levels. It did not implement any of them.
- **Sources:** the five implementation handoffs in `docs/handoffs/` and the five verification reports in `docs/milestone_reports/`. Every number here is taken from those reports, where it was recomputed from the files.
- **Status:** a summary for the operator. It changes no milestone status, and authorizes nothing.

---

## 1. The short version
- **The goal.** Predict the official four-class groundwater category of a BLOCK (Safe, Semi-Critical, Critical, Over-Exploited) one assessment ahead (horizon H12). The inputs are groundwater-level and rainfall data, for three pilot states: Madhya Pradesh, Odisha and Rajasthan. The rules are fixed by ADR-0017.
- **What exists now:**
  - three verified H12 datasets;
  - baseline and tuned models, evaluated honestly;
  - one chronological test on 2025, scored once;
  - a packaged model, `classification-h12-v1`, with a Python inference module, an HTTP API, a model card and generated reports.
- **The honest result:**
  - **The environmental models do not beat simply repeating the last published official category ("persistence").**
    - On the 2025 test, persistence scored macro-F1 **0.861**.
    - The packaged model's configuration scored **0.558**.
  - **In development the models never beat a one-line rule:** "predict the most common category in this state" (state-majority).
  - **Critical blocks are almost never recognised.**
- **Data safety held throughout:**
  - no raw observation or checkpoint was changed, except one authorized run record in Level 1;
  - no unapproved network access;
  - no forbidden (label-derived) feature was used;
  - no district appeared in both training and test.
- **Verification result:** every level got **CONDITIONAL PASS**, with no FAIL in any check from Level 2 onward. Level 1 had one FAIL: no off-disk copy of `data\raw`.
  - The conditions are mostly about the record: the milestone statuses, the `verify_m0` foundation check, wording errors and handoff times.
  - They are not about wrong numbers. Every model number reproduced exactly.

---

## 2. Timeline

| Time (IST) | Event | Commit / report |
|---|---|---|
| 12-10 21:10 | First commit of the workspace | `1d8e534` |
| 12-10 21:30–22:27 | **Level 1** implemented: secure and unblock | `18cd5c0` |
| 12-11 09:14–09:48 | Level 1 verified (round 2), including the uncommitted ADR-0018 remediation | `LEVEL1_VERIFICATION.md` |
| 12-11 ~09:25–10:09 | The Recycle Bin copy of the old project (`$RKM3CNG`) disappears. Not caused by any level. | noted in the Level 2 report |
| 12-11 09:59–10:27 | **Level 2** implemented: H12 datasets and EDA | `275a226` |
| 12-11 10:29–11:15 | Level 2 verified | `LEVEL2_VERIFICATION.md` |
| 12-11 11:01–11:06 | `.venv_ml` created (PyPI install); training approval file written 11:06:05 | `config/m9_training_approval.json` |
| 12-11 ~11:00–11:21 | **Level 3** implemented: baselines and first models | `7399280` |
| 12-11 11:24–11:41 | Level 3 verified | `LEVEL3_VERIFICATION.md` |
| 12-11 11:44:47 | **Level 4** selection rule committed, before any tuning | `708a366` |
| 12-11 11:48–12:31 | Level 4 nested cross-validation (42 min) | `logs/level4/cv/` |
| 12-11 12:34:00 | Level 4 selection and code committed | `ebf96af` |
| 12-11 12:34:06–12:34:41 | **The single 2025 scoring** | `logs/level4/test_scored.json` |
| 12-11 12:36:48 | Level 4 results, conclusion and handoff | `c8dffe9` |
| 12-11 12:40–13:31 | Level 4 verified (including a full 47-min CV re-run) | `LEVEL4_VERIFICATION.md` |
| 12-11 ~13:55–14:29 | **Level 5** implemented: final model, packaging and API | `d619cf2` |
| 12-11 14:30–14:46 | Level 5 verified | `LEVEL5_VERIFICATION.md` |

Nothing was pushed: `origin/main` is still at `18cd5c0`. The ADR-0018 remediation from Level 1 is still **uncommitted** in the working tree.

---

## 3. Level by level

### Level 1: Secure and unblock
- **Goal:** protect the collected data before any modelling, and clear the blockers left by data collection.
- **What was done:**
  - **Backup:** all 13 SQLite checkpoints were backed up to `data_backup/20261210T213657+0530`, and a copy was placed in the user's OneDrive folder.
  - **Abandoned run:** the stuck groundwater run 477 was marked ABANDONED. Exactly three columns changed: status, end time, notes.
  - **Operator decisions:** nine Step 3 and Step 4 decisions were recorded as approved by the operator (V3-D1, D3–D7, S4-D2, D3, D4). Three remain pending (V3-D2, V3-D8, S4-D1).
  - **Four data defects fixed and re-checked:**
    - robust GWL station QA (33,003 series);
    - rainfall duplicates;
    - leap-year handling;
    - the Rajasthan rainfall export: 17,258,005 rows, equal to the checkpoint. The five-state total is 57,565,887 rows.
  - **ADR-0018 remediation** (uncommitted): all 42 still-ACTIVE M3 collection authorizations were CLOSED, and the foundation verifier and tests were updated for the post-collection state.
- **Verification: CONDITIONAL PASS** (13 PASS, 3 CONDITIONAL, 1 FAIL).
  - **Confirmed:**
    - the backup is intact and logically equal to the live data. The only row-level difference is run 477, and the backup includes the 6,842 Kerala rainfall records held only in the write-ahead log;
    - the 42 closures are correct;
    - all test suites pass;
    - `verify_m0` and `verify_m1 --full` pass.
  - **FAIL:** `data\raw` (about 41 GB, 387,342 files) has **no copy off this physical disk**. The OneDrive copy covers only the checkpoints, and whether it has finished uploading cannot be confirmed from the machine.
  - **Other findings:**
    - the remediation has no handoff (`LEVEL1_REMEDIATION.md` is missing);
    - one rewritten test (group W) checks four records only by ID;
    - one assertion is dead (`== 36`);
    - the docstrings have small errors.

### Level 2: Build the training datasets
- **Goal:** turn the verified Step 3 and Step 4 outputs into model-ready H12 tables, following ADR-0017.
- **What was done:** three separate datasets were built (never pooled), with an EDA report:

  | Dataset | Rows | Safe / Semi-Critical / Critical / Over-Exploited | Blocks / districts | Features |
  |---|---:|---|---|---:|
  | PRIMARY (GWL + rainfall) | 233 | 78 / 17 / 12 / 126 | 130 / 62 | 16 |
  | GWL_ONLY (sensitivity) | 1,165 | 854 / 100 / 22 / 189 | 495 / 97 | 12 |
  | MANUAL_GE2 (variant: Manual ≥ 2 readings) | 367 | 90 / 26 / 23 / 228 | 146 / 62 | 16 |

  - Each row is one BLOCK and one target year (2022–2025).
  - Features come only from 1 April T-2 to 31 March T-1, so nothing after the prediction date is used.
- **Verification: CONDITIONAL PASS** (16 PASS, 2 CONDITIONAL, 0 FAIL).
  - **The rebuild is byte-identical.** All 30,005 feature values were recomputed with independent code, with 0 mismatches.
  - **The upstream Step 4 logic also reproduces:**
    - the station gate on 53,191 station-windows;
    - point-in-polygon assignment of 22,561 stations;
    - the selection of exactly 233 / 1,165 / 367 rows.
  - **Clean rules:** leakage dates are clean on all 1,765 rows; there is no forbidden feature; and each block maps to exactly one district.
  - **Findings:**
    - the EDA disclosed MANUAL_GE2's 2025 class counts for the first time, while saying they were "already published";
    - the variant gate accepts approval dates without a time zone, or in the future (Low);
    - the old project's Recycle Bin copy disappeared, so `verify_m1` now crashes.

### Level 3: Baselines and first models
- **Goal:** establish honest baselines and first models, without touching 2025.
- **What was done:**
  - **Environment:** an isolated `.venv_ml` (scikit-learn 1.10.0 and others), from one PyPI install that the operator approved. The training approval was recorded in `config/m9_training_approval.json`.
  - **Methods:** three baselines (majority, state-majority, persistence) and three models (logistic regression, random forest, gradient boosting).
  - **Evaluation:** 5-fold cross-validation grouped by district, on 2022–2024, per dataset.
  - **2025 sealed:** the 2025 rows were discarded at load time.
- **Result** (mean macro-F1 over 5 folds):

  | Dataset | State-majority | Best model |
  |---|---:|---:|
  | GWL_ONLY | **0.410** | random forest 0.372 |
  | PRIMARY | **0.494** | logistic regression 0.373 |
  | MANUAL_GE2 | **0.466** | gradient boosting 0.421 |

  - The models beat majority and persistence. In 2022–2024 persistence equals majority, because no row has a published prior.
  - **No model beat state-majority.** Critical was almost never recovered.
- **Verification: CONDITIONAL PASS** (13 PASS, 4 CONDITIONAL, 0 FAIL).
  - **Exact reproduction:** the outputs are byte-identical on re-run, and my independent refit reproduced every prediction.
  - **Metrics:** all 1,152 metric cells match.
  - **Seal:** the 2025 seal holds.
  - **Findings:**
    - `verify_m0` began failing because of `.venv_ml`;
    - the approval file was written after the PyPI install had run;
    - four wording errors (E13-1 to E13-4). All were fixed in Level 4.

### Level 4: Improve and validate
- **Goal:** tune and improve the models in development, fix a selection rule in advance, then test once on 2025.
- **What was done:**
  - **Rule first:** the selection rule and the one-shot protocol were committed **before** any tuning (`708a366`).
  - **Development search:** nested cross-validation (5 outer folds × 3 inner, grouped by district), with 12 candidates per dataset:
    - 2 model families: random forest and gradient boosting;
    - 3 imbalance strategies: balanced, none, oversampling;
    - 2 framings: nominal and ordinal.

    A binary Safe-vs-Stressed framing was also run, as information only.
  - **Selection,** with the rule applied by code:
    - GWL_ONLY: **no model**, because no candidate recovered any Critical row;
    - PRIMARY: `random_forest|oversample|ordinal`;
    - MANUAL_GE2: `hist_gradient_boosting|none|ordinal`.
  - **The 2025 test:** scored **once**, guarded by a marker file and by commit checks.
- **2025 result** (macro-F1):

  | Dataset (test rows) | Majority | State-majority | **Persistence** | Selected model |
  |---|---:|---:|---:|---:|
  | GWL_ONLY (362) | 0.205 | 0.413 | **0.867** | — |
  | PRIMARY (52) | 0.187 | 0.469 | **0.825** | 0.298 |
  | MANUAL_GE2 (64) | 0.192 | 0.466 | **0.861** | 0.558 |

  - Persistence (last published category, available for every 2025 row) won everywhere, by a wide margin.
  - **Explainability:**
    - the features partly encode the state: the state can be predicted from them with balanced accuracy 0.63–0.75;
    - MANUAL_GE2's top feature is the *number of monitoring stations*, which reflects monitoring density, not hydrology.
- **Verification: CONDITIONAL PASS** (15 PASS, 3 CONDITIONAL, 0 FAIL).
  - **CV reproduction:** the full 47-minute cross-validation re-run reproduced all 45 result files.
  - **Selection and outputs:** the selection, explainability, report and 23 figures are identical.
  - **2025 scores:** every one was recomputed from the saved predictions.
  - **Protocol order:** confirmed by commit and file times.
  - **Findings:**
    - one wrong sentence (E14-1: persistence's errors are not all adjacent-class);
    - handoff time errors (E14-2 to E14-4);
    - the one-shot guard depends on an uncommitted marker file and does not pin the code (G16-1, G16-2). These are still open.

### Level 5: Final model, packaging and integration
- **Goal:** package one model for use in the AquaViz dashboard, with clear limits.
- **What was done** (operator decisions D1–D3):
  - **D1:** MANUAL_GE2's configuration was chosen. This is a **post-hoc** choice, made after the 2025 results.
  - **D2:** one approved PyPI install of FastAPI and uvicorn.
  - **D3:** only this session's part of the README was committed.
  - **The model:** `models/model3_h12_v1/`, refitted on all 367 MANUAL_GE2 rows from 2022–2025, with the Level 4 hyperparameters unchanged. The model file is 193,770 bytes, SHA-256 `816469d8…a58b`.
  - **Inference module:** `predict.py`, with strict validation. Forbidden or unknown inputs are refused; it abstains for other states and for insufficient data; and it warns when the requested state never had that class in training.
  - **API:** a FastAPI app with `POST /classify` and `GET /health`.
  - **Generated documents:** the model card, `FINAL_MODEL_REPORT.md` and `sih_slide_numbers.md`.
- **Verification: CONDITIONAL PASS** (15 PASS, 3 CONDITIONAL, 0 FAIL).
  - **Reproduction:** retraining gives a byte-identical model; the Level 4 reproduction is 64/64; and the card and reports regenerate byte-identically.
  - **Inputs and API:** every validation, abstain and API behaviour checked out.
  - **Findings:**
    - the model card does not mention the post-hoc dataset choice (E14-1). The final report does.
    - `verify_m0` now also flags the committed model;
    - M9–M12 still read NOT STARTED while a model exists. The ADR-0018 owner and the operator must update them together.
    - the separate-session rule for M11 is not met: the same session tuned, selected and tested;
    - small handoff errors.

---

## 4. What the evidence supports, and what it does not

**Supported:**
- The datasets, models and metrics are exactly what the reports say. Every one was reproduced independently.
- The environmental features carry *some* signal: they beat the majority baseline, and Over-Exploited blocks have deeper groundwater.
- **Repeating the last published category is far more accurate** than any model built here: 0.83–0.87 macro-F1 on 2025.

**Not supported:**
- Any claim that the model beats persistence, or the state rule in development.
- Any Critical-recall claim. The 2025 tests held 2 and 4 Critical rows, and development had at most 19 per training fold.
- Any nationwide or operational accuracy claim. Only three pilot states were used, and only one test year.
- An untouched test of the packaged file. It was refitted on the 2025 rows; the next fair test is the next official assessment (target year 2026 or later).

**How to present it** (as the model card, README and slide file already say): a **screening estimate shown beside the last published official category, never instead of it, and not an official CGWB/GEC assessment**.

---

## 5. Data safety across all five levels

| Safeguard | Result |
|---|---|
| `data/raw` (387,342 files) | Unchanged from Level 1 to Level 5. The newest file is 2026-12-10 09:52:19. |
| `data/checkpoints` (29 files) | Identical by SHA-256, size and mtime across all verification sessions. The only change was the authorized run 477 record in Level 1. |
| Network | No unapproved access. Two disclosed PyPI installs (Level 3: ML stack; Level 5: FastAPI and uvicorn). Every verification re-run was network-guarded and logged 0 attempts. |
| Forbidden features (`official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, `future_*`) | Never used as predictors. The API refuses them. |
| District overlap | None, in any training/test split, outer or inner. |
| 2025 test set | Sealed in Levels 2–4 development. Scored once in Level 4. Used only for refitting and reproduction in Level 5, with no new score. |
| Legacy read-only projects | Never written. The Recycle Bin copy `$RKM3CNG` vanished on 12-11 morning, from outside these sessions. |

---

## 6. Everything still open

Ordered by importance. "Owner" says who has to act.

| # | Item | Owner | From |
|---|---|---|---|
| 1 | **Copy `data\raw` (about 41 GB) off this physical disk**, and confirm that the OneDrive checkpoint backup has uploaded. Free space on C:. | Operator | L1 |
| 2 | **Commit or settle the ADR-0018 remediation**, and write its missing handoff `LEVEL1_REMEDIATION.md`. Until this is done, `config/project.json`, `tools/verify_m0.py` and part of the README stay uncommitted. | Remediation owner + operator | L1 |
| 3 | **Fix the milestone record:** update `current_milestone`, `training_status` and the M9–M12 statuses, together with `verify_m0`. That means exempting `.venv_ml`, allowing `models/model3_h12_v1/`, and deciding on `reports/level3_metrics.csv`. This clears the `verify_m0` and `tools/tests` failures. | Remediation owner + operator | L3–L5 |
| 4 | **Model card:** state the post-hoc MANUAL_GE2 choice (L5 E14-1). Persistence-error sentence in the Level 4 conclusion (L4 E14-1). | Implementation owner | L4, L5 |
| 5 | **One-shot guard hardening for any future test:** refuse when the results file exists, and pin the code hash (G16-1, G16-2). | Implementation owner | L4 |
| 6 | **Independent verification of upstream Step 4.** The dataset status is still `BUILT_PENDING_INDEPENDENT_VERIFICATION`. Level 2's re-derivation covers the logic, but not as a formal Step 4 review. | Separate session | L1, L2 |
| 7 | **Written operator note on the Level 3 PyPI install,** whose approval record is dated after the install. | Operator | L3 |
| 8 | **Strengthen Level 1 test group W** (four C1 records checked only by ID), and remove the dead `== 36` assertion. | Implementation owner | L1 |
| 9 | **`verify_m1` should fail gracefully** when the vanished Recycle Bin copy is missing. Decide how M1 refers to it. | Implementation owner + operator | L2 |
| 10 | **Handoff accuracy:** in Levels 3, 4 and 5 the handoff's stated end time was later than its own commit. Smaller count and wording slips (E13-x, E14-2..4, L5 E14-2..4). | Implementation owner | L3–L5 |
| 11 | **Pending operator decisions:** V3-D2, V3-D8, S4-D1; L1-D1; the M3 open windows and orphaned R01/R02 rounds; deleting `data_backup/…_ABORTED_INCOMPLETE/`. | Operator | L1 |
| 12 | **Retire or fix the old `train_baseline.py`.** It does not apply the label-publication rule. | Implementation owner | L1 |

---

## 7. Process notes
- **Separate review held for verification, not for implementation.** One implementation session built Levels 2–5. Each level was then verified by this separate session. But the M11 requirement, that validation is run by someone other than the person who tuned the models, was not met: the same session tuned, selected and ran the 2025 test. The operator authorized it, and the reports record it.
- **The pre-committed rule worked.** Committing the selection rule before tuning made the 2025 test credible, and the verification could prove the order from commit and file times.
- **The rule had blind spots.** Persistence could not be measured in development, because no 2022–2024 row has a prior. And both selected models passed the Critical gate on a single hit. Both weaknesses were visible in advance, and the reports disclose them.
- **Verifier corrections.** My own Level 3 report needed two dated errata, both now in the file:
  - one recompute ran without the network guard. It made no network call.
  - one file flagged by `verify_m0` was a Level 3 output, not part of `.venv_ml`.

  My Level 1 and Level 2 reports each needed a time correction.

---

## 8. Document index

| Level | Implementation handoff | Verification report |
|---|---|---|
| 1 | `docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md`, `LEVEL1_RUN_477_ABANDONED.md` | `docs/milestone_reports/LEVEL1_VERIFICATION.md` (round 1 preserved as `LEVEL1_VERIFICATION_ROUND1_20261210.md`) |
| 2 | `docs/handoffs/LEVEL2_DATASET.md` | `docs/milestone_reports/LEVEL2_VERIFICATION.md` |
| 3 | `docs/handoffs/LEVEL3_BASELINES.md` | `docs/milestone_reports/LEVEL3_VERIFICATION.md` |
| 4 | `docs/handoffs/LEVEL4_IMPROVE_VALIDATE.md` | `docs/milestone_reports/LEVEL4_VERIFICATION.md` |
| 5 | `docs/handoffs/LEVEL5_PACKAGING.md` | `docs/milestone_reports/LEVEL5_VERIFICATION.md` |

**Key outputs:**

| Output | Location |
|---|---|
| Datasets | `data/processed/h12/step4_h12_20261210/` |
| Level 3–4 results | `reports/level3_results.md`, `reports/level4_results.md` |
| Selection rule | `reports/level4_selection_rule.md` |
| 2025 scores | `reports/level4_test2025.json` |
| Packaged model | `models/model3_h12_v1/` (with `MODEL_CARD.md`) |
| Final report | `reports/FINAL_MODEL_REPORT.md` |
| Slide numbers | `reports/sih_slide_numbers.md` |
