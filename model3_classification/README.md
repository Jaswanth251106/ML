# Model 3 — Groundwater Status Classification

**Status:** M8–M12 are **NOT STARTED**. No features, models or results exist.

## Task
Supervised **four-class classification**: Safe, Semi-Critical, Critical, Over-Exploited, for
official assessment units across India.

## Supervised training requirement
- Labels come only from verified official GEC assessments (`gec_labels/`, M6).
- No labels are derived from environmental thresholds.
- Training waits for verified labels and matched features.

## Geographic matching
Groundwater stations, rainfall gauges and ET grids are matched to assessment units in M7,
using documented rules. Units without enough matched observations are excluded and reported.

## Temporal feature preparation
Features summarise 2020-onward observations before the assessment period, for example:
- Seasonal depth.
- Pre- and post-monsoon change.
- Trends.
- Rainfall totals.
- ET totals.

Features for a given assessment year use only data up to a documented cutoff, to avoid
leakage. Target-defining quantities (stage of extraction, extraction and recharge volumes) are
excluded.

## Independent evaluation
Report:
- Macro-F1.
- Balanced accuracy.
- Per-class precision and recall.
- Critical-class recall.
- Confusion matrix.

Evaluate on spatially held-out units, and chronologically held-out assessment years where
available. R² is not used. No accuracy claim is made until M11 independent validation.

## Layout
- `src/`: training and inference code (M9–M12).
- `tests/`: tests.
- `experiments/`: experiment definitions and notes. Run outputs are not in Git.
- Model artifacts: `models/`.
