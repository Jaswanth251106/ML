# Verification Report — M1: Existing Code and Data Reuse

## 1. Summary
- **Milestone ID:** M1
- **Responsible agent:** Claude Code
- **Role:** verification. This is the independent review of Codex's M1 correction rounds:
  `docs/handoffs/M1_implementation_report.md` §12 (six corrections) and §13 (RF14/GW20
  geographic granularity).
- **Date and time:** 2026-12-02 17:19 +05:30.
- **Resulting milestone status:** **COMPLETED**.
- **Independence:** Claude Code wrote the original M1 implementation (handoff §1–11). Codex
  reviewed it independently, and the user then assigned the corrections to Codex. Claude Code
  wrote none of the correction code or data reviewed here. Every figure below was recomputed
  with Claude Code's own read-only scripts or by running the checks directly. None was copied
  from Codex's report.
- **Verdict:** all six requested checks **PASS**. No blocking issue was found.

## 2. Files created
| Path | Purpose |
|---|---|
| `docs/milestone_reports/M1_verification_report.md` | This report (required by `verify_m0`/`verify_m1` for COMPLETED) |

## 3. Files modified
| Path | Change |
|---|---|
| `MILESTONES.md` | M1 is COMPLETED (table and section) with a verification note. The M2 hold note now lists the conditions for resuming. M2 stays BLOCKED |
| `config/project.json` | M1 is COMPLETED. Nothing else changed: M2 stays BLOCKED and `current_milestone` stays M2 |

| `tools/tests/test_m0_foundation.py` | Test-only fixture fix. `test_m0_completed_requires_verification_report` copied the live config into a temporary root that held only M0's report. Once M1 was COMPLETED, the test failed because M1's report was missing there. The fixture now writes placeholder reports for milestones other than M0 that are already COMPLETED, and the test asserts on M0's message. The check it exercises is unchanged |

No data, audit table, catalogue or verifier was modified. No legacy location was written.
After the status change: 63/63 `tools/tests` OK, `verify_m0` PASS, `verify_m1 --full` PASS
(11,765 checksums, `M1=COMPLETED`), and 100/100 `level1_groundwater/tests` OK.

## 4. Files removed
None.

## 5. Commands executed
```text
python -I scratchpad\m1_indep_check.py              -> RF14 MATCH, GW20 MATCH (details in §6)
python -I scratchpad\m1_spot_gw07_gw09.py           -> GW07 83 files / 1,539,792 rows; GW09 713 bodies / 318,527 records / 2 unreadable
python scratchpad\m1_regen_compare.py               -> RESULT ALL IDENTICAL (12/12 deliverables)
python -m unittest discover -s tools/tests -t .     -> Ran 63 tests, OK (0 skipped)
python tools\verify_m0.py                           -> RESULT: PASS
python tools\verify_m1.py --full                    -> RESULT: PASS, checked=11765 (full) mismatches=[], snapshot delta 0/0/0
python -m unittest discover -s level1_groundwater/tests -t .  -> Ran 100 tests, OK (M2 code untouched)
```
The scratchpad scripts are outside the project and open every legacy file read-only.
`m1_regen_compare.py` rebuilds each deliverable in memory with `tools/m1_audit/reports.py`
and writes nothing.

## 6. Tests performed and actual results
| # | Requirement | How it was checked | Result |
|---|---|---|---|
| 1 | RF14 = 646 district + 17 statewide = 663 | Parsed `E:/Aqua/data/raw/agriculture_historical/rainfall_by_district.csv` (46,037 bytes, SHA-256 `e4e98b9e…faf20`) with `csv` directly. There are 663 rows: 646 have a district code and a non-state label, and 17 have a blank code and the label `Tamil Nadu (State)`. No row falls in neither group, and the stripped and strict comparisons agree. There are 38 distinct district codes, each with exactly one name, and 0 exact duplicate rows. All statewide rows are `2024-25`, printed pages 96–101 | **PASS** |
| 2 | GW20 = 494 district + 13 statewide = 507 | Same method on `ground_water_level.csv` (19,726 bytes, SHA-256 `10f22112…dd4413`). There are 507 rows: 494 district and 13 statewide, with no row in neither group. There are 38 district codes, each with one name, and 0 duplicates. Statewide rows are `2024-25`, pages 102–103 | **PASS** |
| 3 | All 1,170 summary records excluded from raw station coverage | `groundwater_legacy_coverage.csv` asset IDs: GW01–05, GW09, GW12, GW15. `rainfall_legacy_coverage.csv`: RF01–07. `et_legacy_coverage.csv`: ET01–02. No table has an RF14 or GW20 row. The exclusion is structural: `build_coverage` skips any asset that is not `RAW_OBSERVATIONS` or has `equivalent_to_dataset: false`, and both assets are `DERIVED_SUMMARY` with `equivalent_to_dataset: false` | **PASS** |
| 4 | Catalogue, manifests and audit consistent | Catalogue entries: `DISTRICT_AND_STATE_SUMMARY`, `DERIVED_SUMMARY`, and the split stated in `justification`. Each manifest has one row per asset, and its `record_count` (663/507), `size_bytes`, `sha256` (equal to my own hash), `district_count` 38 and `justification` match both the catalogue and the source. The audit narrative (§3 lines 67–69 and §4 lines 103–106) and handoff §13 state the same split. A standalone-ID search finds RF14/GW20 only in their own manifest rows (other substring hits are the root ID `D_GW2000`) | **PASS** |
| 5 | Regression test validates the source CSVs | `DeliverableTests.test_summary_geography_and_station_coverage` reads the legacy CSV itself, not a cached profile. It checks the total and both splits with disjoint predicates, so district + statewide = total means every row is classified. It also checks that the catalogue, manifest and audit text all state the split, the content class and observation level, that `record_count` equals the recount, and that neither asset is in its dataset's coverage table. It ran (63 run, 0 skipped) and passed | **PASS** |
| 6 | No regressions in M1 outputs | All 12 deliverables rebuilt in memory from the current config, generator and work profiles are **identical** to the files on disk, cell by cell. `verify_m1 --full`: 11,765 source checksums reproduce. The legacy snapshot shows 0 added, 0 removed and 0 modified, with no missing roots. `verify_m0`: PASS | **PASS** |
| — | Spot check of §12 recounts | GW07: 83 `.csv.gz` files, 1,539,792 data rows (header excluded), equal to §12. GW09: 713 `.body` files, 318,527 records in parseable `data` lists, 2 bodies unreadable as JSON, equal to §12 | **PASS** |

Codex's figures (63 tests, 11,765 checksum checks) were reproduced independently.

**Scope limits, stated honestly.** I did not re-derive every value in the §12 corrections.
- The GW10 field-by-field comparison, the ET unit and definition records, and the C03
  Retry-After reproduction were checked only through the deliverables and verifiers above.
- The regeneration check confirms the deliverables match the cached work profiles and
  overlap results. It does not re-profile every legacy source; the full checksum pass
  confirms those sources are unchanged since profiling.

## 7. Blockers
None for M1.

These still need attention outside M1:
- **M0 is still REVIEW PENDING.** M1 was authorized with a recorded deviation from its "M0
  COMPLETED" prerequisite. Codex re-verification of M0 is still outstanding.
- **The Recycle Bin copy of `E:\classification model` is still the only source of the
  CLSMODEL evidence** (GW05, GW07). Do not empty the Recycle Bin. Restoring it is the user's
  decision.

## 8. Pending tasks
These are carried over unchanged, and none blocks M1:
- The user should confirm that the D: folders are AquaViz data to protect.
- ET unit and actual versus reference ET are UNVERIFIED until official evidence is found (M5).
- C03 must be modified to honour the full Retry-After delay before any reuse (M2).

## 9. Next recommended action
- M1 is approved. **M2 stays BLOCKED and must not resume automatically.** It may resume only
  after the user explicitly lifts the hold, and after the M2 safety prerequisites recorded in
  `MILESTONES.md` (M2 → Hold) are addressed.
- No M2 collection, no M3 work and no further live API requests follow from this approval.

## 10. Changes requiring independent review
- The status change only (M1 → COMPLETED in `MILESTONES.md` and `config/project.json`). The
  M2 hold note in `MILESTONES.md` was reworded to list the resume conditions.
- The test-fixture fix in `tools/tests/test_m0_foundation.py` (see §3).
