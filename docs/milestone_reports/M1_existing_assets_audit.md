# M1 — Existing Assets Audit (Groundwater, Rainfall, Evapotranspiration, GEC labels)

- **Milestone:** M1 — Existing Code and Data Reuse
- **Author:** Claude Code (implementation). Independent verification by OpenAI Codex is outstanding.
- **Date:** 2026-12-02. Deliverables built 2026-12-02 (UTC); see `data/audit/m1/work/build_summary.json`.
- **Status:** REVIEW PENDING
- **Evidence:** every figure in this report comes from the 12 tables in `data/audit/m1/`,
  produced by `tools/run_m1_audit.py` from the legacy files themselves. No figure was copied from
  an old report. Where a legacy report made a claim, the tables show the claim beside the recount.

## 1. Scope and method
- **Read-only.** Legacy files were read in place. They were never written, moved, copied in
  bulk, restored or run as collectors. The correction test evaluated only the isolated C03 delay function.
  - SQLite checkpoints were opened only through temporary copies (`logs/m1_tmp`, now empty).
    The SHA-256 of each original was recorded before and after the copy, and every one is
    unchanged.
  - A size/mtime snapshot of all 11,676 legacy files was taken before the audit and compared
    afterwards: 0 added, 0 removed, 0 modified (`tools/verify_m1.py`).
- **Streaming.** Every data file was read in chunks or line by line; the largest is 2.1 GB.
  Total observation counts, counts since 2020, finite values, dates, stations, units,
  coordinates and duplicates were recounted from the content. File names were not trusted.
- **Offline.** No network access, no collector run and no India-WRIS contact.
- **Duplicate detection.** 64-bit fingerprints were used. For the very large NWDP CSV exports,
  exact-duplicate counts within a station block are exact. Duplicates split across separate
  blocks of the same station are not detected, and the number of such block re-entries is
  reported (`dedup_group_reentries`). In those files the duplicate counts are therefore
  **lower bounds**.

## 2. Legacy locations found
| Root | Location | Files | Size | Note |
|---|---|---|---|---|
| `E:\Aqua` | on disk | 5,092 | 1.47 GB | Tamil Nadu pilot project: NWDP CSV exports, ET collector, GEC PDFs and label tables |
| `E:\classification model` | **Recycle Bin** (`E:/$RECYCLE.BIN/S-1-5-21-1593589937-2219756072-1577501465-1001/$RKM3CNG`) | 1,369 | 0.06 GB | Deleted at 06:38 UTC on 2026-12-02, before this session began; this is the level-1 collector named in the brief. Audited in place, **not restored**. Emptying the Recycle Bin would destroy it. |
| `E:\MODEL` | on disk | 1,465 | 0.17 GB | Interrupted Tamil Nadu India-WRIS groundwater run (curl-based) |
| `D:\AquaViz_Data` | on disk | 551 | 3.78 GB | Tamil Nadu CGWB groundwater pages, 2000–2026 window (not named in the brief; found during the audit) |
| `D:\AquaViz_Data_7Years` | on disk | 655 | 6.41 GB | Tamil Nadu CGWB groundwater pages, 2019–2026 window |
| `D:\AquaViz_Rainfall_7Years` | on disk | 2,108 | 4.64 GB | Tamil Nadu CWC rainfall pages, 2019–2026 window |
| `D:\ML_data` | on disk | 436 | 2.76 GB | Earlier ML project copies: groundwater/rainfall JSONL conversions, pan evaporation, labels |

All seven roots are now listed as read-only in `config/project.json` and in the shared rules in
`AGENTS.md` and `CLAUDE.md`. At correction time the original path was absent. Under the Recycle Bin root shown above,
the collector is in `level1_groundwater/src/`, the 1,191 GW05 response archives are in
`data/raw/groundwater/responses/`, and GW06 is `data/checkpoints/groundwater_checkpoint.sqlite`.
The GW05 tree digest is `b2eb9c72b3d579d72ecb943d56d6eeb35c3823b38386538540409677e2341035`.
The GW06 SHA-256 is `4828d4ea6f60ac5dc7419d041e6f007a619d836e2e71a85ca2fe054171bbd092`.
Availability is temporary and any restoration requires explicit approval.

Per-folder detail is in `existing_project_inventory.csv`.

## 3. Groundwater level
Source: `groundwater_source_manifest.csv` and `groundwater_legacy_coverage.csv`. The coverage
table is per (state, district, year, mode) for each asset. **Assets overlap, so coverage rows
must not be summed across assets.**

| Asset | What it is | Records | Since 2020 | Dates | Districts | Stations | Decision |
|---|---|---|---|---|---|---|---|
| GW01 | NWDP CSV, TN SW GW manual quarterly | 917,463 | **0** | 1991-01-01 … 2019-10-15 | 32 | 2,650 | RETAINED AS HISTORICAL REFERENCE |
| GW02 | NWDP CSV, TN SW GW telemetry 6-hourly ("1991_2020") | 327,633 | 326,212 | 2000-01-01 … 2020-12-31 | 31 | 325 | USED FOR VALIDATION ONLY |
| GW03 | NWDP CSV, TN SW GW telemetry 6-hourly 2021–2025 | 3,329,036 | 3,329,036 | 2021-01-01 … 2025-12-31 | 39 | 855 | USED FOR VALIDATION ONLY |
| GW04 | JSONL conversion of GW03 (`D:\ML_data`) | 3,329,036 | 3,329,036 | same | 39 | 855 | EXCLUDED: identical row multiset (OV-GW-01) |
| GW05 | Level-1 pilot raw responses (Recycle Bin) | 769,928 | 769,928 | 2020-01-01 … 2026-06-04 | 4 | 986 | IMPORTED LATER (conditions in §8) |
| GW09 | `E:\MODEL` archived collection bodies, TN | 318,527 | 318,013 | 2018-01-02 … 2026-06-04 | 35 | 403 | USED FOR VALIDATION ONLY |
| GW10 | `E:\MODEL` supplemental export | 91 | 84 | 2018-01-22 … 2024-01-31 | 35 | 52 | EXCLUDED (superseded by GW09) |
| GW12 | D: TN CGWB pages, 2000–2026 request | 2,412,747 | 2,375,132 | 2000-01-05 … 2026-01-01 | 32 | 1,923 | RETAINED AS HISTORICAL REFERENCE |
| GW15 | D: TN CGWB pages, 2019–2026 request | 2,925,118 | 2,921,869 | 2019-01-17 … 2026-01-01 | 39 | 2,291 | USED FOR VALIDATION ONLY |

GW20 (`ground_water_level.csv`) contains 494 district records and 13 statewide records, for 507 rows.
The district records cover 38 district codes. The statewide records are labeled `Tamil Nadu (State)`
and have a blank district code. Raw station coverage excludes all 507 rows.

GW09's 539 checkpoint-linked bodies account for 318,447 rows. Scanning the other 174 collection
bodies found 80 more rows, including probes, and two unparseable bodies. The total counts
parseable archived rows, including repeats. All 91 distinct GW10 export records match GW09
on every JSON field. GW10 therefore stays excluded as a duplicate export.

- **Brief figures checked.**
  - GW01 917,463 with none since 2020: confirmed.
  - GW02 327,633 total and 326,212 since 2020: confirmed.
  - GW03 3,329,036: confirmed.
  - The pilot's 769,928 rows: confirmed.
- **Pilot geography.** The pilot (GW05) covers only Madhya Pradesh/AGAR MALWA (50,309 records),
  Odisha/BALESHWAR (145,005), Rajasthan/JAIPUR (227,756) and Tamil Nadu/COIMBATORE (346,858).
- **Sign convention.** NWDP telemetry exports (GW02, GW03) carry negative depth values. The legacy
  cleaner negated them (GW07, `SIGN_NEGATED_FROM_TELEMETRY`). The relation between NWDP and
  India-WRIS values was tested on name/time-matched keys (OV-GW-04): 57,469 equal and 88
  different. No sign flip was applied.
- **Units.** NWDP CSVs say `meter`, India-WRIS responses say `m`.
- **Station identity.** NWDP files carry no station codes. Identity there is a station name,
  and names are not identifiers (§7).
- **Duplicates.** In GW01, 4,472 exact duplicate rows and 308,161 conflicting duplicate-key rows
  were found (lower bounds; 118,530 block re-entries). The D: page sets contain 139,389 (GW12)
  and 204,305 (GW15) exact duplicate records. GW15's figure equals its own run summary.
- **Derived files** (GW07, GW13, GW14, GW16–GW19) are checksummed and excluded. GW07, the
  cleaned output, contains 1,539,792 physical rows across 83 gzip CSVs. The old file count of
  21 counted distinct basenames. The full recount found 769,896 cleaned rows in 28 files,
  710,518 valid rows in 28 files and 59,378 exception rows in 27 files. The valid and exception
  partitions sum to the cleaned count. Overlap and telemetry sign changes support exclusion.
- **Stale run summary.** GW12's `download_summary.json` is stale: it says 5 of 41 queries
  succeeded and 36 were in progress. The pages on disk hold 32 districts with records and 9
  without, and there is no completion record for those 9.

## 4. Rainfall
Source: `rainfall_source_manifest.csv` and `rainfall_legacy_coverage.csv`. RF14 (`rainfall_by_district.csv`)
contains 646 district records and 17 statewide records, for 663 rows. The district records cover
38 district codes. The statewide records are labeled `Tamil Nadu (State)` and have a blank district
code. Raw station coverage excludes all 663 rows. Gridded or modelled products (RF10–RF13) are kept as separate assets with
`equivalent_to_dataset = false` and never enter station coverage.

| Asset | What it is | Records | Since 2020 | Dates | Districts | Stations | Decision |
|---|---|---|---|---|---|---|---|
| RF01, RF02 | NWDP fragments | 25 / 30 | 0 | 2003–2015 | 6 / 6 | 11 / 6 | EXCLUDED |
| RF03 | NWDP CSV, TN SW GW telemetry hourly | 161,593 | 161,593 | 2021-08-09 … 2025-12-31 | 36 | 145 | USED FOR VALIDATION ONLY |
| RF04 | NWDP CSV, same series 2026 | 29,165 | 29,165 | 2026-01-01 … 2026-11-29 | 36 | 143 | USED FOR VALIDATION ONLY |
| RF05 | JSONL conversion of RF03 | 161,593 | 161,593 | same | 36 | 145 | EXCLUDED: identical (OV-RF-01) |
| RF06 | CWC manual daily CSV | 25,619 | 25,619 | 2021-01-01 … 2025-12-18 | 28 | 61 | USED FOR VALIDATION ONLY |
| RF07 | D: TN CWC pages, 2019–2026 request | 2,040,644 | 1,850,328 | 2019-01-01 … 2026-01-01 | 31 | 96 | USED FOR VALIDATION ONLY |

- **Event rows.** NWDP rainfall rows exist only for recorded events. **A missing row is not zero
  rainfall**, and no zero-filling was done or implied.
- **Duplicates.** RF07 contains 280,507 exact duplicate records, matching its run summary.
- **RF07 gaps.** 5 district queries failed on network errors (LOCALLY PARTIAL). 8 returned an
  empty page; they are classed SOURCE UNVERIFIED because the request was not archived (§9).
- **RF06 vs RF07** (OV-RF-02, name/time-based, identity ambiguous): 19,099 common keys and 308
  conflicting values. CWC daily and hourly series must not be merged without a station
  crosswalk.

## 5. Evapotranspiration
Source: `evapotranspiration_source_manifest.csv` and `et_legacy_coverage.csv`.

| Asset | What it is | Records | Dates | Districts | Decision |
|---|---|---|---|---|---|
| ET01 | Archived India-WRIS ET responses (NRSC VIC model, district daily ET) | 48,023 (46,547 unique district-days + 1,476 repeats, 0 conflicts) | 2021-01-01 … 2025-06-30 | 37 | USED FOR VALIDATION ONLY |
| ET02 | Export | 46,436 | same | 37 | USED FOR VALIDATION ONLY |
| ET03 | Checkpoint | 46,436 obs rows | | | USED FOR VALIDATION ONLY |
| ET08 | **Pan evaporation** (`D:\ML_data`) | 935,828 | 1972 … 2026 | 25 | EXCLUDED: not ET |

- **Checkpoint reconciliation.** The ET checkpoint reconciles with the archive (CK-ET):
  - export = checkpoint observations (multiset);
  - every observation is found verbatim in its cited raw response;
  - all 1,564 cited files exist.
- **Task status claims.** The claim "successful 1,564 / failed 314 / unverified 1,674"
  reproduces. "Failed" covers every phase: 311 collection-phase tasks failed with
  `API status 500: Data NOT Fetch`, and 3 availability probes failed.
- **Responses outside the window.** The collector set aside 1,527 out-of-window response rows
  in `excluded_dates`. ET01 counts every archived record, so this part of the archive is not
  counted in the export.
- **Measurement definition.** Unit **UNVERIFIED**. Actual versus reference ET **UNVERIFIED**.
  The archived responses identify the agency and series but supply neither property. The
  legacy mm/day assumption requires official product metadata before use.
- **Not ET.** Pan evaporation (ET08/ET09) is open-water evaporation and is not ET0 either.
  External products (IMD, NASA POWER, ERA5) are not India-WRIS ET; none is in ET coverage.

## 6. GEC labels
Source: `gec_label_source_manifest.csv`. No labels were created, edited or merged.

- **Official publications (REFERENCED IN PLACE):**
  - national GEC 2017, 2020, 2022 and 2023 reports, plus block-wise annexes 2017, 2020 and 2022
    (GE02);
  - Tamil Nadu state reports, fact sheets and year books 2020–2025 (GE01, GE02, GE03).
- **Transcribed tables (Tamil Nadu firka level only):**
  - GE04 (2025, 1,202 units, page references): IMPORTED LATER, for M6 re-verification;
  - GE05 (2017/2020/2022/2023-reconstructed/2024): MANUALLY REVIEWED, mixed provenance;
  - GE09 (2024): USED FOR VALIDATION ONLY;
  - GE10 (2022): USED FOR VALIDATION ONLY.
- **Agreement checks** (name-based, report-only):
  - 2022: GE05 vs GE10 agree on all 1,166 units.
  - 2024: GE05 vs GE09 share 1,194 units. All 34 disagreements are `SALINE` vs blank (a quality
    flag recorded in one transcription only), not disagreements between the four target classes.
  - 2025: GE04 vs GE06 have 1,066 common units and no disagreements. 134 units on each side do
    not match by name, so names are not reliable keys.
- **Leakage.** GE07 and GE11 carry the stage-of-extraction % that defines the class and are
  EXCLUDED.
- **Representativeness.** All transcribed labels are Tamil Nadu only and are **not nationally
  representative**.

## 7. Overlap and quality findings (`cross_project_overlap_audit.csv`, 380 rows)
1. **Conversions.** GW04 = GW03 and RF05 = RF03, as identical logical row multisets. Keeping
   both copies would double-count.
2. **Unstable offset pagination (main finding for M2).** GW12 and GW15 were fetched by the
   same downloader with page size 5000, above the documented maximum of 1000. For the same
   district they return the same number of rows but different key sets. Each has whole
   pages' worth of internal duplicate keys, and the other download holds records it lacks:
   - Ariyalur: 5,000 keys only in A, 5,571 only in B;
   - Coimbatore: 22,115 and 21,413;
   - Cuddalore: 24,741 and 35,316.

   No page is byte-identical to another, so identical-page detection would not have caught
   this. **No district in either D: download can be called complete.**
3. **Pilot vs D: download.** In the pilot vs GW15 comparison (Coimbatore CGWB, OV-GW-03), the
   pilot's narrow split windows hold 21,960 keys GW15 lacks, and GW15 holds 1,137 the pilot
   lacks. Values on common keys never conflict. Narrow windows recover more data.
4. **`E:\MODEL` archive vs GW15** (OV-GW-05): 209,814 common keys and 0 value conflicts. The
   values are consistent across downloads, while completeness is not.
5. **NWDP vs India-WRIS.** These are different distribution channels; NWDP is a CKAN datastore
   (`nwdp.nwic.gov.in`). Matching is possible only by station name and time, because NWDP
   exports have no station codes.
6. **Duplicate files.** 690 groups of byte-identical files (1.31 GB redundant) are listed,
   aggregated into 328 folder-pair rows, so nothing is counted twice. Examples are copied PDFs,
   and D: page files shared by the 2000–2026 and 2019–2026 downloads (e.g. 37 Cuddalore pages).

## 8. Existing collector (`collector_component_reuse_matrix.csv`, 35 components)
| Classification | Count | Components |
|---|---|---|
| REUSABLE AS IS | 3 | C23 atomic publish with Windows lock retry; C31 OpenAPI contract extraction; C32 out-of-window handling |
| REUSABLE WITH MODIFICATION | 21 | C03 retry policy; Pilot client, planner, executor, SQLite checkpoint, raw writer, state/district/agency discovery, coverage audit, config (C01, C02, C04–C09, C11–C14); MODEL curl transport, archive and page checkpoint (C20–C22); ET client and schema (C30, C33); NWDP downloader (C42); QC code (C50, C51) |
| NOT REUSABLE | 6 | C10 cleaner (sign negation); C16 live probe scripts; C24 and C34 hard-coded TN rosters; C40 and C41 whole-period D: downloaders |
| NOT VERIFIED | 5 | C15, C25 and C36 legacy test suites (not run: in the Recycle Bin or needing httpx/pandas/numpy, which are not installed); C35 ET history search; C52 rainfall aggregation |

The offline C03 calculation returns 180 seconds for a 600-second Retry-After. In M2, cap only client-generated backoff and honor the full server delay or defer the job.

Claims about the level-1 pilot collector, against the recount (CK-PILOT):

| Claim | Recount | Status |
|---|---|---|
| 769,928 rows | sum of `record_count` over COMPLETE windows = 769,928; raw recount = 769,928 | VERIFIED |
| 1,174 complete windows | 1,174 | VERIFIED |
| 17 verified-empty | 17, each backed by an archived `statusCode 500 "No data found…"` envelope with matching SHA-256 | VERIFIED. Each has only 1 logged attempt; the client's repeat confirmations are not individually logged, so repeat confirmation is NOT VERIFIED |
| 4 requiring review | 4 MANUAL_REVIEW (Odisha BALESHWAR, `For input string: "GGZ"` and similar); no body archived | VERIFIED |

The pilot checkpoint also shows the following.
- 1,191 terminal windows each have a raw file that exists and matches its SHA-256 and its
  record and page counts. No raw file is orphaned.
- 1,132 SPLIT windows exactly tile their parents.
- **8,358 national windows are PENDING (never attempted).** A national plan was registered, but
  only 9 state/district/agency combinations out of 1,194 planned were ever attempted.

## 9. Checkpoint status (`checkpoint_and_archive_audit.csv`, 55 rows)
- **Statuses:** 38 VERIFIED, 14 INFO, 3 NOT VERIFIED (the D: page sets store no request
  parameters), 0 MISMATCH.
  - The ET archive has 18 bodies identical to earlier ones. They are listed as INFO: the ET
    collector stores one body per request and its probe windows overlap, and the checkpoint
    stores each observation once.
- **Pilot checkpoint (GW06).** Consistent; see §8. It cannot be resumed as-is by the new
  project: it lives in the Recycle Bin, and a new checkpoint is required by the workspace rules.
- **`E:\MODEL` checkpoint (GW11).**
  - 539 page rows, all with archived bodies matching their SHA-256.
  - 21,156 planned windows, **0 completed**.
  - 135 of 136 jobs ended on a short page.
  - 1 transport failure (curl exit 6, no response).
- **ET checkpoints.** ET03 reconciles (§5). ET04, the 2026-11-30 backup, has 37,037 observations
  and is superseded. ET05 (`before_recent_search`) is empty.
- **No checkpoint was modified.** Every original's SHA-256 is identical before and after.

## 10. Nationwide readiness (`missing_national_coverage_assessment.csv`)
The registry is the legacy pilot's GWATERLVL state/district snapshot (37 states/UTs, GE18).

| Dataset | Locally partial | Not collected locally | Source unverified | Verified source empty |
|---|---|---|---|---|
| Groundwater (state level) | 4 (TN, MP, Odisha, Rajasthan, each only partly) | 28 | 5 (Daman & Diu, Ladakh, Lakshadweep, Mizoram, Sikkim: absent from the StateList snapshot; no raw probe archived) | 0 at state level |
| Groundwater (windows) | | | 6 (D: empty pages without request records, plus the 4 manual-review windows) | 17 pilot windows only |
| Rainfall (state level) | 1 (Tamil Nadu) | 36 | | |
| Rainfall (windows) | 5 (failed D: queries) | | 8 (D: empty pages without request records) | 0 |
| ET (state level) | 1 (Tamil Nadu) | 36 | | |
| ET (district level) | 37 TN districts (failed and unattempted windows) | | 1 (Mayiladuthurai: no rows, failed requests) | 0 |

- **No dataset has national coverage locally.** Coverage outside Tamil Nadu is 3 pilot districts
  of groundwater; there is no rainfall or ET outside Tamil Nadu.
- **Per-asset counts only.** State rows report the largest single asset, with per-asset counts
  in the evidence. No unique count across overlapping assets is claimed.
- **Rainfall and ET availability** by state is UNKNOWN: no rainfall or ET registry exists locally.
- **No accuracy claims.** Nothing here supports any claim about model accuracy, nationally or
  otherwise.

## 11. Recommendations for M2–M5 (M2 blocked pending M1 approval)
- **M2 — groundwater collector.**
  - Base it on the pilot collector design (C01–C09, C11, C14) plus the stdlib/curl transport
    (C20).
  - Use windows narrow enough that one page of at most 1000 records holds the whole response.
  - Detect duplicate observation keys **across pages**, not just identical pages.
  - Archive raw bytes, request parameters and headers for every page.
  - Separate request completion from observation presence.
  - Reproduce the legacy test scenarios (C15, C25) as project tests.
  - The 17 pilot verified-empty windows and the empty-page/manual-review cases make good live
    regression probes once live calls are authorized.
- **M3 — groundwater collection.**
  - Import GW05 (pilot raw responses) only if the user restores or approves reading the
    Recycle Bin copy, and only after M2 re-validates the envelope format.
  - Otherwise re-collect the 4 pilot districts.
  - D: pages and NWDP files serve only as validation references.
- **M4 — rainfall.**
  - India-WRIS RainFall endpoint with the same pagination safeguards.
  - Keep CWC daily and hourly separate.
  - Treat missing rows as missing, never as zero.
- **M5 — ET.**
  - Reuse the ET client and contract tooling (C30–C33).
  - Re-collect Tamil Nadu (small), then other states via master endpoints.
  - Verify the unit and actual versus reference ET from official product metadata.
  - Never substitute pan evaporation.

## 12. Limitations
- Duplicate counts in the NWDP CSV exports are lower bounds (§1).
- Matching between NWDP and India-WRIS (OV-GW-04, OV-RF-02) is name-based and therefore
  ambiguous. Results are reported, never merged.
- The pilot collector's legacy tests were not run.
- Content of the derived files was checksummed, not profiled.
- The Recycle Bin copy is the only copy of the level-1 collector and its checkpoint. If the bin
  is emptied, GW05–GW08, GE18 and C01–C16 lose their evidence. `tools/verify_m1.py` reports such
  sources as inaccessible.
