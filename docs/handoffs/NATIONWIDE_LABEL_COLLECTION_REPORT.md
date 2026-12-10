# Handoff Report — Nationwide official groundwater classification labels

## 1. Summary
- **Scope:** official CGWB assessment-unit categories for every Indian state/UT. Recent cohort 2020, 2022, 2023, 2024, 2025;
  historical 2017; 2013, 2011 and 2009 investigated. This extends M6 (`level4_labels/`). No new milestone was set.
- **Responsible session:** Claude Code implementation session.
- **Role:** implementation.
- **Date:** 2026-12-04 (+05:30).
- **Status:** implemented, run and tested offline. REVIEW PENDING; it needs a separate verification session and the
  user's authorization.
  - `MILESTONES.md` and `config/project.json` were not edited.
  - Nothing was committed.
- **Outcome in one line:** **36,538** recent primary labels covering **36 states/UTs × 5 assessment years**, against
  12,516 for 4 states before. In addition, **6,869** historical (2017) primary labels are kept separately. The
  national lists reconcile exactly with the official state-wise tables for 179 of 180 recent state-years.

## 2. What was built (no M6 file changed)
| Path | Purpose |
|---|---|
| `config/label_nationwide_config.json` | Hosts, pacing, storage, plan years, series threshold, precedence, documented year overrides, 2017 national totals |
| `level4_labels/collect_nationwide_labels.py` | CLI with steps `inventory`, `download`, `text`, `extract`, `merge` (and `catalogue`, run only when named); `--status`; `--only`; `--max-downloads`; single-writer lock |
| `level4_labels/nationwide/states.py` | LGD state identity, plus listed printed spellings and historical UTs. Exact matching only, never by similarity |
| `level4_labels/nationwide/inventory.py` | Inventory of the 25 M6 documents and the 232-entry CGWB catalogue, each with a plan and a reason |
| `level4_labels/nationwide/download.py` | Paced, streamed downloads (`.part` then rename), sha256, duplicate-file detection, disk/size guards; refusals recorded, never bypassed |
| `level4_labels/nationwide/list_parser.py` | National block-wise list parser for all states (the M6 method), with flagged repairs of two 2017 printing artefacts |
| `level4_labels/nationwide/extract.py` | Text step (reuses the M6 page cache read-only when the sha256 matches), dispatch by document kind, national state-wise summary-table parser, M6 state-report parser scoped to one state |
| `level4_labels/nationwide/geography.py` | LGD district lists (M7 archive plus 31 newly fetched states), district identity rules |
| `level4_labels/nationwide/merge.py` | Baseline + new records, series, unit systems, reconciliation, duplicate groups, conflicts, identity, readiness, all outputs |
| `level4_labels/nationwide/registry.py` | Checkpoint `data/checkpoints/labels_nationwide.sqlite` |
| `level4_labels/tests/test_nationwide.py` | 29 offline tests |

- **No new dependency:** standard library only, plus the xpdf `pdftotext` already installed with Git for Windows.
- **Untouched:**
  - M6 code (`level4_labels/src/*`, `config/label_four_state_config.json`);
  - the M6 checkpoint (opened read-only) and the M6 outputs `official_labels.csv` and `official_labels_corrected.csv`;
  - the M7 files.

  File times are unchanged: 00:11 / 01:16 on 2026-12-04.
- **Lower-level reuse:** M6's `parse_state_report` is reused through a temporary state matcher (`extract.state_scope`)
  that is restored afterwards. M7's LGD fetcher is reused with its own checkpoint
  (`data/checkpoints/labels_nationwide_lgd.sqlite`).

## 3. Source acquisition (report A)
- **Websites used:**
  - `cgwb.gov.in`: the publications repository (cgwbpnm), category *Resource Assessment*.
    - Catalogue archived by M6 on 2026-12-03 (21 pages, 232 items); reused, not re-crawled.
    - Download route `/cgwbpnm/download/<id>`.
  - `lgdirectory.gov.in`: LGD `districtList`, 31 POST requests.
  - **IN-GRES** (`ingres.iith.ac.in`): still does not resolve in DNS from this network, so nothing was collected.
- **Inventoried:** 232 documents.

  | Group | Documents |
  |---|---:|
  | Existing M6 documents (not requested again) | 25 |
  | Planned downloads | 90 |
  | Not planned, with reason | 117 |

  The 117 not planned are: 72 state leaflets, 36 "Summary on status" notes, 7 methodology texts, and 2 national
  reports outside the requested years (1995, 2004).
- **Downloaded and verified:** 89 new files.
  - Size: 643,167,707 bytes (613 MiB), stored in `data/raw/official_groundwater_assessments/nationwide/<doc_id>/`,
    each with a `.meta.json`.
  - 1 byte-identical duplicate (`PNM1617` = `PNM1587`, Tripura 2024) was recorded and not stored twice.
  - Requests: 92 to cgwb.gov.in (all HTTP 200; 2 network errors were retried successfully). No 401/403/404.
  - No file is access-restricted.
- **New documents by type:**
  - **Historical:**
    - the 2017 block-wise table (`PNM299`);
    - national reports 2017 (`PNM549`), 2013 (`PNM538`), 2011 (`PNM537`) and 2009 (`PNM536`).
  - **National:**
    - the 2023 main volume (`PNM1141`);
    - the GWRA-2025 State/UT categorisation (`PNM1995`), which has state aggregate counts only.
  - **State reports:** 83 for 2023, 2024 and 2025. `PNM1528` (Chandigarh) has no year in its title; its year (2024)
    was read from its cover page (p1 line 5) and recorded with evidence in the config.
- **Inventory file:** `data/processed/groundwater_labels/nationwide/official_document_inventory.csv` (also under
  `data/audit/labels_nationwide/`).

## 4. Label collection (report B)
| Item | Count |
|---|---:|
| M6 baseline records (preserved, unchanged file) | 12,523 (12,516 M6 primary) |
| New source observations extracted | 43,039 (36,158 recent + 6,881 historical 2017) |
| All source observations (`corrected_labels.csv`) | 55,562 |
| Recent primary labels after cross-source deduplication (`primary_labels.csv`) | **36,538** |
| — of which in the four pilot states | 10,353 |
| — of which in the other 32 states/UTs | 26,185 |
| New unique assessment units, recent (state + district + unit not in M6) | 7,252 |
| Recent state-years covered | 180 (36 × 5); none missing |
| Historical primary labels, 2017 (`historical_labels.csv`) | 6,869 (35 states/UTs) |

**The four-state primary count is below 12,516, and nothing was lost.**
- M6 counted the national-list record and the state-report record of the same unit-year as two primary records.
- The nationwide table keeps one primary per unit-year. The other record becomes a duplicate source record
  (`duplicate_source_records.csv`).
- The M6 primary flag is kept on every baseline row (`m6_primary_record`).
- Tamil Nadu's firka series (state reports 2024–2025) and its national-list series are different unit systems. They
  stay separate primaries, as M7 decided.

**Main source:** the five national block-wise lists (already downloaded by M6), parsed for all states. Their row
counts equal the official national totals in Table 1.2 of the 2024 National Compilation:

| Year | National-list units |
|---|---:|
| 2020 | 6,965 |
| 2022 | 7,089 |
| 2023 | 6,553 |
| 2024 | 6,746 |
| 2025 | 6,762 |
| 2017 | 6,881 |

The nationwide parser reproduces M6's four-state rows exactly, with 0 differences in all five years (regression test).

**Historical years:**
- **2017:** unit-level labels from `PNM299`. It is a separate cohort and series (`CGWB_NATIONAL_LIST_HISTORICAL[2017]`)
  and is never grouped with recent years.
- **2013 and 2011:** only state aggregate tables were found (`statewise_official_summaries.csv`). No unit list was
  found.
- **2009:** no table was recognised.
- **2021:** no official 2021 assessment was found. Every catalogue item is dated 2020, 2022 or later.

## 5. Class distribution (report C)
**Recent primary labels (36,538):**

| Category | Count |
|---|---:|
| Safe | 24,864 |
| Semi-Critical | 4,599 |
| Critical | 1,254 |
| Over-Exploited | 5,117 |
| Saline | 704 |

M6 had 538 Critical labels; there are now 1,254.

**By assessment year (primary):**

| Year | Safe | Semi-Critical | Critical | Over-Exploited | Saline |
|---|---:|---:|---:|---:|---:|
| 2017 (historical) | 4,307 | 972 | 313 | 1,177 | 100 |
| 2020 | 4,426 | 1,057 | 270 | 1,114 | 97 |
| 2022 | 4,780 | 885 | 260 | 1,006 | 158 |
| 2023 | 4,792 | 697 | 199 | 733 | 127 |
| 2024 | 5,430 | 951 | 262 | 1,143 | 161 |
| 2025 | 5,436 | 1,009 | 263 | 1,121 | 161 |

The 2024 and 2025 rows include Tamil Nadu's 1,202-firka series.

**By state, recent primary labels (total / Safe / Semi-Critical / Critical / Over-Exploited / Saline):**

| State | Total | Safe | SC | C | OE | Saline |
|---|---:|---:|---:|---:|---:|---:|
| Tamil Nadu | 6,824 | 2,621 | 1,274 | 408 | 2,335 | 186 |
| Uttar Pradesh | 5,004 | 3,326 | 1,002 | 281 | 395 | 0 |
| Andhra Pradesh | 4,028 | 3,438 | 199 | 52 | 105 | 234 |
| Telangana | 3,619 | 2,586 | 680 | 160 | 193 | 0 |
| Bihar | 3,208 | 2,783 | 320 | 63 | 42 | 0 |
| Maharashtra | 2,130 | 1,699 | 324 | 45 | 56 | 6 |
| Madhya Pradesh | 1,922 | 1,388 | 344 | 36 | 154 | 0 |
| West Bengal | 1,916 | 1,336 | 285 | 55 | 0 | 240 |
| Odisha | 1,884 | 1,801 | 47 | 0 | 0 | 36 |
| Rajasthan | 1,799 | 231 | 149 | 151 | 1,250 | 18 |
| Jharkhand | 1,571 | 1,451 | 66 | 27 | 27 | 0 |
| Gujarat | 1,504 | 1,119 | 130 | 37 | 143 | 75 |
| Karnataka | 1,345 | 801 | 197 | 67 | 280 | 0 |
| Kerala | 912 | 723 | 172 | 16 | 1 | 0 |
| Punjab | 900 | 115 | 70 | 29 | 686 | 0 |
| Chhattisgarh | 876 | 707 | 137 | 32 | 0 | 0 |
| Haryana | 841 | 194 | 76 | 53 | 518 | 0 |
| Assam | 819 | 814 | 5 | 0 | 0 | 0 |
| Jammu And Kashmir | 380 | 378 | 2 | 0 | 0 | 0 |
| Tripura | 354 | 354 | 0 | 0 | 0 | 0 |
| Delhi | 204 | 27 | 34 | 52 | 91 | 0 |
| Nagaland | 189 | 189 | 0 | 0 | 0 | 0 |
| Arunachal Pradesh | 159 | 159 | 0 | 0 | 0 | 0 |
| Mizoram | 156 | 156 | 0 | 0 | 0 | 0 |
| Meghalaya | 154 | 154 | 0 | 0 | 0 | 0 |
| Andaman And Nicobar Islands | 135 | 132 | 0 | 0 | 0 | 3 |
| Uttarakhand | 112 | 87 | 25 | 0 | 0 | 0 |
| Sikkim | 96 | 96 | 0 | 0 | 0 | 0 |
| Himachal Pradesh | 74 | 69 | 1 | 0 | 4 | 0 |
| Goa | 72 | 72 | 0 | 0 | 0 | 0 |
| Ladakh | 64 | 55 | 9 | 0 | 0 | 0 |
| Manipur | 54 | 54 | 0 | 0 | 0 | 0 |
| Lakshadweep | 42 | 32 | 10 | 0 | 0 | 0 |
| Puducherry | 36 | 15 | 9 | 2 | 4 | 6 |
| The Dadra And Nagar Haveli And Daman And Diu | 18 | 7 | 0 | 1 | 10 | 0 |
| Chandigarh | 6 | 2 | 4 | 0 | 0 | 0 |

**Breakdown files:**
- by state, year, series, unit type and cohort: `category_distribution.csv`;
- by district: `category_distribution_by_district.csv`.

No balancing, oversampling or removal was applied.

## 6. Data quality (report D)
- **Duplicates:** 7,773 duplicate source records (same year, state, unit system, district and unit; categories agree).
  All are kept in `duplicate_source_records.csv`, each with its primary record id.
- **Conflicts:** 5 groups (11 records). These are the five Rajasthan 2023 national-list vs state-report disagreements
  M6 already held out. They stay `CONFLICT_UNRESOLVED` and are excluded from training exports, pending the user's
  precedence rule. File: `conflicting_labels.csv`.
- **State reports that do not reconcile with the national list:** 4,370 records from newly downloaded state reports.
  - Cause: partial table parses or unverified differences in unit naming.
  - They are kept as source observations (`unreconciled_state_report_records.csv`) and are never a second primary for
    a unit.
- **State-report extraction coverage:**
  - 22 new state reports reconcile exactly with the national list. Their records join the national-list groups, and
    the state report (which carries SOE) becomes the primary.
  - 27 documents (mostly small North-East and UT reports, and Telangana 2024/25) produced no unit table: layout not
    recognised, or table scanned.
- **Validation per state-year** (`data/audit/labels_nationwide/state_year_reconciliation.csv`):
  - 179 of 180 recent national-list state-years are `RECONCILED_EXACT` against the official state-wise categorization
    tables (National Compilations 2020, 2022, 2023, 2024, 2025).
  - **Exception — Assam 2025:** the national list prints Safe 243 / Semi-Critical 2, while the compilation table and
    `PNM1995` print 244 / 1. This is a real difference between official publications. Its 245 records stay
    `EXTRACTED_NOT_RECONCILED` and are not training candidates.
  - **2017:** there is no state-wise table. National totals match Table 1.2 apart from the one unresolved row.
- **Unresolved rows:** 1. It is a 2017 row whose unit name "UDHAGAM/ANDALAM" wraps into the serial-number column.
  It is not guessed.
- **Flagged for review:** 818 observations (19 of them primary). They include:
  - 29 rows from 2017 where the category was printed glued to a truncated unit name
    (`CATEGORY_SPLIT_FROM_NAME_CELL`, `UNIT_NAME_TRUNCATED_IN_SOURCE`);
  - M6's review flags.
- **OCR:** none was performed because no OCR tool is installed.
  - Scanned and not used: the national appendices 2020/2022 (226 and 227 pages), the Odisha 2025 annexures, and the
    scanned pages of several state reports (see `pages_with_text` in the inventory).
  - No label depends on OCR.
- **Source references:** every record has a document id, a PDF page, and a line/serial reference. No record lacks a
  source reference.
- **Machine-readable failures:** `data/audit/labels_nationwide/validation_failures.csv`.

## 7. Geography (report E)
Counts are for the 36,538 recent primary labels.

| Level | Result |
|---|---|
| State identity | 36,526 IDENTITY_VERIFIED (LGD codes). 12 HISTORICAL_BOUNDARY_MISMATCH: pre-2020 Dadra & Nagar Haveli / Daman & Diu rows, kept with their printed name |
| District identity | 32,337 IDENTITY_VERIFIED; 2,232 IDENTITY_CANDIDATE (spelling variants within edit distance 2); 1,969 UNRESOLVED (renamed or split districts, or transliterations such as LGD "Kataka" for Cuttack, which are not guessed) |
| Unit identity | 3,971 IDENTITY_VERIFIED; 6,098 IDENTITY_CANDIDATE. Both come from M7 and cover the four states only. 26,469 UNRESOLVED (no LGD block list or unit reference was used for the other states) |
| Geometry | 1,257 GEOMETRY_VERIFIED; 2,021 HISTORICAL_BOUNDARY_MISMATCH; 33,260 GEOMETRY_UNAVAILABLE. All verified or mismatched geometry is from M7 (four states). No polygon was made |

- Remaining gaps are in `unresolved_unit_identities.csv`.
- Labels without geometry stay in the source-backed tables.

## 8. Training readiness (report F)
| Level | Count |
|---|---:|
| All official source-backed observations | 55,562 |
| Verified, deduplicated recent primary labels (`VERIFIED_RECONCILED`) | 33,891 |
| — four-class (Saline excluded): `training_candidate_labels.csv` | 33,255 |
| District identity certified (district verified, unit not yet) | 26,071 |
| Identity certified (district and unit) | 2,713 + 1,252 |
| Geometry certified, four-class: **eligible for later feature integration** | **1,252** (four states only) |

These labels are **not** immediately usable for ML training across India. Outside the four M7 states, unit identity
and geometry are not established.

`extraction_stage_percent` is label evidence only and must not be used as a predictor.

## 9. Operational status (report G)
- **Checkpoint:** `data/checkpoints/labels_nationwide.sqlite`. Every run is recorded in its `runs` table. All planned
  documents are downloaded. 0 pending downloads and 0 pending extraction tasks.
- **Last completed document:** `PNM1528`, extracted 2026-12-04 20:05 +05:30.
- **Commands** (PowerShell, from `E:\classification`):
  ```powershell
  .\.venv\Scripts\python.exe -B level4_labels\collect_nationwide_labels.py --status
  .\.venv\Scripts\python.exe -B level4_labels\collect_nationwide_labels.py              # resume all steps (verified files are not requested again)
  .\.venv\Scripts\python.exe -B level4_labels\collect_nationwide_labels.py --steps extract merge   # offline rebuild
  .\.venv\Scripts\python.exe -B -m unittest level4_labels.tests.test_nationwide -v
  ```
- **Tests:**
  - 29 new tests: OK.
  - The existing M6 suites (`test_labels`, `test_corrections`, 16 tests) also pass: 45 total.
  - A rerun of `merge` gives byte-identical CSV outputs.
- **Interruption (now fixed):** the first `text extract` run (run 3) was cut off when the previous session ended. The
  text step had completed. The extract step had skipped every document because it read stale document rows; it now
  re-reads each row. The rerun extracted all documents.
- **Collectors:** none was stopped, signalled, or had its checkpoint, ledger, pacing or configuration changed. The
  label pipeline contacts only `cgwb.gov.in` (and `lgdirectory.gov.in` once); the collectors use India-WRIS and NWDP.
  - **Groundwater runner:** I started the earlier one in a background shell of my previous session, so it died when
    that session ended. A runner is now running from your terminal (PID 31752/34216, currently in its own `verify`).
  - **ET** (PID 24492) and **NWDP** (PID 12720) are running.
  - **Rainfall stopped itself** at 20:18:36 with `STOPPED_SOURCE_SAFETY RAM: 647 MiB available, 1024 MiB required`.
    That coincides with my second merge run (about 20:17), which holds 55k records in memory, so it probably
    contributed. Free RAM is now 2.5 GiB. I did not restart rainfall; your command is:
    `.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --parallel`.
    Run the label `merge` step when collectors are idle, or accept that it uses about 1 GiB for a minute.

## 10. Blockers needing intervention
1. **OCR:** needed for the scanned national appendices 2020/2022 and the scanned state-report annexures (for example
   Odisha 2025). It needs a new tool (for example Tesseract) and the user's approval.
2. **IN-GRES:** `ingres.iith.ac.in` does not resolve from this network.
3. **Unit identity and geometry outside the four states:**
   - LGD block/sub-district lists, about 1,500 POST requests;
   - official unit boundaries (Bharat Maps block layer);
   - per-state unit-type evidence.

   Not done in this run.
4. **State-report parsing:** 27 reports with no table found and 9 partial ones. They add SOE evidence and unit types,
   not new units; each needs layout-specific work.
5. **Precedence decisions for the user:** the 5 Rajasthan 2023 conflicts, and Assam 2025 (national list vs
   compilation table).
6. **Delhi series:** the national-list unit names change completely between 2020 and 2022 (Jaccard 0), so they are
   separate series. This needs review.
7. **2009–2013:** no unit-level lists were found in the national reports; only 2011/2013 state aggregates.
   Historical unit labels before 2017 would need state archives.

## 11. Open points for independent review
- The series threshold (unit-name Jaccard ≥ 0.5) and the rule that a newly downloaded state report joins only as
  evidence for national-list units.
- The conflict precedence: a reconciled source is preferred only when the dissenting document does not reconcile.
- The two 2017 truncation repairs (flagged) and the LGD district matching rules (edit distance ≤ 2 → candidate only).
