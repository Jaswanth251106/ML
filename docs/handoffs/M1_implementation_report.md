# Handoff Report — M1: Existing Code and Data Reuse

## 1. Summary
- **Milestone ID:** M1
- **Responsible agent:** Claude Code
- **Role:** implementation
- **Date and time:** 2026-12-02, about 14:45 local (UTC+05:30)
- **Resulting milestone status:** REVIEW PENDING

M1 audited the older AquaViz assets read-only: groundwater level, rainfall and
evapotranspiration separately, plus GEC labels and the legacy collectors. It produced the 12
required tables in `data/audit/m1/` and the audit report
`docs/milestone_reports/M1_existing_assets_audit.md`.
- No data was downloaded, copied or moved.
- No collector was run, and India-WRIS was not contacted.
- No legacy file or checkpoint was changed. The legacy snapshot diff is empty.
- No model was trained.

**Deviation from prerequisites.** `MILESTONES.md` lists "M0 COMPLETED" as M1's prerequisite. M0
is still REVIEW PENDING, with Codex re-verification outstanding. The user explicitly authorized
M1 with the M1 brief. This is recorded in `MILESTONES.md`.

## 2. Files created
| Path | Purpose |
|---|---|
| `config/m1_legacy_sources.json` | Catalogue of legacy roots, legacy claims and 60 assets (GW01–GW19, RF01–RF13, ET01–ET09, GE01–GE19), each with a reuse decision and justification |
| `config/m1_collector_components.json` | 35 collector components, each with classification, reasoning and M2 action |
| `tools/m1_audit/__init__.py`, `common.py` | Safe I/O: refuses writes outside the project or into legacy roots; checksums; date/value/coordinate parsing; `SqliteCopy` (read-only temp copy, original SHA-256 checked before and after) |
| `tools/m1_audit/profilers.py` | Streaming profilers for NWDP CSV/JSONL, India-WRIS page folders, pilot gzip archive, ET responses and exports, pan evaporation, label tables |
| `tools/m1_audit/checkpoints.py` | Audits the pilot, `E:\MODEL` and ET checkpoints against their raw archives and the legacy claims |
| `tools/m1_audit/overlap.py` | Key-set and digest comparisons across assets (report-only, no merge) |
| `tools/m1_audit/reports.py` | Builds the 12 deliverables and `m1_deliverables.schema.json` |
| `tools/run_m1_audit.py` | Runs the phases snapshot, hash, profile, checkpoints, overlap, reports (offline) |
| `tools/verify_m1.py` | M1 acceptance checker (PASS / FAIL / BLOCKED; `--full` re-hashes sources) |
| `tools/tests/test_m1_audit.py` | 27 offline tests |
| `docs/decisions/ADR-0003-milestone-aware-foundation-checks.md` | Why `verify_m0.py` now follows the current milestone |
| `docs/milestone_reports/M1_existing_assets_audit.md` | The M1 audit report |
| `docs/handoffs/M1_implementation_report.md` | This handoff |
| `data/audit/m1/*.csv` (12), `m1_deliverables.schema.json` | Deliverables (audit tables only, no data copies) |
| `data/audit/m1/work/` | Intermediate evidence: snapshot, checksum cache, per-asset profiles, checkpoint audit, overlap results, pilot per-pair completion |
| `logs/m1_*.log` | Run, test and verifier logs |

## 3. Files modified
| Path | Change |
|---|---|
| `tools/verify_m0.py` | Milestone-aware (ADR-0003). Later milestones must still be NOT STARTED, and COMPLETED needs a verification report. `data/audit/m<N>/` report files (.csv/.json/.md, ≤ 25 MB) are allowed only for started milestones; everything else under `data/` is still flagged |
| `tools/tests/test_m0_foundation.py` | Tests follow the configured current milestone; added tests for later-milestone rejection and for report areas |
| `config/project.json` | `current_milestone` M1; M1 REVIEW PENDING; D: folders added to `read_only_references`; note on the Recycle Bin location |
| `MILESTONES.md` | M1 row and section REVIEW PENDING with outputs, acceptance criteria, deviation and blockers |
| `AGENTS.md`, `CLAUDE.md` | Same edit to the shared block: D: folders and the Recycle Bin copy are read-only; `verify_m1` and `run_m1_audit` commands |
| `README.md` | Current milestone; `verify_m1` command |
| `docs/architecture/legacy_inspection_notes.md` | Header marks the pre-M1 notes as superseded by the M1 audit |

## 4. Files removed
None. Temporary SQLite copies were created in `logs/m1_tmp/` and removed automatically; the
folder is empty.

## 5. Commands executed
All were run with `E:\classification\.venv\Scripts\python.exe`.
```text
tools/run_m1_audit.py --phase snapshot     ->  exit 0; 11,676 legacy files recorded (size, mtime)
tools/run_m1_audit.py --phase hash         ->  exit 0; 11,676 files, 19.29 GB hashed in 113 s
tools/run_m1_audit.py --phase profile      ->  exit 0; all assets profiled in 1,321 s, no errors
tools/run_m1_audit.py --phase checkpoints  ->  exit 0; 34 checks (run twice; see section 10)
tools/run_m1_audit.py --phase overlap      ->  exit 0; 52 comparisons in 170 s (run twice; see section 10)
tools/run_m1_audit.py --phase reports      ->  exit 0; 12 tables written
-m unittest discover -s tools/tests -t . -v ->  exit 0; Ran 60 tests, OK (0 skipped)
tools/verify_m0.py                          ->  exit 0; RESULT: PASS
tools/verify_m1.py --full                   ->  see section 6
```

## 6. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| Offline unit tests (M0 + M1) | `-m unittest discover -s tools/tests -t . -v` | PASS | 60 tests, 0 failures, 0 skipped. Log: `logs/m1_tests.log` |
| Manifest schema and allowed values | `test_m1_audit` `SeparationTests`, `DeliverableTests` | PASS | |
| Checksum reproducibility | `ChecksumTests` | PASS | Multi-chunk SHA-256 matches hashlib; tree digest is order-independent |
| Missing source handled | `test_missing_source_is_reported_not_raised` | PASS | |
| Date filtering at the 2019-12-31 / 2020-01-01 boundary | `test_counts_date_filter_and_duplicates` | PASS | |
| Duplicate and conflict counting, block re-entry | `ProfileTests` | PASS | |
| Dataset separation; raw vs derived; pan evaporation kept out of ET | `test_mixing_datasets_or_levels_or_variables_fails` | PASS | |
| No writes to old projects | `SafetyTests` | PASS | Includes `SqliteCopy` leaving the original byte-identical with no sidecars |
| VERIFIED SOURCE EMPTY needs an archived, checksummed envelope | `test_verified_source_empty_only_with_evidence` | PASS | |
| No summing across overlapping assets | `test_state_counts_are_never_summed_across_overlapping_assets` | PASS | |
| Foundation check | `tools/verify_m0.py` | PASS | Log: `logs/m1_verify_m0.log` |
| M1 acceptance check | `tools/verify_m1.py --full` | see §11 | Log: `logs/m1_verify_m1_full.log` |
| Legacy collector test suites (C15, C25, C36) | — | NOT RUN | In the Recycle Bin or needing httpx/pandas/numpy, which are not installed; classified NOT VERIFIED |

## 7. Blockers
- **Recycle Bin.** `E:\classification model` (the level-1 pilot collector) was deleted at 06:38
  UTC on 2026-12-02, before this session. It exists only in the Recycle Bin and was audited
  there read-only. **The user must decide whether to restore it.** Until then, GW05 (pilot raw
  responses) cannot be imported into the project. Emptying the bin would destroy GW05–GW08,
  GE18 and the evidence for components C01–C16.
- **M0 verification.** M0 is not COMPLETED; Codex re-verification is outstanding.

## 8. Pending tasks
- Codex verification of M1, writing `docs/milestone_reports/M1_verification_report.md`.
- The user should confirm:
  1. restore the Recycle Bin folder, or leave it as is;
  2. that the four D: folders are AquaViz data to protect (they were not named in the brief);
  3. whether NWDP (CKAN) is an acceptable source channel. It is not the India-WRIS dataset API.

## 9. Next recommended action
- Codex verifies M1.
- M2 (Groundwater Collector Development) starts only after explicit user authorization. It was
  **not** started.

## 10. Changes requiring independent review
- **`tools/verify_m0.py` relaxes an M0 rule** (ADR-0003). Please review that only report files
  of started milestones are allowed, and that data files are still flagged.
- **Changes made during the audit.** Each was made because the evidence required it. Please
  review each:
  1. **ET failed-task check.** It now compares on the same basis as the legacy claim (all
     scheduled phases: 311 collection + 3 availability = 314) and shows the per-phase split.
     It previously reported a false MISMATCH (314 against 311).
  2. **D: empty pages.** Districts with an empty D: page were first classed VERIFIED SOURCE
     EMPTY. They were **downgraded to SOURCE UNVERIFIED**, because those pages store no request
     parameters. The folders also contain district spelling variants (for example
     Villupuram/Viluppuram), so an empty answer may reflect the request. Only the 17 pilot
     windows, with archived and checksummed envelopes, remain VERIFIED SOURCE EMPTY.
  3. **State coverage rows.** They first summed records across overlapping assets (12.9 M for
     Tamil Nadu groundwater, double-counting GW03/GW04 and the D: downloads). They now give the
     largest single asset, with per-asset counts in the evidence.
  4. **Repeated ET bodies.** The 18 repeated bodies in ET01 are INFO, not MISMATCH: one body per
     request across overlapping windows, deduplicated by the checkpoint.
  5. **Leap years.** The ET partial-year test now allows for leap years.
  6. **Label disagreements.** `label_agreement` reports a breakdown of disagreement types.
  7. **Justifications.** GW04, RF05, GW12 and GW15 were updated from evidence (OV-GW-01,
     OV-RF-01, the stale GW12 run summary, OV-GW-02). C05's M2 action was corrected: GW15
     shows unstable pagination, not identical repeated pages.
- **Line endings.** Scripted edits briefly converted nine text files to CRLF. They were
  normalized back to LF; no content changed.
- **Points to spot-check:**
  - the GW12 vs GW15 pagination finding (OV-GW-02 rows);
  - the 17 VERIFIED SOURCE EMPTY rows;
  - `collector_component_reuse_matrix.csv`;
  - pan evaporation (ET08) excluded from ET coverage;
  - every reported legacy claim against `checkpoint_and_archive_audit.csv`.

## 11. M1 acceptance check output
**`tools/verify_m1.py --full`** (`logs/m1_verify_m1_full.log`). This run started while this
handoff was still being written, so its only FAIL is "document present:
docs/handoffs/M1_implementation_report.md". Every other check passed:
- **checksums reproduce:** `checked=11763 (full) mismatches=[]`;
- **legacy roots unchanged since the M1 snapshot:** `{'added': 0, 'removed': 0, 'modified': 0}`;
- every manifest source path is accessible;
- schemas, separation and the milestone register are consistent.

**`tools/verify_m1.py`, rerun after this handoff existed** (`logs/m1_verify_m1.log`): exit 0.
```text
[PASS] deliverable CSVs present            12 files in data/audit/m1
[PASS] document present: docs/milestone_reports/M1_existing_assets_audit.md
[PASS] document present: docs/handoffs/M1_implementation_report.md
[PASS] deliverable schemas and allowed values
[PASS] manifests: one dataset each, decision/justification/checksum present
[PASS] separation of datasets and of raw vs derived observations
[PASS] GEC label assets kept out of environmental coverage
[PASS] every manifest source path is accessible
[PASS] checksums reproduce                 checked=143 (sampled) mismatches=[]
[PASS] legacy roots unchanged since the M1 snapshot   added 0, removed 0, modified 0
[PASS] no downloaded data, checkpoints or model artifacts in the project
[PASS] milestone register consistent       M1=REVIEW PENDING later_started=[]
RESULT: PASS
```
`logs/m1_tmp/` is empty after all runs.


## 12. Correction handoff after independent findings (2026-12-02)

The user assigned Codex implementation ownership for these six corrections. Sections 1-11
record the original implementation. M1 remains REVIEW PENDING for independent Codex
re-verification. M2 previously started under an explicit prerequisite deviation and is now
BLOCKED until M1 approval. The current_milestone pointer remains M2 to preserve that history.

- Added GW20 (507 groundwater summary rows) and RF14 (663 rainfall summary rows). Each
  covers 38 district codes. Both are district-period summaries outside station coverage.
- Recounted all 83 GW07 gzip CSVs by relative path. The 1,539,792 physical rows comprise
  769,896 cleaned rows plus their valid and exception partitions. GW07 remains excluded.
  Recounted all 713 GW09 collection bodies, including probes and retries. The 539
  checkpoint-linked bodies contain 318,447 rows. The full archive yielded 318,527 parseable
  rows with two unreadable-as-JSON bodies. Compared each parsed GW10 export record against
  these bodies using every field. All 91 matched, so GW10 stays excluded from raw coverage.
- Recorded both the ET unit and actual versus reference ET as UNVERIFIED pending official
  evidence. Updated the archived overlap assessment and its generator.
- Reproduced C03's 180-second result for a 600-second Retry-After using its isolated delay
  function. Classified C03 as REUSABLE WITH MODIFICATION and documented the full-delay
  requirement for M2. Legacy code was read in place.
- Confirmed the missing original collector directory and located its source, raw responses
  and checkpoint under the Recycle Bin root. Section 2 of the corrected audit gives the
  exact locations and archive/checkpoint digests. Future availability remains uncertain.

### Files changed in this correction round

| Directory | Files |
|---|---|
| Project root | `MILESTONES.md` |
| `config/` | `m1_legacy_sources.json`, `m1_collector_components.json`, `project.json` |
| `tools/` | `run_m1_audit.py`, `m1_audit/profilers.py`, `m1_audit/reports.py`, `tests/test_m1_audit.py` |
| `data/audit/m1/` | `groundwater_source_manifest.csv`, `rainfall_source_manifest.csv`, `evapotranspiration_source_manifest.csv`, `groundwater_legacy_coverage.csv`, `existing_project_inventory.csv`, `collector_component_reuse_matrix.csv`, `checkpoint_and_archive_audit.csv`, `cross_project_overlap_audit.csv`, `missing_national_coverage_assessment.csv` |
| `data/audit/m1/work/` | `build_summary.json`, `overlap_results.json`, `profiles/GW07.json`, `profiles/GW09.json`, `profiles/GW20.json`, `profiles/RF14.json` |
| `docs/` | `handoffs/M1_implementation_report.md`, `milestone_reports/M1_existing_assets_audit.md` |

### Correction checks

- Project venv, unittest discovery under `tools/tests`: 62 passed, 0 skipped.
- `tools/verify_m0.py`: PASS.
- `tools/verify_m1.py --full`: PASS. All 12 deliverables present, all source paths accessible, 11,765 checksum checks with zero mismatches. Legacy snapshot delta: 0 added, 0 removed, 0 modified, 0 missing roots. This is the implementation self-check. Independent approval remains outstanding.

## 13. Geographic granularity correction

Codex implemented the user-assigned RF14 and GW20 correction. RF14 contains 646 district
records and 17 statewide records. GW20 contains 494 district records and 13 statewide
records. Both sources identify statewide records with the label `Tamil Nadu (State)` and a
blank district code. All 1,170 summary records are excluded from raw station coverage.

Updated the source catalogue and audit narrative. Regenerated only the rainfall and
groundwater source manifests. The new offline regression test recounts both source CSVs,
checks the published splits, and checks each coverage table for the excluded asset.
The 63-test suite, foundation check, and full M1 verifier passed. All 11,765 checksum
checks matched. The legacy snapshot showed zero additions, removals or modifications.
The correction is ready for independent review. M1 is REVIEW PENDING and M2 is BLOCKED.
