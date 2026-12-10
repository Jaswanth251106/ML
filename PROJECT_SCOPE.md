# Project Scope — AquaViz Model 3

## ML objective
Supervised multiclass classification of official groundwater stress categories:
**Safe, Semi-Critical, Critical, Over-Exploited**. The inputs are nationwide environmental
observations (groundwater level, rainfall, evapotranspiration) aggregated to official
assessment units. The targets are verified official GEC labels for those units.

## In scope
- Nationwide collection of groundwater level (manual and telemetry kept separate), rainfall and
  evapotranspiration from 2020-01-01.
- Collection and validation of official GEC assessment-unit labels, with provenance.
- Matching stations and grids to assessment units (states differ: block, mandal, taluk, firka,
  watershed and so on).
- Cleaning, quality control and temporal feature engineering.
- Baseline and improved classifiers, with independent evaluation.
- Packaging the validated model for integration with AquaViz.

## Out of scope
- Model 1 (groundwater level forecasting) and Model 2 (recharge estimation).
- Creating labels from environmental thresholds, or any label not traceable to an official
  assessment.
- Using official extraction-stage values, or other quantities that directly define the class,
  as predictor features in the environmental-input classifier.
- Modifying the older AquaViz projects (`E:\Aqua`, `E:\MODEL`, `E:\classification model`).
- Deployment infrastructure beyond packaging (M12).

## Geographic coverage
India: all states and union territories available from the relevant official sources.
Actual coverage for each source is **UNKNOWN** until measured by that source's coverage audit.

## Temporal coverage
- Start: **2020-01-01**.
- End: the latest observation each source actually provides. Sources are not assumed to share
  an end date.
- Labels: the official GEC assessment years available (for example 2020, 2022, 2023, 2024,
  2025; to be verified in M6). Features for a label year must use only data that would have
  been available for that assessment.

## Official label requirement
Every training label must be traceable to an official GEC publication or dataset, with this
provenance recorded:
- Source document.
- Assessment year.
- State.
- Unit type.
- Unit name or code.

Unmatched units are excluded and reported. They are not guessed.

## Expected high-level outputs
1. Raw nationwide datasets with coverage audits (groundwater, rainfall, ET).
2. A verified GEC label table with provenance.
3. A unit-level feature table with a documented feature dictionary.
4. Baseline and improved classifiers with an evaluation report (macro-F1, balanced accuracy,
   per-class precision and recall, Critical-class recall, confusion matrix, geographic and
   chronological generalization).
5. A packaged model with metadata and an independent validation report.

## Known uncertainties
- Source API behaviour (coverage, pagination, rate limits, agency naming) must be verified
  before collection.
- Station density and telemetry availability vary widely by state.
- Assessment-unit boundaries change between assessment years. District and unit names have
  spelling variants.
- Unit conventions differ (for example, depth below ground recorded as positive by one agency
  and negative by another).
- Class imbalance: Safe units dominate nationally.
- Environmental inputs may explain only part of the class, because extraction (demand) is
  not directly observed.
