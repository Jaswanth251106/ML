# AquaViz ML training readiness

Date 2026-12-06. REVIEW PENDING. **No model was trained.** Code: `offline_preparation/modeling/`.

## Candidates (installed packages only: numpy)
Majority class; state-majority comparator; logistic regression, random forest, histogram gradient boosting (planned in
`train_baseline.py`; need scikit-learn, which is not installed: a new dependency to justify and install in an isolated
environment after approval).

## Dataset schema
`aquaviz.m8.feature_table.v1`: identity (state, district, unit, type, year, label source), provenance, coverage, features,
target. Tier A (unit polygon) and Tier B (district approximation) stay separate.

## Current data (from `M8_REAL_FEATURE_READINESS.md`)
Tier A 870 examples (Safe 540 / SC 70 / Critical 25 / OE 235); Tier B 1,735 (741 / 200 / 109 / 685). GWL only (NWDP manual);
rainfall and ET rows: 0. Class is confounded with state (Odisha almost all Safe, Rajasthan mostly Over-Exploited).

## Evaluation strategy
Grouped spatial folds by district (no district or unit crosses a fold, `splits.grouped_folds`); temporal holdout by year;
preprocessing fitted on training rows only; baseline always reported beside every model. Report macro-F1, balanced accuracy,
per-class precision and recall with support, Critical and Over-Exploited recall, confusion matrix (`metrics.summary`).
Overall accuracy is not optimised; R^2 is not used. Class weights for imbalance, compared with unweighted.

## Required coverage
At least 30 examples per class in every training set and a holdout with each class present (`gates.class_representation`).
Today Tier A has 25 Critical in total and 0-9 per spatial fold: Critical recall cannot be estimated reliably.

## Blocking conditions (all must be PASS; missing evidence is UNKNOWN and blocks)
Labels validated; unit identity established; target date and horizon approved; GWL semantics verified; RF missing-period
handling verified; ET verified or excluded; geo-join quality documented; class representation; enough train and holdout
units; no unresolved leakage; baseline ready; operator approval (`config/m9_training_approval.json`).
Current state: labels (RJ-2023, unit type blanks), horizon and cutoff, rainfall and ET sources, class representation and the
operator approval are open.
