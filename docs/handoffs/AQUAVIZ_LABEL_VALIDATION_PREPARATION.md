# AquaViz label and OCR validation preparation

Date 2026-12-06. REVIEW PENDING. Code: `offline_preparation/labels/`. Output: `data/audit/offline_preparation/`.

## OCR output inventory
None found. Labels come from PDF text layers (see inventory report). 73 documents are partly scanned and 2 have no text
layer; their scanned pages contributed nothing. Any OCR output must enter with `extraction_method` containing "OCR"; each
such record is then flagged `OCR_SOURCED` (REVIEW) and cannot pass SOURCE_CHECKED without a page check.

## Existing structured labels (reused, not changed)
`data/processed/groundwater_labels/by_state_year/*.csv`: record id, state, district, unit name/type/id, year, official
category, printed stage and resource figures, source document/page/URL/publication date/SHA-256, extraction status,
duplicate status. Independent verification: `verified_label_eligibility.csv` (33,459 VERIFIED_FOUR_CLASS nationwide).

## Evidence ladder
TRANSCRIBED -> STRUCTURALLY_PARSED -> SOURCE_CHECKED -> INDEPENDENTLY_VERIFIED -> APPROVED_FOR_TRAINING. A rung is never
inferred from clean validators: source-check, independent and approval ids come from outside (source-row check, the
independent verification file, the operator). APPROVED_FOR_TRAINING is not granted by any code here.

## Checks implemented
Missing fields; bad year; invalid class name; non-numeric/implausible stage; OCR-confusable letters in numbers; printed
stage vs printed category (GEC-2015 thresholds, used to test, never to label); extraction/extractable vs printed stage
(catches transcription errors); duplicates and conflicting categories (listed, never resolved); district spelling variants;
missing unit type/ID; exceptional categories kept apart (Saline).

## Run on the four states (12,523 records, finalized files only)
| Result | Count |
|---|---:|
| Four-class / Saline (preserved apart) | 12,309 / 214 |
| Ladder: INDEPENDENTLY_VERIFIED / SOURCE_CHECKED / STRUCTURALLY_PARSED | 5,992 / 2,549 / 3,982 |
| UNIT_TYPE_NOT_STATED (78%) | 9,816 |
| NO_OFFICIAL_UNIT_ID (all) | 12,523 |
| STAGE_CATEGORY_INCONSISTENT | 10 |
| STAGE_ARITHMETIC_MISMATCH | 1 (OD-2024 p219 l31: 45.34 printed, 57.96 computed) |
| CONFLICTING_CATEGORIES (records) | 11 |
| DUPLICATE_RECORD (records; mostly the same unit in a national list and a state report) | 3,621 |
| DISTRICT_SPELLING_VARIANTS | 153 |

## Unresolved source conflicts and review list
Per-record list: `label_validation_findings.csv`. Known open items from earlier reviews: RJ-2023 precedence (several RJ-2023
rows print stages of 119-339% under "Semi-Critical"), 7 wrapped-name defects in CGWB-BLOCK-2023, 5 conflicts awaiting
decision, 5 quarantined. Boundary cases (stage exactly 70.0 or 100.0 printed in the next class) need a rounding decision.
Nothing was changed or resolved.

## Readiness for training
Not ready: no record is APPROVED_FOR_TRAINING; operator decisions on RJ-2023, label snapshot and the unit-type blanks are open.
