# AquaViz combined preliminary verification of M0, M1 and M2

3 December 2026 · OpenAI Codex · Offline technical audit · E:\classification

## A. Executive summary

**M2 has a reproducible false completion.** The two exact Revision 4 reproductions now give the required results. However, after an invalidated receipt, one incorrect HTTP status in the SQLite attempt ledger causes Revision 5 to discard a still-intact archived 20-record requirement. It accepts 11 records as complete and exports all 11 as verified telemetry. Two independent fixture runs reproduced the result. The genuine 30-request sample remains intact.

The foundation and full M1 commands both exited 1 on a shared workspace check. Six M3 offline planning files under logs/ fall outside its allowed file types. All 11,765 M1 checksum checks matched. The historical data and geographic corrections continue to support M1's existing approval. This report records current command failures and grants no approval.

## B. M0 foundation results

18 of 19 checks passed. The project root, 27 required directories, 20 required files, 19 local configured paths, 13 milestone entries, shared agent rules, legacy protections, absence of project junctions and in-memory source compilation all passed. The local Git repository has no commits and no remotes. The verifier exercised 23 ignore and 22 keep cases. Both status registers agree.

Python 3.13.14, 64-bit, ran in .venv with .python313 as its workspace-local base. The handoff records pip 26.1.2 alone. Current distribution metadata shows 99 packages installed inside the venv, including pip 26.3. Isolated interpreter mode also sees 99. pyvenv.cfg excludes system site packages and pyproject.toml declares zero runtime dependencies. This is genuine inventory drift. There was no observed interpreter or import failure. The evidence does not establish who installed the packages or when. Preserve the historical handoff and document the current inventory separately for reproducibility.

The failing check was “no collected data, checkpoints or model artifacts.” Its complete unexpected-file list is logs/m3_offline/collector_suite.start and five files in logs/m3_offline/dry_run_check/ — collection_manifest.json, coverage_matrix.json, discovery_tasks.json, dry_run_report.md and dry_run_summary.json. The dry-run report records zero requests and NO_NATIONWIDE_CLAIM. Allowed log suffixes are .log and .txt. The M3 path allowance remains a proposal. Both failing M0 unit tests exercise this same check. The independent M0 verification report was absent from its canonical location. The historical handoff includes the earlier review findings.

## C. M1 regression verification

The full verifier passed 11 of 12 checks. It found all 12 deliverable CSVs, validated their schemas, dataset separation and accessible manifest paths, and reproduced 11,765 checksum checks with zero mismatches. The legacy snapshot had zero additions, removals and modifications, and no missing roots. The only failing check imported the M0 unexpected-file rule. Its output prints the first five paths. M1's 29 dedicated unit tests passed.

| Evidence | Direct result |
|---|---|
| Inventory and manifests | 63 project inventory rows. Groundwater, rainfall and ET manifests contain 20, 14 and 9 rows respectively. Their coverage tables contain 2,652, 847 and 370 rows. |
| RF14 | Recounted 663 source rows, 646 district and 17 statewide. |
| GW20 | Recounted 507 source rows, 494 district and 13 statewide. |
| Granularity | Both source hashes match their manifest. Statewide rows have a blank district code and the state label “Tamil Nadu (State)”. Neither ID appears in any of the three station coverage tables. All 1,170 summary rows are excluded. |
| Collector reuse | 35 components. Three reusable as is, 21 requiring modification, six unsuitable, five unverified. All 33 recorded primary-file digests matched. C15 and C16 are pattern entries without individual primary-file digests. |

The prior M1 approval covers the corrected audit. README.md still presents M1 as pending and describes an earlier pre-sample state. Use the milestone register and the later M1 verification report for current status. Historical windows beginning in 2019 remain evidence of previous work.

## D. M2 Revision 5 defect verification

Tests used the production collection, verification, audit/export and deep-resume command handlers with a fake transport and temporary files. The independent probes used the shared fixture builder and fresh SQL mutations, without calling the implementer's regression test methods.

| Scenario | Observed result |
|---|---|
| A. Modern empty evidence | Clean verify passed. Removing the confirmation list failed verify. Downgrading only the receipt run to 0.1.0 then produced PROVENANCE_CONFLICT. Verify and audit failed, export was refused, deep resume found one broken window and demoted it to REVIEW_REQUIRED. |
| A. Compatibility and marker coverage | Group R passed all 47 cases across both defects. It exercised the historical sample, an intact modern receipt, run/parser disagreement, archive writer and format mismatch, missing or ambiguous markers, corrupt confirmation digests and repeated resume. A temporary copy of the genuine sample passed audit/export and deep resume with zero broken windows and zero new requests. |
| B. Original short re-fetch | Page zero advertised two pages and 20 records. After invalidation and requeue, 10 + 1 without totals produced REVIEW_REQUIRED with PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED. Verify accepted the honest review state. Audit consumed zero records. Group R also forced a false completion claim and verified rejection, refused export and resume demotion. |
| B. Successful control | Under the same original requirement, 10 + 10 produced VERIFIED_COMPLETE. Verify retained the source of the 20-record requirement, audit consumed 20 and deep resume found zero broken windows. |
| B. Other regression cases | Group R covered removed receipt metadata or row, corrupt receipt, interruption and restart during re-fetch, conflicting totals, missing and duplicate pages, repeated bodies, excess pages or records, and genuine responses without totals. |
| B. Additional corruption, **FAIL** | Repeat the short re-fetch with one extra change before resume. Set the original advertising attempt's SQLite http_status to 503. Its sidecar still says 200, both archive digests match and the body still advertises 20. The restarted collector produced VERIFIED_COMPLETE with 11. Verify returned PASS with empty constraints, issues and warnings. Audit returned PASS. Direct CSV count was 11 telemetry rows. Deep resume checked one window, found zero broken and retained completion. |

## E. Groundwater collector reliability assessment

The 428-test discovery included M3 offline tests living in the collector tree. Its verbose output records the individual tests. The following safeguard results apply to the exercised offline scenarios.

| Safeguard | Exercised behavior |
|---|---|
| HTTP, limits and redirects | Groups I, J and O cover reserve-before-transmit, recovery of interrupted reservations, one transmission under a one-request cap, and deny-by-default redirects. |
| Retry deadlines | H and K cover a 600-second Retry-After, persisted deadlines across recoverable interruptions, and renewed invocations respecting the deadline. |
| SQLite, pagination and restart | D, E, L, P and R cover transaction rollback during window splitting, receipt reuse, missing advertised pages, duplicate responses and restart. The additional ledger disagreement in §D remains a failure. |
| Empty responses and missing evidence | A, M, N, P and R cover malformed envelopes, independent confirmations, missing attempts and receipts, and damaged confirmations. |
| Execution status and CLI | G and N cover profile/path guards, failed or incomplete work, run results and exit codes. Sample verify opens the checkpoint read-only. Audit/export ran only against fixtures or sample copies. |
| Observation and geographic identity | F, O and P cover unresolved station codes, preservation of distinct station identities, exact geographic spellings and rejection of unverified alias merges. |

## F. Existing sample integrity

Independent immutable, read-only SQLite access returned integrity_check = ok and zero foreign_key_check rows. All 20 valid receipts joined to their attempts on attempt UID, window, page and both archive hashes. Their record counts sum to 13,444. All 60 archive hashes matched the ledger. There are 30 bodies and 30 sidecars, 30 of 30 requests used, five VERIFIED_COMPLETE and three VERIFIED_EMPTY windows. The original CSVs contain 13,012 telemetry, zero manual and zero unclassified rows. The saved normalisation summary records 432 exact duplicates dropped. Current sample verification classified all 30 attempts as LEGACY and returned zero issues, warnings, unreferenced files and acknowledged losses.

The checkpoint SHA-256 before and after was `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7`. The checkpoint, archive and existing exports also matched their individual pre-run hashes and modification times.

## G. Test execution

Commands ran sequentially from the project root on 2026-12-03. All times below are IST (+05:30). Each suffix follows the exact prefix `.\.venv\Scripts\python.exe -B`. The five numbered logs capture both output streams. PowerShell wraps native stderr from verbose unittest as NativeCommandError in the transcript. Exit codes are the native process codes. Child Python processes inherited PYTHONDONTWRITEBYTECODE=1.

| Log | Command suffix | Start–end | Exit | Executed / passed / failed / skipped |
|---|---|---|---:|---|
| run1.log | `-m unittest discover -s level1_groundwater/tests -t . -v` | 10:09:01.285–10:10:36.042 | 0 | 428 / 428 / 0 / 0 |
| run2.log | `-m unittest discover -s tools/tests -t . -v` | 10:10:36.042–10:10:44.527 | 1 | 63 / 61 / 2 / 0. M0 32/34, M1 29/29. |
| run3.log | `tools/verify_m0.py` | 10:10:44.527–10:10:49.485 | 1 | 19 checks / 18 / 1 / 0 |
| run4.log | `tools/verify_m1.py --full` | 10:10:49.485–10:11:59.493 | 1 | 12 checks / 11 / 1 / 0 |
| run5.log | `level1_groundwater/collect_groundwater.py verify --profile sample` | 10:11:59.493–10:12:00.727 | 0 | 1 profile / 1 / 0 / 0 |

The failed tools tests were test_no_collected_data_in_project and test_verify_m0_reports_pass. Both suites had zero errors. The collector suite includes deliberate refusal and fault output. Sample verify reported no warnings. The 428-test result supersedes 353 as the observation for this tree.

Independent scenario drivers ran at 10:12:09.943–10:12:12.102 and 10:12:32.874–10:12:33.542. Each used `Get-Content -Raw <input log> | .\.venv\Scripts\python.exe -B -`, first with probe-input.log, then repeat-input.log. Both drivers exited 0, indicating successful measurement. Their printed outcomes establish the product failure. [Execution logs, scenario inputs, timestamps and hash manifests](../../logs/combined_20261203043859/)

## H. Concurrent development and source stability

The pre-test Git inspection found an unborn main branch and an untracked project tree. Git could not identify an editor or provide a committed baseline. Recent M3 work was visible in the planning modules, tests, ADR-0009 and dry-run evidence. The before/after manifests covered 285 project files, including all 64 Python source/test files in scope, config, shared rules and milestone files, existing documentation, data/audit, sample archives, checkpoint and exports. All 285 paths, hashes and modification times matched. No affected source was observed changing. These are endpoint observations, not continuous editor monitoring.

Only this uniquely named report and isolated .log files were retained by the audit. No existing reports, statuses, implementations, datasets or checkpoints were edited. Temporary tests used project-local fixtures. No live collection, install, training or restoration was performed.

## I. Remaining technical defects

1. **High — incomplete data can receive a verified export.** In level1_groundwater/src/evidence.py at line 302, advertised_constraints classifies an archived body using the mutable attempts.http_status and skips it when the classification changes. In src/audit.py around line 87 the general sidecar check compares UID and body digest but does not reconcile the HTTP status. The failure needs no archive rewrite, checksum replacement or forged completion status. The M2 owner should derive historical constraints from the checksum-verified sidecar and body, reconcile the ledger fields used to select and interpret that evidence, and reject inconsistent evidence during re-fetch, verify, audit/export and deep resume. Retain the 11-row negative and 20-row positive cases as regression controls.
2. **Foundation workspace check fails.** The M3 dry-run artifacts and existing log allowance conflict. The owning agents need to reconcile the output location or a narrowly approved allowance, including the .start marker, then rerun both verifiers and tools tests with the evidence present. Broadly allowing JSON logs would weaken data protections.
3. **Documentation drift.** Record the actual venv inventory and refresh the README milestone summary through the project owner. The failed M0 check is independent of the installed-package count.

## J. Remaining operational prerequisites

Nationwide groundwater, rainfall and ET collection remain NOT STARTED. The environmental scope starts **2020-01-01** and extends to the latest available observation per source. M3 is offline preparation only. Opening live collection requires an approved M2, reviewed integration and path guards, an explicit scope, checkpoint and request budget. The Phase A proposal is a draft for 33 planned requests plus four retries. The sample budget is exhausted. District lists cover two of 32 listed states and agency lists three of 106 IDs. Historical 2020 coverage and manual availability remain unknown. Geographic correspondence and revisit handling still need operational validation. The legacy preservation decision belongs to the user. M4 and M5 require their own source and scope verification, including the ET definition and units.

## K. Milestone-by-milestone assessment

| Milestone | Preliminary technical assessment | Recorded status |
|---|---|---|
| M0 | **FAIL — CORRECTIONS REQUIRED**. One acceptance check and two related unit tests fail in the actual workspace. | REVIEW PENDING |
| M1 | **FAIL — CORRECTIONS REQUIRED** for the combined regression gate. All M1-specific data, checksums, legacy protection and correction tests passed. The failure is the inherited workspace check. The historical completed data audit remains supported. | COMPLETED |
| M2 | **FAIL — CORRECTIONS REQUIRED**. The additional HTTP-status corruption permits a false verified export. The historical sample passes. | REVIEW PENDING |

## L. Formal approval requirements

M0 and M2 still require designated independent Codex sign-off after corrections and re-verification. The M1 verification report already documents approval of the corrected audit. M3 offline planning and its future live authorization are separate decisions. This combined preliminary audit does not change any milestone status.
