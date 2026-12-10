# Handoff Report — M6: Official GEC Label Collection (four states)

## 1. Summary
- **Milestone ID:** M6
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date and time (local, with UTC offset):** 2026-12-04 00:15 +05:30
- **Resulting milestone status:** REVIEW PENDING (proposed). `MILESTONES.md` still shows NOT
  STARTED. The groundwater collector (PID 27900) reads project status files while it runs, so
  status files were not edited (see section 8).
- **Scope:**
  - States: Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu.
  - Assessment years 2020–2025. Official assessments found: 2020, 2022, 2023, 2024, 2025. No
    2021 assessment was found.
  - Sources: CGWB repository (cgwbpnm), category "Resource Assessment", 232 catalogue items.
    IN-GRES was unreachable.
- **Outcome:** PARTIALLY COMPLETE. Source gaps are documented in section 7.

## 2. Files created
| Path | Purpose |
|---|---|
| `config/label_four_state_config.json` | States, years, pacing, allowed hosts, 25 documents, category definitions |
| `level4_labels/__init__.py`, `level4_labels/src/__init__.py`, `level4_labels/tests/__init__.py` | Package markers |
| `level4_labels/collect_labels.py` | CLI (catalogue, download, text, extract, report); resumable; `--only`, `--status` |
| `level4_labels/src/label_registry.py` | SQLite checkpoint `data/checkpoints/groundwater_labels.sqlite` (documents, records, unresolved, requests) |
| `level4_labels/src/official_sources.py` | Paced fetcher with host allow-list; catalogue crawl; download with sha256 and skip-if-unchanged |
| `level4_labels/src/pdf_text.py` | Page text via the existing xpdf `pdftotext -table`; cache keyed by sha256 |
| `level4_labels/src/label_normalizer.py` | Category spelling, number text, name keys, GEC band (used for flags only) |
| `level4_labels/src/assessment_extractor.py` | National list parser and state-report unit-table parser |
| `level4_labels/src/coverage_report.py` | Labels CSV, partitions, SOE table, unit reference, audit tables |
| `level4_labels/tests/test_labels.py` | 10 offline tests |
| `level4_labels/README.md` | Commands, storage and rules |
| `data/raw/official_groundwater_assessments/**` | 25 original documents with `.meta.json`; archived catalogue pages (217 MB) |
| `data/interim/official_groundwater_assessments/text/**` | Page text cache (22 MB) |
| `data/checkpoints/groundwater_labels.sqlite` | M6 checkpoint (separate from all collector checkpoints) |
| `data/processed/groundwater_labels/official_labels.csv` | 12,523 unit-level label records |
| `data/processed/groundwater_labels/by_state_year/*.csv` | 29 partitions (state × year × source document) |
| `data/processed/groundwater_labels/stage_of_extraction.csv` | 4,519 records with a printed SOE % |
| `data/processed/groundwater_labels/assessment_unit_reference.csv` | 3,067 unit keys: names as published, hierarchy, years, documents; no geometry |
| `data/audit/m6/*.csv`, `m6_label_summary.json` | Source inventory, not-downloaded items with reasons, category breakdown, coverage, reconciliation, unresolved and missing |
| `logs/groundwater_labels/run_*.log` | Run logs |

## 3. Files modified
| Path | Change |
|---|---|
| none outside the paths above | — |

- Not touched:
  - `MILESTONES.md`, `config/project.json`, `collection_pipeline.py`;
  - the groundwater, rainfall and ET code, configs and checkpoints;
  - `gec_labels/`.
- `MILESTONES.md` names `data/raw/gec_labels/` as the M6 output location. The M6 assignment
  asked for the layout used here instead (raw documents under
  `data/raw/official_groundwater_assessments`, labels under
  `data/processed/groundwater_labels`). The reviewer or user should decide whether to update
  `MILESTONES.md` and `gec_labels/README.md`.

## 4. Files removed (if any)
| Path | Reason |
|---|---|
| none | — |

## 5. Commands executed
```text
.venv\Scripts\python.exe -B level4_labels\collect_labels.py                         -> catalogue 20 pages (232 items); 22 documents downloaded
.venv\Scripts\python.exe -B level4_labels\collect_labels.py --steps download text --only CGWB-NAT-2020 CGWB-NAT-2022 OD-2025-GWLQ
                                                                                     -> 3 DOWNLOADED (gap-fill check; no unit SOE found, see 7)
.venv\Scripts\python.exe -B level4_labels\collect_labels.py --steps extract report   -> unit_records 12523, primary 12516, duplicates 7,
                                                                                        SOE 4519, Safe 6363 / Semi-Critical 1822 /
                                                                                        Critical 539 / Over-Exploited 3585 / Saline 214,
                                                                                        documents 25/25 downloaded, unresolved 136
.venv\Scripts\python.exe -B -m unittest discover -s level4_labels/tests -t .         -> Ran 10 tests ... OK
```
- `pip install pdfplumber` was refused by the permission classifier. No dependency was
  installed; xpdf `pdftotext` 4.00 (already present with Git for Windows) is used instead.

## 6. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| Offline unit tests (normalizer, list parser, state-report parser, column discovery, district tables rejected, re-extraction idempotent, unchanged file not re-requested, 403 not bypassed) | `python -m unittest discover -s level4_labels/tests -t .` | PASS (10/10) | Fixture text modelled on the real layouts |
| TN-2024 category totals vs. published text | manual | PASS | OE 392, C 56, SC 239, Safe 481, Saline 34 = 1202 |
| National list vs. state report, same year | `cross_source_reconciliation.csv` | PASS for MP 2023/24/25, OD 2023/24, RJ 2025 (identical counts); RJ 2023: 4 units differ | TN: see section 7 |
| Random spot check of 7 state-report records against PDF text | manual | PASS | Values and categories match the source lines |
| Groundwater collector undisturbed | process check, checkpoint mtime | PASS | PID 27900 alive; `groundwater.sqlite` written only by the collector |

## 7. Blockers (source gaps; none bypassed)
- **IN-GRES:** `ingres.iith.ac.in` does not resolve (DNS NXDOMAIN) from this network. Unit
  data from IN-GRES was not collected.
- **SOE for 2020 and 2022:**
  - The national appendices (pnm 543, 541) are scanned images. No OCR is available.
  - The main 2020 and 2022 volumes (pnm 557, 342) have text, but they list only names of
    Semi-Critical, Critical and Over-Exploited units.
  - Labels for 2020 and 2022 therefore come from the block-wise lists, without SOE.
- **Odisha 2025:** unit annexures VIII–IX of OD-2025 are scanned. The 2025 Odisha labels come
  only from the national 2025 list (no SOE). Item 1841 is a 3-page leaflet.
- **Rajasthan 2024:** the 2024 item (pnm 1423) is a 2-page summary. Labels come only from the
  national 2024 list (no SOE).
- **Tamil Nadu 2020, 2022 and 2023:**
  - 2023: only the summary (pnm 1240) and the national list exist.
  - Units in the national lists:

    | Year | TN units |
    |---|---:|
    | 2020 | 1,166 (1,165 after one duplicate) |
    | 2022 | 1,166 |
    | 2023 | 313 |
    | 2024 | 313 |
    | 2025 | 313 |

  - The TN state reports for 2024 and 2025 have 1,202 firkas.
  - The 2023–25 national lists use a different unit set. Both versions are kept. The 63 and
    58 "category differences" in the reconciliation are between units of different levels
    that share a name. They are not conflicting labels.
- **Madhya Pradesh SOE:** the categorisation annexure prints no extractable resource, so the
  SOE is taken by header position and flagged `SOE_BY_HEADER_POSITION_NOT_CROSS_CHECKED`.
- **Boundaries:** no unit boundaries or codes were found in these sources. The unit
  reference has no geometry. No station mapping was done (M7).

## 8. Pending tasks
- Independent verification by a separate Claude Code session.
- After the groundwater collector finishes, and with the user's approval:
  - set M6 to REVIEW PENDING in `MILESTONES.md`;
  - update `gec_labels/README.md` to point to `level4_labels/`.
- Optional, only if the user approves: OCR for the scanned 2020/2022 appendices and the OD-2025
  annexures, which would need a new tool; and retry IN-GRES from another network.
- Review the 85 flagged records (`RECORD_FLAGGED_FOR_REVIEW` in
  `unresolved_and_missing_labels.csv`) and the 4 RJ-2023 cross-source differences.

## 9. Next recommended action
A verification session should:
- re-run `--steps extract report` and the tests;
- spot-check records against the PDFs (page and line are in each record);
- review section 7.

## 10. Changes requiring independent review
- The table-level rules in `parse_state_report`:
  - district vs. assessment-unit page decision;
  - wrapped-name join (RJ-2025);
  - the 8-word prose guard.
- The SOE column choice where the GEC identities are not confirmed (MP).
- Choosing the national lists as the source of 2020/2022 labels, and keeping TN block-level
  and firka-level labels side by side.
- **Leakage rule:** `stage_of_extraction_pct` and the resource columns must not be used as
  model predictors.

## 11. Addendum 2026-12-04: label corrections
Implementation session, same role. Full details: section 1 of
`docs/m7_mapping_readiness_and_m8_feature_specification.md`.
- Parser fixes in `level4_labels/src/assessment_extractor.py`:
  - wrapped-line ownership per gap, using official names;
  - multi-line wraps;
  - serial-less name prefixes no longer read as district headings;
  - section district kept across page breaks;
  - a type word restored as the unit name on untyped pages.
- Also: `mark_duplicates()` and normalized names in `coverage_report.py`, and wrap configuration
  for RJ-2023/RJ-2025 in `config/label_four_state_config.json`.
- New:
  - `level4_labels/correct_labels.py` → `official_labels_corrected.csv` and `data/audit/m6/label_corrections.csv`;
  - `level4_labels/review_flagged_labels.py` → `data/audit/m6/label_review_results.csv`;
  - `level4_labels/tests/test_corrections.py` (6 tests; 16/16 M6 tests pass).
- 61 records corrected: 67 name changes and 1 unit type.
  - Every change is verified against the source text and an official name or the page layout.
  - None was rejected.
  - Protected fields are unchanged.
  - Normalized names were filled for all 12,523 records.
- The original `official_labels.csv` and the M6 checkpoint are unchanged (snapshot hash matches).
  The M6 report step was not re-run.
- 85 flagged records reviewed:
  - 75 saline units confirmed;
  - 5 integer-rounded SOE values confirmed;
  - 5 RJ-2023 state-report vs national-list category conflicts held out pending the user's precedence rule.
  - The category/SOE disagreements number 10, not 24.
