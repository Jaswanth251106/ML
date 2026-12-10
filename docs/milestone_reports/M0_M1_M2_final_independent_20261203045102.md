# AquaViz M0–M2 independent re-verification

OpenAI Codex · 3 December 2026 · Independent verification only · E:\classification

## A. Executive summary

**CORRECTIONS REQUIRED.** All five requested commands passed. Direct observation of the CSV written by the collector nevertheless confirmed the original high-severity M2 regression. A one-field ledger change caused an intact 20-record source requirement to disappear. Recovery certified 11 records, audit exported 11 telemetry rows, and deep resume found zero broken windows. A further set of probes found that a lost or corrupted historical advertising body can lead to the same false completion and an audit that processes the 11 incomplete records.

M1's approved source audit remains valid. The earlier six-file M0 failure was corrected by relocating the files with their contents intact. The M0 verifier itself is unchanged. A separate negative fixture exposed a gap in the requested restriction on arbitrary files in the new planning-output directory.

## B. M0 workspace verification

All 19 foundation checks and all 34 foundation unit tests passed on the real workspace. The checks cover 27 directories, 20 required files, 19 workspace-local configuration paths, 13 milestone records, identical shared rules, required legacy protections, compilation, venv operation, and a local Git repository with zero remotes. Git ignore checks covered 23 protected paths and 22 paths that should remain trackable. Config mutation tests cover credential-bearing keys, external paths and removed legacy protections.

| Previously rejected location | Actual location now | Direct evidence |
|---|---|---|
| logs/m3_offline/collector_suite.start | logs/m3_offline/collector_suite.start.log | Old path absent. SHA-256 matches prior capture. |
| logs/m3_offline/dry_run_check/ | docs/architecture/m3_planning/dry_run_rev2/ | collection_manifest.json, coverage_matrix.json, discovery_tasks.json, dry_run_report.md and dry_run_summary.json each match the prior SHA-256. All five old file paths are absent. |

The workspace validator rejected an unexpected executable and nested JSON under logs/m3_offline, a SQLite file under the planning documentation, an unauthorized raw collection body, a nationwide checkpoint, and a premature M3 audit file. It accepted the intended start log and planning manifest. **It also accepted harmless fixtures named extra.exe and nested/unlisted.json under dry_run_rev2.** That directory is under docs/, outside the protected data/models/logs areas. The general project scan checks selected dataset extensions. There is no exact output-set check there. This is an observed validation gap under the user's arbitrary-path criterion. The fixture contained inert text and occupied only a temporary project. No unexpected executable was identified in the actual five-file output. See finding H3.

The interpreter is 64-bit Python 3.13.14, with .venv based on the local .python313 runtime. All 99 visible distributions are inside the project venv, including pip 26.3. The M0 handoff records pip 26.1.2 alone. This drift is documented in the preliminary audit and remains unreconciled with the historical inventory. No runtime failure or package change occurred in this review. The canonical M0 verification report was absent at intake. Its implementation handoff and previous combined verification were available.

## C. M1 source-integrity regression

The full verifier passed all 12 checks. All manifest source paths were accessible. It performed 11,765 checksum comparisons with zero mismatches. The legacy snapshot had zero added, removed or modified entries and zero missing roots. All 12 deliverable CSVs passed schema and dataset-separation checks. The groundwater, rainfall and evapotranspiration manifests contain 20, 14 and 9 rows. All 29 M1 unit tests passed.

An independent read of the source CSVs confirmed RF14 has 646 district and 17 statewide rows (663 total), and GW20 has 494 district and 13 statewide rows (507 total). Each statewide row had the state label and an empty district code. Both files matched their manifest digests. Neither asset ID occurs in any of the three station coverage tables. **The existing M1 approval remains valid.**

## D. M2 HTTP-status fault reproduction

The M2 handoff still describes Revision 5. Current code matched the preliminary source hashes. The requested subsequent HTTP-status correction has not been implemented. These probes invoked the production collection, verify, audit/export and deep-resume handlers with fresh project-local SQLite databases, archived fixture bytes and a fake transport.

| Case | Observation | Result |
|---|---|---|
| A · 200→503, 10 + 1 | The original sidecar and ledger agreed on HTTP 200. The original page advertised 2 pages and 20 records. Both archive digests matched. After invalidating the receipt and changing only that attempt's ledger HTTP status, a fresh context requeued the window. It became VERIFIED_COMPLETE with 11 records. Verify returned PASS, no issues, no warnings and an empty constraint map. The source attempt and matching archive bytes still existed. | **FAIL** |
| B · Consistent 10 + 10 | The original UID and body digest appeared in the constraint report, with 2 pages and 20 records. The window completed with 20. Audit processed 20 and deep resume reported zero broken. | PASS |
| C · Ledger change alone | On a valid five-record window, changing only attempts.http_status from 200 to 503 produced no conflict. Verify and audit passed. Two deep resumes left the window complete. | **FAIL** |
| D · Missing or damaged evidence | Missing and corrupted **current** bodies failed verify and audit. Deep resume demoted the affected window to REVIEW_REQUIRED. In two fresh fixtures the **historical advertising body** was instead removed or corrupted before requeue. In each, recovery certified 11 of 20, verify passed with an acknowledged-loss warning, audit passed with 11 input records, and deep resume found zero broken. | **FAIL for historical loss** |
| E · Receipt deletion and restart | With intact history, deleting the receipt, reopening the context and re-fetching 11 retained the 20-record constraint, UID and SHA-256. Two deep resumes left REVIEW_REQUIRED. With HTTP-status manipulation, restarting lost the constraint and deep resume retained false completion. | PASS with consistent history; **FAIL under manipulation** |
| F · Verified export and coverage | In the clean 11-record shortfall, verify reported REVIEW_REQUIRED, audit processed zero rows, and the recorded reason identified the advertised-record shortfall. Under the original fault, audit returned PASS and the written CSV contained **11 telemetric, zero manual and zero unclassified rows**. No unresolved coverage warning appeared. | **FAIL** |

The original fault was replayed twice in this review. The before/after probe confirmed both the body and sidecar were byte-identical across the ledger mutation and counted the actual CSV rows. The second series tested the clean shortfall and 20-record control beside the failing case. No real sample receipt was invalidated.

## E. Other Revision 5 regression results

An independently generated modern empty receipt passed before modification. Removing its confirmation list failed verify. Downgrading the receipt's run to 0.1.0 still failed with PROVENANCE_CONFLICT. Audit refused export and deep resume found one broken window and moved it to REVIEW_REQUIRED. Group R exercised all four markers (run version, parser version, sidecar writer and archive format), missing markers, tampered confirmation hashes, duplicate or missing pages and restart during re-fetch. A copy of the genuine historical sample passed verify, audit and deep resume. The original sample passed read-only verification.

An independent transport callback opened a separate read-only SQLite connection at transmission time and observed RESERVED for every send. A one-request budget produced one send across collection and resume. With a simulated 429 and Retry-After of 600, an immediate fresh-context resume deferred and the next transmission occurred exactly 600 simulated seconds later. The full suite also exercised interruption recovery, split transaction rollback, page order and completeness, attempt/receipt relationships, strict malformed-envelope handling, terminal CLI exit codes, unresolved station IDs, unverified geographic aliases and denied redirects. These results cover those exercised cases, with the exceptions in §D.

## F. Full offline execution

Both runs used the exact prefix `.\.venv\Scripts\python.exe -B`, the project root and inherited bytecode suppression for subprocesses. Suite and command execution was serial. The collector uses mocked transports and temporary checkpoints in the tests. Sample verify opens the existing checkpoint read-only and bypasses write logging. M1 full verification reads and hashes legacy sources in place. The two unit suites reported zero errors and skips. No Python warnings were observed in the suite summaries. Intentional refusal output is present in collector tests.

All times are IST on 2026-12-03. Counts are executed / passed / failed / skipped for each pass. Each command exited 0 in both passes.

| Command suffix | First start–end | Stable repeat start–end | Counts |
|---|---|---|---|
| `-m unittest discover -s level1_groundwater/tests -t . -v` | 10:21:06–10:22:45 | 10:24:32–10:26:02 | 428 / 428 / 0 / 0 |
| `-m unittest discover -s tools/tests -t . -v` | 10:22:45–10:22:53 | 10:26:02–10:26:10 | 63 / 63 / 0 / 0 |
| `tools/verify_m0.py` | 10:22:53–10:22:57 | 10:26:10–10:26:14 | 19 / 19 / 0 / 0 checks |
| `tools/verify_m1.py --full` | 10:22:57–10:24:02 | 10:26:14–10:27:14 | 12 / 12 / 0 / 0 checks |
| `level1_groundwater/collect_groundwater.py verify --profile sample` | 10:24:02–10:24:03 | 10:27:14–10:27:15 | 1 / 1 / 0 / 0 profiles |

Concurrent edits changed MILESTONES.md, the M3 handoff, ADR-0009 and level1_groundwater/README.md during the first pass. No implementation or test file changed in that pass. The second execution repeated all five commands with new hash manifests. All 291 monitored file paths, SHA-256 hashes and modification times matched across the repeat. The comparison covered implementation, tests, config, shared rules, milestone documents and sample evidence. Git has no commit baseline. The repeat establishes endpoint stability.

Verbose stdout/stderr, full timestamps, exit codes, per-file manifests, independent fault outputs, fixture input and direct sample recount are retained in the [unique verification log directory](../../logs/independent_20261203045102/). The two first probes used the previously archived [independent probe inputs](../../logs/combined_20261203043859/). Supplemental probes used extra-input.log via `Get-Content -Raw <input> | .\.venv\Scripts\python.exe -B -`. Their zero process exits indicate the measurements completed. Product failures appear in the measured outcomes.

## G. Original sample integrity

Read-only immutable SQLite inspection returned integrity_check = ok and zero foreign-key violations. All 60 per-attempt file digests matched. The 30 attempts link to 30 bodies and 30 metadata sidecars. All 20 valid receipts joined to the correct attempt by UID, page, window and both checksums. Receipt counts total 13,444 observations. The original export contains 13,012 telemetry rows, zero manual and zero unclassified. There are five VERIFIED_COMPLETE and three VERIFIED_EMPTY windows. Sample verify reported 30 LEGACY attempts, zero issues, zero warnings and 30 of 30 requests used. The checkpoint and individual sample evidence files matched the pre-test hashes. Checkpoint SHA-256 was `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7`.

## H. Remaining defects and corrections for Claude Code

1. **HIGH · Ledger/archive disagreement erases intact evidence.** At `level1_groundwater/src/evidence.py:302`, a mutable ledger status determines whether an intact body contributes any constraint. At `level1_groundwater/src/audit.py:87`, the sidecar reconciliation omits HTTP status. Use the checksum-verified sidecar and body as the source of the advertisement, retain the source UID and body digest, and separately report the ledger disagreement. Fail closed for the affected window in execution, requeue, deep resume, verify and export. Reconcile the identity fields used to associate an archived response with its window and page. Add the direct status-only conflict, 20→11 failure and 20→20 control to the regression suite, including actual CSV inspection.
2. **HIGH · Acknowledged loss drops a historical requirement.** At `level1_groundwater/src/evidence.py:300`, an unreadable or hash-mismatched advertising body is skipped. At `level1_groundwater/src/pagination.py:147`, receipt invalidation records archive damage, and `level1_groundwater/src/audit.py:54` permits an acknowledged loss to become a warning after receipt replacement. Preserve the original advertisement with its source identity when ingested. Where the claim can no longer be verified or reconstructed, persist an unresolved state across replacement and restart. Refuse verified completion and verified exports until an evidence-backed resolution. Add missing-body and corrupt-body re-fetch tests that assert the window status, audit result, and absence of verified rows. ADR-0008 acknowledges that historical totals may become unknown after damage. The stronger acceptance requirement in this review forbids certifying the resulting shortfall.
3. **MEDIUM · New dry-run evidence location lacks output-set validation.** `tools/verify_m0.py:378` applies protected-area rules to data, models and logs. The project-wide check at `tools/verify_m0.py:420` catches selected dataset extensions elsewhere, allowing arbitrary executable and nested JSON fixtures in the relocated dry-run bundle. For the generated dry-run evidence directories, check the exact documented relative filenames and reject unexpected nested paths and file types. Preserve the existing documentation, legacy, secret, log and live-data protections. Include positive cases for the five deliverables and negative cases from extra.log. This finding concerns the workspace validation requested here, and does not imply the planner generated an executable.

## I. Dependencies and authorization

M0 and M2 are recorded REVIEW PENDING, M1 COMPLETED, and M3 through M5 NOT STARTED. The updated M3 handoff covers offline planning only. The dry-run report records zero network requests and NO_NATIONWIDE_CLAIM. The nationwide environmental start remains **2020-01-01**. No new live budget or collection is authorized. This audit created the named report and isolated verification logs. It did not change implementations, test assertions, milestone status, environment or source data.

## J. Final verdict

| Milestone | Independent verdict | Decision basis |
|---|---|---|
| M0 | **FAIL — CORRECTIONS REQUIRED** | All 19 original checks pass and the six-file regression is resolved. The new negative test fails the explicitly requested arbitrary-path criterion for relocated planning evidence. |
| M1 | **PASS** | All original M1 checks pass, including full hashing, snapshot integrity and geographic exclusions. Existing approval stands. |
| M2 | **FAIL — CORRECTIONS REQUIRED** | Reproduced a false verified completion and verified export from intact evidence. Historical archive loss also permits false completion. |

**Overall decision: CORRECTIONS REQUIRED.** M0 and M2 sign-off must wait for the identified corrections and independent re-verification.
