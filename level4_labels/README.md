# Level 4 — official groundwater assessment labels (M6)

This package collects the official CGWB groundwater assessment categories for four states:
Madhya Pradesh, Odisha, Rajasthan and Tamil Nadu. It covers assessment years 2020, 2022, 2023,
2024 and 2025. It also records the printed Stage of Ground Water Extraction (%) wherever a
source prints it.

The package is independent of the groundwater, rainfall and ET collectors. It has its own
config, checkpoint, folders and log, and needs no dependency beyond the standard library. PDF
text comes from the xpdf `pdftotext` that is already installed (Git for Windows ships one).

## Commands
```powershell
# full run: crawl the catalogue, download (unchanged files are skipped), extract text, parse, report; also resumes
.\.venv\Scripts\python.exe -B level4_labels\collect_labels.py

# offline rebuild from the downloaded files
.\.venv\Scripts\python.exe -B level4_labels\collect_labels.py --steps extract report

# selected documents only, and status
.\.venv\Scripts\python.exe -B level4_labels\collect_labels.py --steps download text extract --only TN-2025
.\.venv\Scripts\python.exe -B level4_labels\collect_labels.py --status

# tests (offline)
.\.venv\Scripts\python.exe -B -m unittest discover -s level4_labels/tests -t .
```

## Configuration and storage
| What | Where |
|---|---|
| Config (documents, pacing, paths) | `config/label_four_state_config.json` |
| Original documents, with `.meta.json` (URL, HTTP headers, sha256, time) | `data/raw/official_groundwater_assessments/<doc_id>/` |
| Archived catalogue pages | `data/raw/official_groundwater_assessments/catalogue/` |
| Page text cache | `data/interim/official_groundwater_assessments/text/<doc_id>/` |
| Checkpoint (documents, records, requests) | `data/checkpoints/groundwater_labels.sqlite` |
| Labels and derived tables | `data/processed/groundwater_labels/` |
| Audit tables | `data/audit/m6/` |
| Run logs | `logs/groundwater_labels/` |

## Rules the code follows
- Network requests go only to `cgwb.gov.in` and `ingres.iith.ac.in`, with a 3-second pause.
  A 401, 403, 404 or 410 response is recorded and never bypassed. A file that is present with
  the same sha256 is not downloaded again. A changed upstream file is kept next to the old one.
- The official category is kept as printed in `category_original`. Only its spelling is
  normalized; it is never recomputed. Where the printed SOE falls in a different GEC band, the
  record is flagged `CATEGORY_DIFFERS_FROM_SOE_BAND(...)` and nothing else changes.
- Numbers are the printed decimal text, in ham.
- Columns are identified per page from the GEC identities:
  - extraction = irrigation + industrial + domestic;
  - SOE = extraction / extractable × 100;
  - extractable = recharge − natural discharge.
- When the identities can't be checked, the SOE is taken from the "Stage of" column position
  and flagged `SOE_BY_HEADER_POSITION_NOT_CROSS_CHECKED`. Otherwise no value is assigned.
- District-level tables are never used as unit labels, and a district category is never copied
  to its units.
- Rows that compare two years, total rows and prose lines are skipped and logged in the
  unresolved report.
- Duplicate rows inside one document are flagged in `duplicate_status`, not removed.
- National lists and state reports for the same state and year are both kept and compared in
  `cross_source_reconciliation.csv`.
- No boundaries or coordinates are produced, and no station is assigned to any unit.

**Leakage:** `stage_of_extraction_pct` and the resource values define the category. They must
not be used as predictors in the environmental-input classifier.

## Nationwide extension
All states/UTs, recent years 2020–2025 and the historical year 2017. The extension has its own CLI, config,
checkpoint and output folders; M6 files are read only. Handoff: `docs/handoffs/NATIONWIDE_LABEL_COLLECTION_REPORT.md`.
```powershell
.\.venv\Scripts\python.exe -B level4_labels\collect_nationwide_labels.py --status
.\.venv\Scripts\python.exe -B level4_labels\collect_nationwide_labels.py --steps extract merge
.\.venv\Scripts\python.exe -B -m unittest level4_labels.tests.test_nationwide -v
```
Outputs:
- `data/processed/groundwater_labels/nationwide/`
- `data/audit/labels_nationwide/`

Config: `config/label_nationwide_config.json`.
