# M2 Revision 6 independent verification

OpenAI Codex · 3 December 2026 · AquaViz Model 3 · E:\classification

## A. Executive summary

**Decision: reject Revision 6.** The two previously reported failures are corrected for their original fixtures. Both fresh reproductions of the HTTP 200→503 ledger change preserved the 20-record requirement and refused export. Missing and corrupt historical advertising bodies now keep the window under review.

Three additional fixtures each produced an actual **11-row verified telemetry CSV** from a 20-record case. Two archived HTTP 200 envelopes explicitly advertised 20 records but were initially rejected by the parser. Requeue silently discarded their advertisements. In the third, changing one stored window page size made a previously full page look short, ending collection without a second request. Verify and deep resume accepted all three. These are independent acceptance failures even though every standard test passed.

## B. Source revision, stability and evidence

The code identifies itself as 0.2.3, parser gw-parser-2, schema 1. Compared with the previous independent hash manifest, the changed Python files were exactly src/__init__.py, audit.py, evidence.py, pagination.py, tests D, I and N, and the new test_u_ledger_archive_reconciliation.py, all under level1_groundwater/. ADR-0010 and handoff R6.I were present. ADR-0008, the previous two independent reports, original probe inputs, the R6 implementation logs, M3 handoff, milestone register and config were inspected. The repository has no commit baseline. Two successive preflight snapshots agreed. All **294 monitored paths** including 65 Python files and all 156 files under data/ matched by SHA-256 and modification time across the standard commands and again after the independent probes.

The report and audit logs are new. All mutations were confined to disposable fake-transport fixtures. No live request, checkpoint reset, implementation edit, status update or M3 activation occurred. M1 verification read legacy sources in place. All reported CSV counts come from files or from a separately identified audit summary.

[Execution logs, hash manifests, probe inputs and retained fixtures](../../logs/r6_codex_20261203053709/)

## C. H1 original HTTP-status fault

Executed the previous independent repeat-input.log and probe-input.log **unchanged**, in separate interpreter invocations and fresh SQLite fixtures. In both, after invalidating page zero, changing only the historic attempt from 200 to 503 and requeuing a 10 + 1 re-fetch, the collector blocked before fetching, reported LEDGER_ARCHIVE_CONFLICT and held REVIEW_REQUIRED. Verification retained two required pages, 20 required records, the source attempt UID and its body SHA-256. Verify and audit failed, and deep resume left the window under review. No CSV was produced. The first run confirmed byte-identical archived body and sidecar before and after. The fixture's zero additional transmissions are also asserted on the real handler path in group U.

[Exact replay output](../../logs/r6_codex_20261203053709/repeat.log) · [Separate fresh reproduction and controls](../../logs/r6_codex_20261203053709/probe.log)

## D. H2 historical-evidence cases

The prior extra-input.log was also executed unchanged. Missing or corrupt historical HTTP 200 bodies produced REVIEW_REQUIRED, zero normalized rows and no verified export from the window. Verify can pass on an honestly held review window with an acknowledged-loss warning. Direct checks confirmed that an actively relied-upon missing/corrupt body failed verify and audit, then deep resume demoted the window.

| Independent injection into a disposable fixture | Observed result after restart/requeue |
|---|---|
| Missing body, corrupted body, or historical archive folder moved | Completion blocked. Missing/damaged historical bodies yielded zero exported rows. Moved folder yielded verify/audit FAIL. |
| Sidecar missing or corrupt, advertising body intact | Re-fetch was allowed. The intact body still imposed 20 records. 11 stayed under review and audit exported zero. |
| Body digest wrong in ledger, or body reference pointed at the sidecar | Reconciliation failed, zero transmissions, verify/audit FAIL. |
| Wrong sidecar digest or meta_rel redirected to a missing path | Historical totals still prevented completion. Two mock fetches were attempted. Verify and audit failed. |
| Advertising body moved under another filename | Unknown historical requirement blocked collection. Zero transmissions and audit FAIL. |
| Deleted attempt with genuine sidecar | Recovery reconstructed the ledger entry. The short re-fetch remained under review and exported zero. |
| Deleted page receipt, history intact | The 20-record constraint survived. Two re-fetched pages containing 11 records yielded zero verified rows. |
| Wrong kind, or ledger HTTP 418 against archived 200 | Conflict blocked the window before transmission. Verify/audit FAIL. |
| Changed request query with intact sidecar | **Failure.** Changing the ledger query to page 99 and a different district remained undetected. See §M, finding 2. |
| Contradictory advertisements of 20 and 30 | The window remained under review. Audit accepted the review state and exported zero. |

Body corruption exercised an archive checksum mismatch. The independent checksum-field mutations tested disagreement in the other direction. Historical compatibility was tested separately against the intact original sample. [Historical fault replay](../../logs/r6_codex_20261203053709/extra.log) · [Detailed case results](../../logs/r6_codex_20261203053709/cases.log)

## E. Additional adversarial results

| Case | Observable behavior |
|---|---|
| New envelope field with otherwise valid success data and totals | First collection correctly held the window for review. A requeue supplied 10 + 1 without totals. No ledger or archive bytes were edited. Verify and audit passed with no warnings, the CSV had 11 rows, and deep resume kept VERIFIED_COMPLETE. |
| HTTP 200 success with an empty data list, two pages and 20 records | Initially REVIEW_REQUIRED. Requeue produced the same false completion, warning-free verify/audit and 11 CSV rows. |
| Resume after page size changed | Interrupted by a one-request invocation cap after 11 of 20 source rows. Changed windows.page_size from 11 to 12. A reopened context reused the full 11-row receipt as a short terminal page. **Zero additional requests**, verify/audit PASS, 11-row CSV, deep resume zero broken. The source supplied no totals in this distinct case. |
| New sidecar reuses another attempt's response | Verify failed initially. Ordinary resume adopted the sidecar, after which verify/audit passed without warnings. With a fresh canonical-format UID the ledger grew from 3 to 4 with zero new transmissions. See §M, finding 3. |
| Two sidecars claim the same UID | Duplicate copy and conflicting second copy both failed global verify and audit. In the conflicting case the second body advertised 20 against an existing 11-row completion. Deep resume reported one checked, zero broken and left VERIFIED_COMPLETE. Global refusal prevented a fresh export. |
| Sidecar referring to the wrong body, raw body with no attempt, duplicate page receipt | Wrong sidecar refused export and deep resume demoted. An extra orphan body refused export but left the window complete. A page-1 receipt pointing to page 0's attempt was demoted and contributed zero rows. |
| Integrity after restart | Every custom case reopened the context and SQLite before resume and again before deep revalidation. Group U separately injected actual KeyboardInterrupt and SQLite rollback failures. |

Cases are independently executable using the project venv from the root. Pipe the named input log unmodified to `.\.venv\Scripts\python.exe -B -`. For a repeat in a new output directory, copy the input and change only its audit output directory, including any path used to load helpers. The first failure fixtures retain the pre-resume SQL dump and byte-exact archived files encoded in Base64. They contain only synthetic observations. The named case in each driver specifies the mutation and command sequence. [Matrix driver](../../logs/r6_codex_20261203053709/cases-input.log) · [Duplicate-claim and restoration driver](../../logs/r6_codex_20261203053709/followup-input.log) · [Orphan reconciliation driver](../../logs/r6_codex_20261203053709/orphan-input.log)

## F. Revision 5 protections

The unchanged probe generated modern empty evidence, confirmed it passed, stripped its confirmation list, then downgraded only runs.code_version. Verify failed with PROVENANCE_CONFLICT, audit refused export, and deep resume demoted one window. Group R covers the run and parser versions, archived writer and archive format, missing markers and confirmation corruption. The genuine historical sample remains compatible.

With a recognized, intact advertisement and consistent ledger, 10 + 1 yielded REVIEW_REQUIRED and zero exported inputs. The 10 + 10 control completed, exported 20 and deep resume reported zero broken. Budget probes observed a committed RESERVED row before each transmission, one transmission under a one-request budget across restart, and a full 600 simulated seconds between sends after Retry-After. The full suite exercised splitting, parsing, pagination, missing receipts, aliases, identity, redirects and CLI exit statuses.

## G. Five modified existing test cases

Compared current source and compiled assertions with the cached pre-R6 Python bytecode, **without executing the old bytecode**. For all three modules the bytecode header's source timestamp matched the corresponding pre-R6 manifest to the second. This supports a behavioral comparison; there is no historical Git commit for a textual diff. [Old and new assertion disassemblies](../../logs/r6_codex_20261203053709/assertion-comparison.log)

| Case | Old expectation | Revision 6 expectation |
|---|---|---|
| D, missing archive page (test_d_checkpoint.py:142) | Fetch page 1 again and complete with 25 | Zero fetches, invalid receipt retained, review recorded, no subsequent verified state; refused audit with stray archived file. |
| D, changed digest (test_d_checkpoint.py:173) | Fetch the affected page and complete | No fetch, checksum error retained and unverifiable evidence held. |
| I, truncated body (test_i_failures.py:337) | Fetch page 2 again, complete with 25 | No fetch, damaged bytes retained, review required. |
| N, missing body and N, changed checksum (test_n_evidence_status.py:104) | Repair and complete for these two subcases | Zero new requests, review state, one acknowledged loss and zero normalized rows. Other repairable cases retain repair assertions. |

These changes strengthen correctness for unprovable historical requirements. They deliberately remove automatic re-fetch recovery for a readable-source window whose original HTTP 200 bytes are lost. This sacrifices availability and should be explicitly accepted by the project owner. No evidence of a weakened integrity assertion was found in those five cases. The general resume paths and repairable cases still have coverage. The handoff and ADR document this change; some test names and the helper docstring still describe re-fetch. The recorded M2 acceptance criteria require tested corrupt-archive/resume behavior and a bounded smoke test. They do not require certifying a permanently damaged window. The blockers below are independent of this recovery tradeoff.

## H. Damaged-window recovery

A separate fixture restored the **exact original bytes**, verified the original SHA-256, then delivered 20 consistent records on requeue. Verify/audit passed and the CSV contained 20. This experiment demonstrates recoverability with known-good bytes. Production handling must preserve damaged evidence and record the restoration. With no verifiable copy there is currently no supported operator resolution; ordinary requeue remains blocked.

| Option | Integrity and auditability | Budget, crash recovery and duplicates | Historical compatibility and nationwide use |
|---|---|---|---|
| A. Durable operator decision | Record immutable references to old attempts, hashes, scope, authority and reason. Allow a decision to quarantine or supersede a window. An unsupported override to “verified” risks false completeness. | Commit decisions atomically with idempotent IDs. Retain old observations and charges. A decision alone spends no requests. | Works for old checkpoints via a linked decision store. Suitable for rare exceptions with review. |
| B. New collection identity | Preserve the old archive and unresolved status. Link a separately verified collection to the same logical geography, dates, mode and source. Its result describes a later observation of the source. | Give the new run its own bounded authorization and reservations. Resume it independently. Enforce non-overlapping active jobs and one selected verified generation per logical window in exports. | Handles old checkpoints without inventing lost requirements. Most practical recovery when no authentic backup exists. |
| C. Authenticated requirements at ingest | Bind known totals, explicit absence of totals, request identity, response/sidecar digests and parser version to a separately protected append-only record. A second mutable SQLite copy provides no independent authentication. | Coordinate durable writes, validate on restart and leave partially recorded evidence unresolved. Reference original attempt IDs and count each transmission once. | Preventive for future attempts. It cannot retroactively authenticate lost history. Requires format/version handling and tested recovery. |

**Recommendation:** retain the fail-closed policy now. For nationwide operations, combine A with B: record why the prior generation is unresolved and authorize a separately identified recollection when needed. Preserve the old charge and make the generation selected by export explicit. Add C prospectively for resilience. Permanent review for genuinely lost history is an acceptable documented limitation if accepted by the owner; a recovery workflow is an operational enhancement. Certifying a known shortfall is an M2 defect.

## I. Mixed-window audit and export

Exercised the actual audit and read the CSVs from a four-window fixture. January was verified; February contained 11 of 20; March had contradictory totals; April had damaged evidence. Exactly **five telemetry rows**, all carrying January's window ID, were written. The summary identified the three excluded IDs with PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED, PAGINATION_ADVERTISED_CONFLICT and ADVERTISED_EVIDENCE_UNVERIFIABLE. The suite also checked the coverage CSV's incomplete indication.

Adding a ledger/sidecar conflict to January caused whole-profile refusal, consistent with the verify-first contract at collector.py:577. This conservative policy is safe and documented. A per-window partial export is not needed for M2 acceptance. Refusal leaves the previous successful CSV on disk; the caller must use the audit result and avoid treating a prior export as newly certified. The new false-positive paths in §E do return successful fresh exports.

## J. Original sample integrity

The checkpoint was opened with SQLite mode=ro and immutable=1. Integrity check returned ok; foreign-key checks returned no rows. All 30 attempt bodies and 30 sidecars matched their ledger digests. All 20 valid receipts joined to their attempts on UID, window, page and digests, with 13,444 source records. The five complete and three empty windows produced 13,012 existing telemetry CSV rows, zero manual and zero unclassified. The CLI reported 30 legacy attempts, zero issues and warnings, and 30 of 30 requests used. The sample checkpoint SHA-256 before and after was `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7`. All monitored sample files retained their hashes and modification times. [Independent recount](../../logs/r6_codex_20261203053709/sample-count.log)

## K. Full offline test results

Executed each command separately and sequentially from the workspace root with prefix `.\.venv\Scripts\python.exe -B`. Inspected the fixture transports, temp paths, verify entry points and previous probe inputs before execution. Children inherited bytecode suppression. Times below are IST on 3 December 2026. Logs capture stdout/stderr and native exit codes.

| Suffix | Start–end | Exit | Executed / passed / failed / skipped |
|---|---|---:|---|
| -m unittest level1_groundwater.tests.test_u_ledger_archive_reconciliation -v | 11:07:17–11:07:38 | 0 | 25 / 25 / 0 / 0 |
| -m unittest discover -s level1_groundwater/tests -t . -v | 11:07:38–11:09:17 | 0 | 453 / 453 / 0 / 0, including the same group U |
| -m unittest discover -s tools/tests -t . -v | 11:09:17–11:09:25 | 0 | 63 / 63 / 0 / 0 |
| tools/verify_m0.py | 11:09:25–11:09:30 | 0 | 19 / 19 / 0 / 0 checks |
| tools/verify_m1.py --full | 11:09:30–11:11:39 | 0 | 12 / 12 / 0 / 0 checks. 11,765 checksums, zero mismatches; zero added, removed or modified legacy files. |
| level1_groundwater/collect_groundwater.py verify --profile sample | 11:11:39–11:11:40 | 0 | 1 / 1 / 0 / 0 profiles |

No test errors or Python warning diagnostics were observed in these captured runs. Intentional fault messages in the probes include acknowledged evidence loss; those controlled warnings are distinct from the clean original sample. The unchanged probe executions ran 11:07:12–11:07:17 and exited 0. The additional 22-case matrix and mixed audit ran 11:11:56–11:12:05 and exited 0. Probe process exits mean the measurements completed. The observed product verdicts and CSVs determine acceptance.

## L. M0 H3 remains open separately

The unchanged extra-input fixture reproduced H3. The verifier accepted inert extra.exe and nested/unlisted.json under the stand-in docs/architecture/m3_planning/dry_run_rev2/ directory. It rejected extra.sqlite there, disallowed nested raw JSON and executable files under logs/, and rejected unauthorized collection paths. The project-wide scan at tools/verify_m0.py:420 checks selected data extensions outside the protected data, models and logs areas. It does not check the exact generated bundle. **Medium, M0 correction:** validate the five documented dry-run deliverables and reject unexpected names, types and nested paths in this generated directory. This is independent of the M2 verdict. No unsafe file was placed in the real documentation tree.

## M. Remaining M2 defects and correction instructions

1. **High, blocks approval — archived integer totals disappear after a parser rejection.** At api_contract.py:168 and :181 the current page is correctly held as unknown. At evidence.py:397–408 the historical constraint builder returns NONE for every classification other than OK/EMPTY. **Reproduction:** use cases-input.log cases new-envelope and empty-envelope. Start with archived HTTP 200, totalPages=2 and totalRecords=20; add sourceRevision=1 to a valid five-record success envelope, or use an empty success list. Requeue and return 10 + 1 without totals. **Expected:** retain the requirement and its provenance, or persist an unresolved contradiction and exclude the window. **Actual:** fresh 11-row CSV, empty constraints, PASS with zero warnings. **Correction:** separate extraction of well-formed pagination assertions from acceptance of observations. Where a source change makes interpretation unsafe, persist the unresolved evidence across requeue, verify, deep resume and export. Test both envelopes without changing any SQLite or archive fields. [Five-record fixture](../../logs/r6_codex_20261203053709/new-envelope-fixture.log) · [Empty-envelope fixture](../../logs/r6_codex_20261203053709/empty-envelope-fixture.log)
2. **High, blocks approval — completion uses mutable window geometry and request identity is incompletely reconciled.** pagination.py:328 and evidence.py:707 evaluate a short page relative to the current SQLite window. Reconciliation at evidence.py:414 and audit.py:87 checks selected receipt/attempt fields but does not bind the archived request query to the planned window. **Reproduction:** in window-size, request size 11 from 20 rows, stop after one request, set only windows.page_size to 12, reopen and resume. **Expected:** detect the mismatch with the archived size and canonical window ID, block classification and export. **Actual:** zero new requests, 11-row export and zero broken on deep resume. Separately, request-query changes only the ledger query's district/page; verify still passes. **Correction:** recompute the canonical window ID using request_planner.py:45, reconcile archived method, source and normalized request parameters against the ledger and intended window/page, and require evidence of termination at the size actually requested. Apply the same checks before receipt reuse and in verify/export, with historical compatibility fixtures. [Page-size fixture](../../logs/r6_codex_20261203053709/window-size-fixture.log) · [Request mismatch fixture](../../logs/r6_codex_20261203053709/request-query-fixture.log)
3. **High integrity finding, blocks approval — an unrelated sidecar can become a charged, accepted ledger attempt.** recovery.py:116 reconstructs missing rows from unreferenced sidecars without enforcing a unique canonical body path for that attempt. **Reproduction:** orphan-input.log copies a real sidecar, gives it a fresh valid-format UID and HTTP 503, and leaves its body reference pointing at the real 200 attempt. **Expected:** quarantine the contradiction, maintain an explicit conservative budget reservation if necessary and prevent certification of ambiguous evidence. **Actual:** initial verify failed; ordinary resume turned it into PASS with no warnings, 3→4 ledger charges, zero transmissions. The 20 rows in this fixture were genuine. The defect concerns provenance and request accounting. **Correction:** validate UID, directory, kind, window, page, request identity and distinct owned body path before promoting orphan metadata. Keep genuinely recoverable pre-correction attempts supported. Never count an ambiguous orphan as a confirmed transmission. [Exact input fixture](../../logs/r6_codex_20261203053709/orphan-valid-id-fixture.log)
4. **Medium, blocks consistent per-window validation — duplicate claims can survive deep resume.** Evidence.py:370 collects one path per UID in a dictionary; reconciliation of a known UID follows its ledger path. **Reproduction:** followup-input.log adds an alternative archive path with the same UID, a distinct body and an explicit 20-record claim after an 11-row completion. **Expected:** report both paths and hold the affected window unresolved. **Actual:** verify and audit refuse globally as unreferenced files, but constraints are empty and deep resume reports zero broken and retains VERIFIED_COMPLETE. An orphan body showed the same global-versus-window distinction. **Correction:** inventory every relevant path for each UID, reject conflicting claims and associate unresolved files with their window where possible. Use that same evidence in resume and audit. Do not silently adopt the unverified second claim. [Conflicting-claims fixture](../../logs/r6_codex_20261203053709/two-claims-fixture.log)

## N. Formal M2 verdict

**M2 REJECTED — CORRECTIONS REQUIRED**

Claude Code should resolve the four findings in §M and rerun the retained probes before submitting another handoff. M2 remains REVIEW PENDING. M3 live collection remains NOT STARTED; the draft Phase A cap of 37 gives no authorization. The nationwide collection start remains 2020-01-01. No approval status was changed.
