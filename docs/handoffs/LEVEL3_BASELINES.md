# Handoff Report — Level 3: Baselines and first models

## 1. Summary
- **Milestone ID:** Level 3 (operator roadmap "Baselines and first models"). It builds on the Level 2 datasets of commit `275a226`.
- **Responsible session:** Claude Code implementation session. It also implemented Level 2. It did not verify Level 2 and verifies nothing here.
- **Role:** implementation
- **Date and time:** 2026-12-11, about 11:00–11:21 IST (+05:30) (corrected, E13-4: the commit was at about 11:21)
- **Authorization:** the operator (Jaswanth) approved Level 3 training and the isolated `.venv_ml` install on 2026-12-11.
- **Resulting status:** **DONE — REVIEW PENDING.**
  - Baselines and three models were evaluated on target years 2022–2024 with 5-fold district-grouped CV, per dataset.
  - **No model was saved.**
  - The 2025 test set stays sealed.
- **Gates still open:**
  - The Level 2 verification (`docs/milestone_reports/LEVEL2_VERIFICATION.md`, CONDITIONAL PASS) states "This report does not authorize training". It listed a sealed-test protocol and other items before M9.
  - The operator approved training directly (ADR-0013 lets the operator decide).
  - The brief's rule ("rows with target_year 2025 must not be read by any training or evaluation code in this level") is enforced in code and tests (§3.2). A full written sealed-test protocol, as the verifier asked, is still open (§7).

## 2. Result (honest summary; full tables in `reports/level3_results.md`)
- **Persistence.** It equals the majority baseline everywhere: 0 of the 803 / 181 / 303 development rows have a publication-gated prior, so all of them get the training-fold majority.
- **Against majority and persistence:** all 3 models beat them in macro-F1 in every dataset, in 5 of 5 folds. The gains are +0.0948 to +0.2173.
- **Against state-majority:** **no model beats it** on average in any dataset, in either macro-F1 or balanced accuracy.

| Dataset (dev rows) | State-majority macro-F1 | Best model macro-F1 | Paired difference | Folds won |
|---|---|---|---:|---:|
| GWL_ONLY (803) | 0.410 ± 0.077 | Random forest 0.372 ± 0.037 | −0.0385 | 1/5 |
| PRIMARY (181) | 0.494 ± 0.066 | Logistic regression 0.373 ± 0.075 | −0.1215 | 0/5 |
| MANUAL_GE2 (303) | 0.466 ± 0.025 | Gradient boosting 0.421 ± 0.080 | −0.0456 | 1/5 |

**Where the models fail:**
- **Critical.**
  - Only logistic regression recovers any Critical rows: 3/14, 2/10 and 4/19, at precision about 0.02–0.09.
  - Random forest and gradient boosting recover 0 Critical rows on GWL_ONLY and PRIMARY, and 1/19 each on MANUAL_GE2.
  - Every training fold has fewer than 30 Critical rows (`gates.class_representation` BLOCKED).
- **Semi-Critical:** almost never recovered.
- **Over-Exploited:** models score below state-majority on recall.
- **Rajasthan:** no method exceeds about 0.33 macro-F1. The models do not separate Semi-Critical, Critical and Over-Exploited within Rajasthan.
- **Only consistent gain:** Madhya Pradesh on GWL_ONLY, where gradient boosting beats state-majority by +0.0830 (5/5 folds) and random forest by +0.0878 (3/5).
- **Scope of the claims:** this is spatial evaluation on three pilot states. It makes **no chronological, operational or nationwide claim**.

## 3. What was built

### 3.1 Environment and approval
- **`.venv_ml`:** created from `.python313` (the same base as `.venv` and `.venv_geo`). `.venv` is unchanged.
- **Packages:** `pip install --no-cache-dir scikit-learn pandas numpy matplotlib joblib`. This PyPI download is the only network access of Level 3, and the operator approved it.
- **Resolved versions** are pinned in `config/requirements_ml.txt`: scikit-learn 1.10.0, pandas 3.1.2, numpy 2.5.5, matplotlib 3.11.2, joblib 1.6.0, scipy 1.18.1, and others. pandas and joblib are installed as approved but not used by the code.
- **`.gitignore`:** new rule `/.venv_ml/`.
- **`config/m9_training_approval.json`:**
  - `approved_by` "Jaswanth (operator)", date `2026-12-11T11:06:05+05:30`;
  - `label_snapshot_approved`, `mapping_snapshot_approved` and `cutoff_approved` all true;
  - the SHA-256 of each Level 2 table, re-verified against the build manifest before writing;
  - scope, the sealed-test rule, and `recorded_by` (this session, entering the operator's written instruction).

### 3.2 Code: `model3_classification/src/h12_level3.py`
- **What it reuses** from `offline_preparation/modeling`: `splits.grouped_folds` and `splits.check_no_group_overlap`, `metrics.summary`, and `gates.class_representation`.
- **What it leaves alone:** `train_baseline.py`. It reads the old M8 cohort, and the verifier said it must not be used for ADR-0017 evaluation.
- **`load_dataset()`:**
  - checks the approval (three flags, approver, dataset SHA-256);
  - reads predictors only from the manifest's `design_predictors` (Level 2 verification, item 3);
  - **seals 2025:** each CSV record's `target_year` is read first, and a 2025 record is discarded before any other field is accessed. Only the number discarded is kept: 362 / 52 / 64;
  - refuses any year outside 2022–2024.
- **`assert_unsealed()`** is called by `make_folds`, `baseline_predictions` and `evaluate_dataset`. It raises `SealedTestViolation`.
- **Folds:** 5 folds from `grouped_folds(district_lgd_code, seed 20261204)`. District overlap is checked in every fold (0), and the folds must partition the rows.
- **Baselines** (fitted on the training fold):
  - majority;
  - state-majority (falls back to the majority when a state is absent: 0 rows);
  - persistence (the prior if present, otherwise the majority; the number of fallback rows is reported).
- **Pipelines** (all preprocessing inside; cloned and fitted per training fold; `random_state` 20261204):
  - LogisticRegression: SimpleImputer(median, `add_indicator=True`) + StandardScaler + LogisticRegression(`class_weight='balanced'`, `max_iter=2000`);
  - RandomForest: SimpleImputer(median, `add_indicator=True`) + RandomForestClassifier(500, balanced, `min_samples_leaf=2`). The imputer is my choice, kept for consistency with the logistic regression;
  - HistGradientBoosting: HistGradientBoostingClassifier(balanced), which handles NaN natively.
- **Metrics:** `metrics.summary` per fold, overall and per state. Mean and sample std across folds, with the number of folds in which each metric is defined. Confusion matrices are summed over the test folds.
- **Not modified:** `train_baseline.py` and `offline_preparation/*`.

### 3.3 Outputs
| Path | SHA-256 | Tracked |
|---|---|---|
| `reports/level3_results.md` | `8fdf0b84…1d12` | yes |
| `reports/level3_metrics.csv` (1,152 rows: dataset × model × scope × metric, with mean, std, n_folds, per_fold) | `06fd5d6e…f385` | yes |
| `reports/level3_summary.json` (fold composition, sealed counts, summed confusion) | `2c8f1ffa…184f` | yes |
| `reports/level3_conclusion.md` (hand-written; embedded in the results) | `cc5903de…d850` | yes |
| `reports/figures/level3/*.png` (18 confusion matrices) | — | yes |
| `data/processed/h12_level3/oof_predictions_{gwl_only,primary,manual_ge2}.csv` | `3034cd6d…0ee1d`, `86abf767…ece0`, `eb99944d…d541` | no (data) |
| `logs/level3/*` (run logs, hashes, test logs) | — | no |

**Reproducibility.** A second full run gave a byte-identical metrics CSV and out-of-fold files (`sha256sum -c logs/level3/run1_hashes.txt`: OK).

## 4. Files created and modified
| Path | SHA-256 | Change |
|---|---|---|
| `model3_classification/src/__init__.py`, `model3_classification/src/h12_level3.py` | `15e72436…e1f6` | new |
| `model3_classification/tests/__init__.py`, `model3_classification/tests/test_h12_level3.py` | `f79d3948…1a0f` | new, 13 tests |
| `config/m9_training_approval.json` | `9df3aca0…2c1c` | new |
| `config/requirements_ml.txt` | `9990d92c…8a` | new |
| `.gitignore` | — | `+/.venv_ml/` |
| `reports/level3_*`, `reports/figures/level3/*` | §3.3 | new |
| `docs/handoffs/LEVEL3_BASELINES.md` | — | this report |

No file was removed. `MILESTONES.md`, `config/project.json` and README are not changed: they hold the uncommitted ADR-0018 remediation.

## 5. Commands executed
```text
.python313\python.exe -m venv .venv_ml ; pip install --no-cache-dir scikit-learn pandas numpy matplotlib joblib -> OK
.venv_ml\Scripts\python.exe -B -m model3_classification.src.h12_level3        (network guard) -> exit 0
   GWL_ONLY 803 dev / 362 sealed discarded; PRIMARY 181 / 52; MANUAL_GE2 303 / 64
second identical run                                                           -> byte-identical metrics and OOF
mutation check: loader reading sealed fields before the year check             -> spy test FAILS (as intended)
```

## 6. Tests performed and actual results
All runs used the `sitecustomize.py` network guard. Logs are in `logs/level3/`.

| Suite | Result | Notes |
|---|---|---|
| `model3_classification/tests` (.venv_ml) | **Ran 13, OK** | sealed loader; spy (no field of a 2025 record read beyond `target_year`); refusal of 2025 rows in folds, baselines and evaluation; approval gate; folds; baselines; pipeline spec; determinism; real-data seal |
| `model3_classification/tests` (.venv) | Ran 13, OK (2 skipped: need scikit-learn) | |
| `offline_followup/tests` | **Ran 162, OK** | |
| `tools/tests` | **Ran 128: 3 FAIL caused by `.venv_ml`, 1 flaky FAIL, 1 ERROR (pre-existing)** | see below |
| `tools/verify_m0.py` | **FAIL** (2 checks, both `.venv_ml`) | see below |

**`tools/tests` and `verify_m0` failures:**
1. **`test_m0_foundation`** (`test_no_collected_data_in_project`, `test_python_sources_compile`, `test_verify_m0_reports_pass`) and **`verify_m0`**:
   - They flag 343 binary or data files inside `.venv_ml/Lib/site-packages`, and one joblib test file that is not UTF-8.
   - The cause is that the uncommitted ADR-0018 version of `tools/verify_m0.py` exempts only `.venv` and `.venv_geo`.
   - **Fix:** a one-line exemption, `.venv_ml`, next to `GEO_VENV`.
   - **I did not make it.** `verify_m0.py` carries another session's unverified, uncommitted remediation, and editing or committing it would mix the two.
   - Its owner, or the operator, should add the exemption when the remediation is committed.
2. **`test_rainfall_and_et_run_concurrently_and_share_the_pacer`:** a timing flake (the ET child made no progress before the timeout under load). It passed 3 of 3 runs on its own.
3. **`test_m1_audit…retry_after`:** the Recycle Bin copy of `E:\classification model` (`$RKM3CNG`) is gone, as reported in Level 2. This is unchanged and not caused by Level 3.

## 7. Blockers and open items
1. **Sealed-test protocol (Level 2 verification, item 1).** The brief's rule is enforced, but a written protocol is still missing. It should cover:
   - who may compute what on 2025, and when;
   - a single pre-registered evaluation;
   - whether 2025 class counts may be shown;
   - acknowledgement of the MANUAL_GE2 2025 counts disclosed in Level 2.
2. **`verify_m0` exemption for `.venv_ml`** (§6). It needs the remediation owner or the operator.
3. **Level 2 verification items not done here:**
   - E3-1 wording ("already published") in `tools/level2_dataset_report.py` and `reports/level2_eda.md`;
   - `verify_m1.py` graceful failure;
   - `approved_on` offset and future-date validation;
   - the missing `$RKM3CNG`;
   - the Level 1 §J items;
   - the upstream Step 4 verification.
4. **Class support:** Critical has fewer than 30 rows in every training fold, and only 0–8 per test fold (corrected, E13-3). Semi-Critical is also under 30 in PRIMARY and MANUAL_GE2. No Critical recall here is a reliable estimate.

## 8. Pending tasks
- An independent verification of Level 3 by a fresh session.
- The operator's decision on the next experiment. Options (not done):
  - test whether the features add information *within* a state (models with state indicators, compared against state-majority);
  - a coarser target;
  - only then, one pre-registered 2025 evaluation.

## 9. Next recommended action
1. A fresh session verifies Level 3:
   - rerun `.venv_ml\Scripts\python.exe -B -m model3_classification.src.h12_level3 --out-dir <scratch> --oof-dir <scratch>` and compare the hashes in §3.3;
   - recompute the baselines independently from the out-of-fold CSVs;
   - re-check the seal.
2. The operator writes the sealed-test protocol and decides how to handle `verify_m0`.

## 10. Changes requiring independent review
- `model3_classification/src/h12_level3.py`, in particular:
  - the seal in `load_dataset`;
  - the per-fold fitting;
  - the metric aggregation (macro over the classes present per fold; sample std).
- `config/m9_training_approval.json`, as recorded on the operator's instruction.
- The conclusion text in `reports/level3_conclusion.md`, checked against the numbers.
