# ALL-INDIA Level 4: selection rule (committed before any tuning)

Operator brief: ALL-INDIA Level 4 "Improve, validate and test once", 2026-12-12. `allindia_l4/run.py` applies this rule
by code. Every command refuses unless this file is committed, unchanged in the working copy, and pins the code and
table hashes below. The CV command refuses once a selection exists. The test command refuses once it has been
started.

## Pins

- Code hash (`allindia_l4.run.code_sha`, over `allindia_l4/run.py`, `allindia_l3/run.py`, `allindia_l2/rules.py`,
  `level7d_model/model_v2.py`, `offline_preparation/modeling/metrics.py`, `offline_preparation/modeling/splits.py`):
  `d7efde21dec9e732e3d580e2bf6d669828bac8ec6de9e2b333de11240ea7cb7e`
- `TIER_A.csv.gz`: `06aa94e275ae0aebde42bb3602441417774f14596bd4cfaf9140f15a7cc209ff`
- `TIER_B.csv.gz`: `e18aefd20261a5afdaaa98ed085f27761de51311c59c1ec73052149c17094024`

## Data

- Development: target years 2022–2024 of each tier table, four-class rows only (Saline excluded).
- 2025 rows are never read before the one-shot test. The loader drops them after reading only their year field.
- Tiers A and B are tuned, selected and tested separately. They are never pooled.

## Candidates (per tier, in this fixed order)

The two best Level 3 families on Tier A were `rf_direct` (0.661) and `hgb_direct` (0.651). Tier B tied across all
methods, so the same two families are used there. Each family runs with three imbalance options:

1. `rf|balanced`
2. `rf|none`
3. `rf|oversample`
4. `hgb|balanced`
5. `hgb|none`
6. `hgb|oversample`

- `balanced` = class weights. `none` = no weighting. `oversample` = random oversampling of every class to the
  largest class count, inside the training data of each fit only. This is `allindia_l4.run.Oversampled`;
  imbalanced-learn is not installed, and no network install was made.
- Every candidate is a sklearn Pipeline: median imputer with missing indicators, one-hot for
  `prior_published_category` and `state_categorical`, then the classifier. The predictors are the 35 of the Level 2
  manifest. Seed 20261212.
- Search: `RandomizedSearchCV`, at most 30 settings per candidate (the Level 7D grids), scoring macro-F1.

## Validation

Nested CV grouped by `district_lgd_code`:
- outer 5 folds (`level7d_model.model_v2.grouped`, seed 20261212);
- inner 3 grouped folds within each outer training set, for tuning.

The baselines (majority, state-majority, persistence, SoE-trend rule) are scored on the same outer folds.

**Change-risk calibration.** Change risk = 1 − P(prior class).
- It is calibrated on inner out-of-fold scores of the tuned setting: isotonic when those rows hold at least 50
  changes, sigmoid (Platt) with fewer, none when only one outcome occurs.
- It is applied to the outer test fold.
- Reported: Brier score (raw and calibrated) and a reliability plot (10 bins).

## Metric and selection

- **Primary:** mean outer macro-F1 per tier.
- **Ranking:** mean outer macro-F1, then mean outer change PR-AUC (the secondary metric; NaN ranks last), then the
  fixed order above.
- **Selection:** the top-ranked candidate is selected only if its mean outer macro-F1 is **strictly greater than
  BOTH** persistence and the SoE-trend rule. Otherwise, a tie included, **persistence is selected**.
- **Reporting minimums:** Critical recall is reported only where at least 30 Critical rows are scored. Change
  precision, recall and PR-AUC are reported only where at least 50 true changes are scored. Below that, the number is
  shown as "n < minimum".

## One-shot 2025 protocol

1. `select` writes `reports/allindia_l4_selection.json` (never overwritten). `explain` runs on development rows only.
2. `test` writes a start marker first and refuses if the marker or the results exist.
3. Per tier, the selected candidate is refit on every 2022–2024 row whose label was published on or before
   C(2025) = 31 March 2024 (`label_availability`), tuned with 3 inner grouped folds. If persistence is selected,
   nothing is refit, and **no non-selected candidate is scored on 2025**.
4. The 2025 rows are read once and scored once: the selected model next to majority, state-majority, persistence and
   the SoE-trend rule (all fitted on the same fit rows). Reported per tier, per state and per class: accuracy,
   macro-F1, balanced accuracy, per-class precision/recall, change precision/recall/PR-AUC.
5. SEALED rows (every state except MP/OD/RJ, Kerala included) are the test. MP/OD/RJ 2025 rows were already scored once in the
   earlier three-state Level 4 (2026-12-11), so they are reported separately as "seen once".
6. Nothing is re-run after the test. A failed test run is reported as failed, not repeated.
