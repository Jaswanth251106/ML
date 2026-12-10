# Offline preparation inventory (2026-12-06)

Implementation session, **REVIEW PENDING**. Read-only on collectors, checkpoints and raw data. `MILESTONES.md` not edited
(it still lists M6-M12 as NOT STARTED although M6-M8 reports exist; its owner should reconcile).

## What already exists
| Area | Existing work | Status per its report |
|---|---|---|
| M6 labels | `level4_labels/` (collect, extract, merge, verification), `data/processed/groundwater_labels/` (12,523 four-state records, 55,562 nationwide), independent verification `data/audit/labels_nationwide/independent_verification/` | REVIEW PENDING; 7 wrapped-name defects (CGWB-BLOCK-2023) and RJ-2023 precedence open |
| M7 geography | `level4_geography/`, `data/processed/geography/` (LGD, Bharat Maps 2017 blocks, crosswalks, mapping readiness) | REVIEW PENDING |
| M8 features | `level4_features/` incl. `real/` builder, `data/processed/ml_features/real/` (Tier A 870, Tier B 1,735, GWL only) | REVIEW PENDING, EXPERIMENTAL |
| M9 baseline | `model3_classification/experiments/train_baseline.py` (gated; never fitted), `models/experimental_baseline/split_plan.json` | training NOT authorized |

## OCR: what the project actually holds
No OCR output or OCR tool exists in this project. `level4_labels/nationwide/extract.py` reads PDF text layers only and
records scanned pages as not extracted. In `official_document_inventory.csv`: text_status TEXT_LAYER 39, **PARTLY_SCANNED 73**,
NO_TEXT_LAYER 2; extraction EXTRACTED 72, NO_UNIT_TABLE_FOUND 27, SUMMARY_ONLY 7, NO_UNIT_TABLE_EXTRACTED 3,
NOT_EXTRACTED 3, NO_TEXT_LAYER 2. If OCR was run elsewhere, its location is unknown here; the intake below is ready for it.

## Added in this session (`offline_preparation/`, stdlib only, 22 tests pass)
`labels/evidence.py` (ladder + validators), `labels/run_validation.py`, `geography/hierarchy.py` (typed unit identity, join audit),
`integration/schema.py` (feature-table schema v1, ET gate, GWL reference guard, rainfall gap rule), `features/leakage.py`,
`modeling/{metrics,splits,preprocess,gates}.py`, `tests/test_offline_preparation.py`.

## Not done / dependent on collection
Rainfall and ET are unverified inputs; GWL features are NWDP-only today; no model fit (scikit-learn absent; training gate closed).
