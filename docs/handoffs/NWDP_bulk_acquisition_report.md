# Handoff Report — NWDP-BULK: National Water Data Portal bulk acquisition

## 1. Summary
- **Milestone ID:** NWDP-BULK (user brief "AquaViz Model 3 — NWDP Bulk Data Acquisition"). Decision record: `docs/decisions/ADR-0016-nwdp-bulk-source.md`.
- **Responsible session:** Claude Code implementation session.
- **Role:** implementation.
- **Date and time:** 2026-12-05 09:55 +05:30. The work ran from 2026-12-04 to 2026-12-05.
- **Resulting status:** REVIEW PENDING. This work needs independent verification by a separate Claude Code session (ADR-0013) and the user's authorization. `MILESTONES.md` and `config/project.json` were **not** edited, so the status is recorded here only.

### Outcome in one paragraph
- **Catalogue:** the official NWDP CKAN catalogue (`https://nwdp.nwic.gov.in/api/3/action`, licence "Other (Open)", public, no login, CAPTCHA or registration) lists 574 packages. Of these, 157 packages and 866 resources are relevant. 780 groundwater and rainfall files were selected.
- **Downloads:** 779 of the 780 files were downloaded and verified (17.21 GB).
  - 775 match the publisher's MD5 and 4 are checked by size only, because no hash is published.
  - The remaining file (Punjab groundwater telemetry, 776 MB) failed its MD5 check and stays retryable.
- **Normalization:** 105.4 M rows from 2020-01-01 onward were normalized into `data/processed/nwdp/`.
  - Groundwater: 94,057,464 rows.
  - Rainfall: 11,369,098 rows.
- **Nationwide coverage:**
  - Groundwater has observations for 33 of 36 states/UTs (none for Ladakh, Lakshadweep or Sikkim).
  - Rainfall has observations for all 36.
- **Four-state comparison:** a comparison with India-WRIS was produced for Madhya Pradesh, Odisha, Rajasthan and Tamil Nadu, together with a per-district source recommendation.
- **Collectors:** no India-WRIS collector, checkpoint, gate, counter or rate policy was touched.

## 2. Files created
| Path | Purpose |
|---|---|
| `level_nwdp_bulk/__init__.py` | Package marker |
| `level_nwdp_bulk/settings.py` | Config loader with guards (host pin, HTTPS/443, concurrency = 1); `CODE_VERSION = nwdp-bulk-0.1.6` |
| `level_nwdp_bulk/checkpoint.py` | SQLite checkpoint and lock: catalogue snapshots, resources, downloads, attempts, processing |
| `level_nwdp_bulk/catalogue.py` | CKAN discovery, snapshot storage, relevance and priority classification, mode and frequency from resource names |
| `level_nwdp_bulk/download.py` | Streaming download that resumes with Range/If-Range and ETag; checks disk and RAM; checks size, HTML responses and MD5; stores files content-addressed, read-only, with sidecars |
| `level_nwdp_bulk/inspect_files.py` | Schema, encoding, date-format and header detection |
| `level_nwdp_bulk/normalize.py` | Normalization to gzip CSV partitions, quarantine, duplicate and conflict handling, station-identity rules |
| `level_nwdp_bulk/geo.py` | State polygons and LGD district resolution from existing local references (read-only) |
| `level_nwdp_bulk/coverage.py` | Coverage from the observations themselves, coordinate/label checks, records repeated across resources |
| `level_nwdp_bulk/reconcile.py` | Reads India-WRIS raw files read-only, pairs stations, compares station-days and values |
| `level_nwdp_bulk/pipeline.py` | process / verify / coverage / compare / reports |
| `level_nwdp_bulk/collect_nwdp.py` | Command line: `--discover --download --status --process --verify --coverage --compare-india-wris --reports` |
| `level_nwdp_bulk/tests/{__init__,fixtures,test_nwdp_bulk}.py` | 32 offline tests (temporary directories, fake server, no network) |
| `config/nwdp_bulk.json` | Source, paths, limits, target start 2020-01-01, pilot states |
| `docs/decisions/ADR-0016-nwdp-bulk-source.md` | Decision record |
| `docs/handoffs/NWDP_bulk_acquisition_report.md` | This report |
| `data/raw/nwdp/` | Catalogue snapshot and 779 raw files plus `.meta.json` sidecars (read-only, content-addressed) |
| `data/processed/nwdp/` | Normalized partitions and quarantine files |
| `data/checkpoints/nwdp_bulk.sqlite`, `nwdp_processing.sqlite` | NWDP-only checkpoints |
| `data/audit/nwdp/*` | Reports (see section 6) |
| `logs/nwdp_collection/*` | Run logs, console logs and India-WRIS checkpoint snapshots |

## 3. Files modified
None outside the new paths above. No other project files were edited, including `MILESTONES.md`, `config/project.json`, the level1–level4 code and tests, and the India-WRIS checkpoints and raw data.

## 4. Files removed
None. Stale `.tmp` partial outputs from runs that were interrupted were replaced by reprocessing. Raw files were never removed or overwritten.

## 5. Commands executed (final runs)
All commands are `.venv\Scripts\python.exe -B level_nwdp_bulk\collect_nwdp.py …`; logs are in `logs/nwdp_collection/`.

```text
--discover                                        -> exit 0; 574 packages, 866 relevant resources, 780 selected
--download --datasets groundwater rainfall --priority 1        -> 141/142 COMPLETE (4.12 GB)
--download --datasets groundwater rainfall (priorities 1-3, several resume passes)
                                                  -> final pass: 777 SKIPPED_UNCHANGED, 2 COMPLETE, 1 MD5_MISMATCH (exit 3)
--process --datasets groundwater rainfall (final_chain2) -> stopped by the RAM guard (295 MiB free < 300 MiB), exit 3; resumed:
--process --datasets groundwater rainfall (final_chain3) -> 111 processed, 665 unchanged, 0 failed, exit 0; then 2 more, exit 0
--coverage                                        -> exit 0
--compare-india-wris --states "Madhya Pradesh" "Odisha" "Rajasthan" "Tamil Nadu" -> exit 0 (India-WRIS snapshot 2026-12-04T19:33:34Z)
--reports                                         -> exit 0
--verify                                          -> exit 0; files_checked 779, ok 779, problems [], partial_files [], result PASS
.venv\Scripts\python.exe -B -m unittest discover -s level_nwdp_bulk/tests -t .   -> Ran 32 tests, OK
```

## 6. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| NWDP offline suite (32 tests) | `-m unittest discover -s level_nwdp_bulk/tests -t .` | PASS | Rerun 2026-12-05 after the final chain |
| Raw integrity re-hash | `--verify` | PASS | 779/779: 775 `PUBLISHER_MD5_MATCH`, 4 `SIZE_ONLY`; read-only flags and sidecars OK; 0 missing processed outputs |
| Group Y static test `test_j_only_the_transport_module_imports_a_network_library` | level1 suite | FAIL (already failing) | Already failed before this work; see section 7 |
| Full level1 suite | — | NOT RUN | Its data guard treats changes made by live collectors to `data/` as corruption, and the brief forbids that. Run it only when nothing is writing to `data/` |

### Reports in `data/audit/nwdp/`
- `dataset_inventory.csv` (866 rows) and `download_manifest.csv` (780 rows).
- `nationwide_groundwater_coverage.csv` and `nationwide_rainfall_coverage.csv`.
- `*_coverage_by_state_year.csv`, `*_state_presence.csv`, `*_coordinate_label_mismatches.csv`, `*_cross_resource_duplicates.csv`, `coverage_summary.json`.
- `four_state_groundwater_comparison.csv`, `four_state_rainfall_comparison.csv`, `four_state_source_selection.csv`, `source_gap_analysis.json`.
- `bulk_collection_summary.json`.

### Key figures (from the outputs above)
| | Groundwater | Rainfall |
|---|---|---|
| Files selected / complete | 308 / 307 | 472 / 472 |
| Bytes downloaded | 14,149,689,283 | 3,060,727,326 |
| Files NORMALIZED / NO_DATA_ROWS / UNSUPPORTED_SCHEMA | 246 / 48 / 13 | 422 / 50 / 0 |
| Rows read | 102,457,981 | 21,012,974 |
| Rows before 2020 (counted only) | 7,834,857 | 5,925,168 |
| Rows normalized | 94,057,464 | 11,369,098 |
| Rows quarantined | 555,877 | 3,374,929 |
| …of which conflicting duplicates | 130,558 | 99,414 |
| States/UTs with observations | 33 / 36 | 36 / 36 |
| Coordinate vs label mismatches (stations) | 178 | 69 |
| Identical records repeated across resources | 182,537 | 9,998 |

Rainfall quarantine is mostly missing values (blank telemetry hours).

### Four-state groundwater (NWDP)
| State | Type | Rows | Period | Stations | LGD districts |
|---|---|---|---|---|---|
| Madhya Pradesh | Manual | 139,883 | 2020-01 – 2025-11 | 6,633 | 51/55 |
| Madhya Pradesh | Telemetry | 5,557,270 | 2021-01 – 2026-12-03 | 1,412 | 52/55 |
| Odisha | Manual | 26,939 | 2020-01 – 2025-01 | 2,492 | 30/30 |
| Odisha | Telemetry | 4,265,955 | 2020-01 – 2026-12-03 | 1,000 | 30/30 |
| Rajasthan | Manual (2 files) | 63,966 + 67,600 | 2020 – 2024 | 8,429 / 9,085 | 33/41 |
| Rajasthan | Telemetry | 3,432,309 | 2020-01 – 2026-12-03 | 1,633 | 33/41 |
| Tamil Nadu | Manual | 282,612 | 2020-01 – 2026-06 | 6,013 | 38/38 |
| Tamil Nadu | Telemetry | 7,973,657 | 2020-01 – 2026-12-03 | 4,067 | 38/38 |

### Comparison with India-WRIS (four states, snapshot 2026-12-04T19:33Z)
| | Groundwater | Rainfall |
|---|---|---|
| NWDP station-days | 5,717,746 | 782,658 |
| India-WRIS station-days | 703,871 | 217,008 (Madhya Pradesh only) |
| In both | 549,516 | 29,917 |
| NWDP only | 5,168,230 | 752,741 |
| India-WRIS only | 154,355 | 187,091 |
| Same timestamp, same value | 2,098,272 | 82,717 |
| Same timestamp, different value | 92,710 | 58,353 |
| Same timestamp, opposite sign | 2,071 | 0 |

**Source recommendations** (`four_state_source_selection.csv`, advisory only):
- Groundwater: NWDP 282, BOTH 35.
- Rainfall: NWDP 264, BOTH 34, INDIA-WRIS 3.
- `sufficient_for_assessment_unit_features` = NOT DETERMINED.

## 7. Blockers
- **No access blocker:** NWDP is open and public, and no authentication or CAPTCHA was met or bypassed.
- **Group Y test conflict.** `test_j_only_the_transport_module_imports_a_network_library` already failed before this work; it flags the level2, level3 and level4 modules and `.venv_geo`. `level_nwdp_bulk/download.py` adds one more entry. The test's scope needs an owner decision, and it was not edited (ADR-0016).

## 8. Pending tasks
1. **Punjab groundwater telemetry file** (2021–2025, six-hourly, 776,425,656 bytes). The transfer completed, but its MD5 `1b7ec40b…` does not match the declared `02f7939f…`. The file is kept as FAILED and retry-eligible.
   - The next `--download` makes a full second transfer. If the second transfer produces identical bytes, the file is recorded as `PUBLISHER_MD5_MISMATCH_REPRODUCIBLE`, which points to a stale catalogue hash.
   - It is not a four-state file.
2. **13 unsupported groundwater files** were not normalized, by design, pending a semantic decision:
   - **11 CWC "Well Water Level Daily" files** (Varanasi, Mirzapur, Prayagraj, Shahazadpur, Bhitaura, Kanpur, Ankinghat, Fatehgarh, Azmabad, Hathidah, Gandhighat). They contain both a well level and a river level, and the well level may be an elevation above mean sea level rather than a depth.
   - **"Ground Water Level Manual Monthly 1990 - 2025"** and **"Ground Wate[r] Level Manual Monthly Maharashtra (1970 - 2025)"**: their layouts are not recognised.
3. **SGWD-Telangana manual monthly file:** 108,167 rows have an empty state label, so they show as `UNRESOLVED_STATE_LABEL`. They were not assigned to a state.
4. **Unresolved district names** that are missing from the M7 crosswalk alternates (M7 data was not edited):
   - Madhya Pradesh: Khandwa, Khargone, Narsinghpur, Nimach.
   - Tamil Nadu: Nilgiris, Thoothukudi, Tiruvallur, Tiruvarur, Kanyakumari.
   - Rajasthan resolves 33 of 41 districts.
5. **The comparison is a snapshot.** Most India-WRIS windows were still PENDING (for example, Madhya Pradesh groundwater 6,066 PENDING). India-WRIS raw rainfall exists only for Madhya Pradesh. "NWDP only" counts include windows India-WRIS has not fetched yet. Rerun `--compare-india-wris` after the collections progress.

## 9. Next recommended action
- **Independent verification:** a separate Claude Code session should verify this work. Suggested checks:
  - `--verify`;
  - the 32 offline tests;
  - spot-check raw → processed rows for a sample of files;
  - review the semantic choices listed in section 10.
- **User decisions:**
  - the CWC well-file semantics;
  - whether to narrow the India-WRIS scope by district (the recommendations are advisory);
  - the group Y test scope;
  - the M7 district alternates.
- **India-WRIS collectors are running again.** They were restarted at 09:52 on 2026-12-05 by the user or another session, after this work's chain had finished. Any later NWDP `--compare-india-wris` run only reads their checkpoints, through a SQLite backup snapshot. Do not run NWDP processing jobs when free RAM is low; the RAM guard stops them cleanly.

## 10. Changes requiring independent review
- **Values are kept as published.** There is no sign flip: telemetry depths are negative and manual depths positive, and the 2,071 opposite-sign same-timestamp cases reflect this. There is no unit conversion, and unknown units stay `UNKNOWN`.
- **Conflicting duplicates are quarantined in full.** When one station and time carry several different values, every row in the group is quarantined and none is chosen. One real example from the source: Odisha telemetry rainfall of 1 mm and 476 mm for the same station and hour.
- **Mode and frequency come from the file.** The value header, then the resource name, override package metadata. Each override is recorded in `mode_source` and `selection_reason`.
- **Derived station keys.** Where a file has no station ID, the key is `name@lat,lon` (`published_name_with_coordinates`) or `village@lat,lon` (`derived_village_coordinates`, for Rajasthan GWD monthly).
- **IMD rainfall.** IMD district and state values are aggregates (`aggregate_name`), not station data.
  - IMD daily normals are stored only as `normal_value`, never as observations.
  - The IMD files hold a rolling window (2026-08-19 to 2026-12-03), not history.
  - Monthly values are never expanded to daily, and district rainfall is never assigned to firkas.
- **Coordinate/label mismatches are reported, not corrected:** 178 groundwater and 69 rainfall stations.
- **No new dependencies:** standard library only.
- **No extraction-stage values** are produced or used as predictors.
