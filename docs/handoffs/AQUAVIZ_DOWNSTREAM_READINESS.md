# AquaViz downstream readiness

Date 2026-12-06. REVIEW PENDING. See also `OFFLINE_PREPARATION_INVENTORY.md`.

## Existing completed work
M6 labels (55,562 nationwide, independently reviewed once), M7 geography mapping, M8 GWL-only feature build, gated M9 script.
All REVIEW PENDING; none COMPLETED.

## Implemented this session
`offline_preparation/` (22 tests passing): label evidence ladder and validators (run on 12,523 four-state records),
typed-unit join audit, feature-table schema v1 with ET gate / GWL reference / rainfall gap rules, leakage guards,
metrics, grouped and temporal splits, train-only preprocessing, readiness gates.

## Data-quality concerns
- No OCR output exists; 73 label PDFs are partly scanned and their scanned pages were not read.
- Unit type blank for 78% of four-state label records; no official unit IDs.
- Rajasthan 2023 prints stages and categories that disagree (RJ-2023); 7 wrapped-name defects; boundary rounding at 70/100.
- Class balance is confounded with state; Critical has 25 Tier A examples.
- ET unit and meaning unverified; rainfall not yet in features.

## Collection-dependent
GWL (India-WRIS) export and semantics check; rainfall completion and gap audit; ET meaning check; rebuilding M8 with all three
inputs; any model fit.

## Next steps
1. Decide OCR: locate prior OCR output or authorize an OCR tool for the 75 documents. 2. Operator decisions: RJ-2023 precedence,
TN taluk vs firka, cutoff and horizon, label/mapping snapshots. 3. After collection: freeze snapshots, rebuild M8, evaluate
gates (`modeling/gates.py`), independent review, then training only with the approval file.
