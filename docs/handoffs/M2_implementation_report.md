# Handoff Report — M2: Groundwater Collector Development

> Implementation handoff from Claude Code to OpenAI Codex for independent verification.
>
> **Revision 7 (first section) answers Codex's review of Revision 6**
> (`docs/milestone_reports/M2_Revision6_independent_r6_codex_20261203053709.md`, findings 1–4).
> Revision 6 follows unchanged as history: it answered Codex's final independent review
> (`docs/milestone_reports/M0_M1_M2_final_independent_20261203045102.md`, M2 FAIL, findings H1 and H2).
> Revisions 5, 4, 3 and 2 follow. Codex's findings were not edited. **No live request was made in
> Revisions 3–7.** The remaining live budget is zero.

# Revision 7 handoff — M2 Revision 7: one evidence-integrity contract (critical corrections)

## R7.A Summary
- **Roles.** Implementer: Claude Code. Reviewer: OpenAI Codex.
- **Date.** 2026-12-03, about 11:20–11:55 IST.
- **Input.** The user's "M2 Revision 7 critical corrections" brief and Codex's Revision 6 review:
  - the report is `docs/milestone_reports/M2_Revision6_independent_r6_codex_20261203053709.md`;
  - the brief names the folder "…711", but the report and folder on disk are "…709";
  - the probe scripts are in `logs/r6_codex_20261203053709/`;
  - all of these were read only. Codex's scripts were not modified.
- **All four defects (A–D) are corrected** by one shared, deterministic validator,
  `evidence.advertised_constraints`. It is used by:
  - the executor, before any request and again just before a terminal state;
  - requeue and restart;
  - recovery;
  - deep and structural resume;
  - verify;
  - audit export.
- **Codex's probes, rerun unchanged, now fail closed** in every reproduced scenario (R7.F):
  - the three 11-of-20 false verified exports now export 0 rows;
  - an ambiguous orphan is no longer charged;
  - deep resume now demotes duplicate-archive windows.
- **Tests:**
  - 31 new tests in group V;
  - no earlier assertion was changed;
  - level-1 total 484, all OK.
- **Status.** M2 stays **REVIEW PENDING**. It is not self-approved and no milestone status was changed.
  `MILESTONES.md` was not edited.
- **Design record:** `docs/decisions/ADR-0011-m2-revision7-evidence-integrity-contract.md`.
- **Concurrent session.** During this work another session was doing M3 integration work: `verify_m0.py`,
  tools tests, `m3_*` modules, `test_w_m3_integration.py`, ADR-0012 and ADR-0013 changed between
  11:42 and 11:52.
  - None of my files were touched by it.
  - None of its files were touched by me.
  - It also left two test workspaces under `logs/m2test_*`, which affect `verify_m1` (R7.G).

## R7.B Root causes
| Defect | Root cause (Revision 6 code) |
|---|---|
| **A** Archived requirements disappeared | `_add_if_advertised` read totals only when `api_contract.classify` returned OK or EMPTY. An HTTP 200 envelope with a new top-level field (UNKNOWN) or `statusCode 200, data: []` (UNKNOWN) gave `"NONE"`, the same answer as "no requirement". Requeue rebuilt an empty constraint, and an 11-record re-fetch completed. |
| **B** Mutable page size | `pagination.run` (short page = `len(records) < w.page_size`) and `_complete_issues` judged termination against the current `windows.page_size`. Nothing bound the window row or the archived request query to the planned window. `page_size` 11→12 made the reused 11-record page "short", so the window completed with 0 requests. The same gap let a changed `attempts.query_json` go unnoticed (request-query probe: verify PASS, 20 rows). |
| **C** Cross-attempt sidecar accepted | `recovery.reconcile_unrecorded_sidecars` promoted any unreferenced sidecar whose `attempt_uid` was not in the ledger. It did not check file name, canonical path, body ownership, window or request. The Codex copy (new valid ID, HTTP 503, the original attempt's body) became an UNRECORDED row: ledger 3→4 with 0 sends, then verify PASS. `recover_ledger` accepted a reserved attempt's sidecar on `attempt_uid` and body checksum alone. |
| **D** Deep resume missed a duplicate archive | `_window_attempt_evidence` kept `dict[uid] -> one path`, so a second copy of an attempt's sidecar (another kind folder, different body) vanished. Verify failed only through the global "unreferenced file" check, which `window_issues` (used by deep resume) does not run. Deep resume therefore reported broken 0 and kept the window VERIFIED_COMPLETE. |

## R7.C Files and functions changed (M2-owned only)
`level1_groundwater/src/evidence.py`:
- New `pagination_assertion`: extracts assertions independently of acceptance.
- New `window_identity_problem`, `expected_query` and `query_problem`: the planned-identity binding.
- New `_unowned_file` and `_file_uid`.
- `advertised_constraints` was rewritten as the single contract.
- `_window_attempt_evidence` now inventories every path.
- `_add_if_advertised` and `_reconcile_attempt` now compare the request and kind.
- `AdvertisedConstraints` gains `requirement_status` and a `summary` field; `integrity_problem` puts
  `WINDOW_IDENTITY_CONFLICT` first.
- `window_issues` adds:
  - a structural identity and ledger-request check;
  - every integrity problem, under its own code, for VERIFIED_COMPLETE, VERIFIED_EMPTY and SPLIT.
- `_empty_issues` takes the shared constraints.
- New constants:
  - `REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE`;
  - `NO_ADVERTISED_REQUIREMENT` and `ADVERTISED_REQUIREMENT`;
  - `WINDOW_IDENTITY_CONFLICT` and `REQUEST_IDENTITY_CONFLICT`;
  - `ARCHIVE_CLAIM_CONFLICT`;
  - `UID_RE`.

`level1_groundwater/src/pagination.py`:
- New `_final_gate`: rebuilds the contract from the archive immediately before VERIFIED_COMPLETE (in
  `_complete`, which now takes `data_pages`) and before VERIFIED_EMPTY (in `_confirm_empty`).

`level1_groundwater/src/recovery.py`:
- New `reserved_sidecar_problem`, used by `recover_ledger`. A mismatching sidecar makes the attempt
  UNCERTAIN (still charged) and records `ARCHIVE_SIDECAR_REJECTED`.
- New `orphan_sidecar_problem`, used by `reconcile_unrecorded_sidecars`. An ambiguous orphan records
  `ARCHIVE_ORPHAN_REJECTED` once and is not charged.

`level1_groundwater/src/audit.py`:
- `verify` adds a canonical-path check (`ARCHIVE_CLAIM_CONFLICT`) and a ledger-vs-archive request check
  (new `_request_diffs`).
- Integrity problems of windows that are not certified appear as warnings and in
  `pagination_constraints` (with `requirement_status`).

Other files:
- `level1_groundwater/src/__init__.py`: `CODE_VERSION` is now `level1_groundwater 0.2.4 (M2 Revision 7
  evidence-integrity contract)`. The parser (`gw-parser-2`) and schema (1) are unchanged, and no table
  changed.
- New `level1_groundwater/tests/test_v_revision7_evidence_contract.py` (group V, 31 tests).
- `level1_groundwater/README.md`: test table rows R, U and V.
- New `docs/decisions/ADR-0011-m2-revision7-evidence-integrity-contract.md`.

Not touched:
- `collector.py`, `checkpoint.py`, `api_client.py`, `api_contract.py`, `response_archive.py`,
  `request_planner.py`;
- every M3 module;
- `tools/verify_m0.py` and all tools.

New dependencies: none.

## R7.D Evidence-trust, requeue, deep-resume, accounting and archive guarantees
- **Evidence trust.**
  - Totals are read from every archived body that could be an HTTP 200 envelope, whatever its
    classification.
  - An unrecognised envelope (a new field or a mistyped pagination field) is
    `REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE`. So are undecodable bytes that name a total field, such as
    duplicated `totalRecords` keys.
  - Unknown is never treated as "no requirement". Contradictory totals are always
    `PAGINATION_ADVERTISED_CONFLICT`.
  - The strict acceptance contract (`api_contract.classify`) is unchanged.
- **Planned identity.**
  - The window row must reproduce its hashed ID, which includes `page_size`; otherwise
    `WINDOW_IDENTITY_CONFLICT`.
  - Every archived request must be the planned request for its page at the planned size, in both
    sidecar and ledger (`REQUEST_IDENTITY_CONFLICT`, or `LEDGER_ARCHIVE_CONFLICT` when ledger and
    sidecar disagree).
  - Termination is therefore always judged at the size actually requested.
- **Requeue and resume.** The executor rebuilds the contract on every execution and stops before any
  request on any integrity problem. Receipts and files are not reset. A conflict survives restart,
  requeue and resume.
- **Deep resume and structural resume.**
  - `--revalidate` reports every integrity problem of a terminal window and demotes it to
    REVIEW_REQUIRED. Nothing is deleted, and pages are not invalidated for window-level problems.
  - Plain resume runs the identity and ledger-request checks (ledger only).
  - File-system ownership problems need `--revalidate` or `verify`.
- **Accounting.**
  - Reserve-before-send is unchanged: every transmission is reserved first.
  - Recovery of a reservation uses only a sidecar that describes that exact attempt.
  - Reconciliation promotes only an unambiguous orphan.
  - Ambiguous evidence is never charged as a confirmed transmission.
  - Legitimate reserved-but-unconfirmed attempts stay charged as UNCERTAIN.
  - Group V checks the invariant that ledger data attempts equal transport calls.
- **Archive.**
  - Every file in a window's folders must be owned by exactly one attempt of that window at its
    canonical path. A second copy, re-pointed path, foreign UID or unowned body is
    `ARCHIVE_CLAIM_CONFLICT`.
  - No file is ever deleted or moved by the collector.

## R7.E New tests (group V, 31; `test_v_revision7_evidence_contract.py`)
**A. Archived requirements (8):**
- assertion extraction table: recognised, empty-data, new field, mistyped, duplicate key, live, no-data;
- unrecognised envelope plus requeue, resume and re-fetch of 11 (0 requests, no CSV);
- empty-data envelope plus 11 → blocked;
- two archived 200s, one recognised (20) and one contradictory (11) → conflict;
- two archived 200s, both stating 20, the second unrecognised → unknown;
- undecodable contradiction caught by the completion gate;
- **genuine 20-record completion completes** (verify and audit PASS, 20 CSV rows);
- an unaccepted-but-legible envelope followed by a full re-fetch completes.

**B. Planned identity (9):**
- page size 11→12 and 12→11 after an interrupted run: 0 requests, receipt preserved;
- changed page size on a completed window: verify FAIL, export refused, structural resume demotes;
- restart after interrupted pagination with no change completes;
- requeue with a changed district, end date or ledger query;
- archived request for another size;
- page-count/record-count contradictions;
- missing source totals → `NO_ADVERTISED_REQUIREMENT` and completes;
- valid final short page with consistent totals completes.

**C. Attempts and accounting (9):**
- Codex's sidecar copy under a new valid ID with HTTP 503;
- sidecar from another window;
- duplicate attempt IDs in two folders;
- body without a sidecar;
- re-pointed sidecar path;
- missing ledger attempt, rebuilt once and charged once;
- crash after transmission before receipt → RECOVERED_OK, not recharged;
- crash after transmission, then a substituted sidecar (another attempt, window, page, body or request)
  → UNCERTAIN and charged, sidecar kept, `ARCHIVE_SIDECAR_REJECTED`;
- crash before transmission completes → UNCERTAIN, still charged.

**D. Archive claims (2):**
- the duplicate claim is consistent across verify, deep resume, requeue and restart, with 0 requests
  and no deletion;
- the same code is reported by the executor, deep resume and verify.

**Combinations (3):**
- page-size change plus unrecognised envelope;
- orphan copy plus ledger 200→503 change plus 11-record re-fetch;
- Codex's three 11-of-20 false-export scenarios rebuilt on fresh fixtures: all fail closed and 0 CSV
  rows.

**R5/R6 regressions.** These run unchanged and all pass in the 484:
- groups R (47) and U (25);
- J (reserve-before-send, durable budget);
- H and K (Retry-After);
- L (atomic split);
- O (observation identity);
- M and P (verified-empty windows);
- U (HTTP 200→503, missing and corrupt bodies, reconciliation);
- R `GenuineSampleTests` (original sample compatibility, version-downgrade bypass).

**No assertion in an existing test was changed.** One Revision 6 test
(`test_c_deleted_ledger_row_is_rebuilt…`) first failed during development. A deleted ledger row's body
was reported as a separate `ARCHIVE_CLAIM_CONFLICT`, which sorted before `LEDGER_ARCHIVE_CONFLICT`. The
code was corrected instead of the test: the body of an unowned sidecar is reported with that sidecar.

## R7.F Codex probes: before and after (unchanged scripts; only the output folder differs)
Inputs and outputs:
- `logs/m2_rev7/probes_before/{cases,followup,orphan}-input.log` and `.log` (Revision 6 code);
- `logs/m2_rev7/probes_after/…` (Revision 7 code).

Each input is Codex's script with only `logs/r6_codex_20261203053709` replaced by the new folder. All
fixtures are disposable `logs/m2test_*` workspaces.

| Case | Before (R6): state after resume / verify / CSV rows / deep resume | After (R7) |
|---|---|---|
| window-size (11→12) | VERIFIED_COMPLETE, 0 sent / PASS / **11** / kept | REVIEW_REQUIRED (`WINDOW_IDENTITY_CONFLICT`), **0 sent** / 0 rows |
| new-envelope | VERIFIED_COMPLETE / PASS / **11** | REVIEW_REQUIRED (`REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE`), 0 sent / 0 rows |
| empty-envelope | VERIFIED_COMPLETE / PASS / **11** | REVIEW_REQUIRED (records 11 ≠ 20) / 0 rows |
| request-query | VERIFIED_COMPLETE / PASS / 20 | verify FAIL (`LEDGER_ARCHIVE_CONFLICT` request query), export refused, deep resume → REVIEW_REQUIRED |
| extra-side (copy as `new`, 503) | verify PASS / 20 | verify FAIL, export refused, deep resume → REVIEW_REQUIRED |
| duplicate-side | verify FAIL, deep broken 0, VERIFIED_COMPLETE | verify FAIL, deep broken 1 → REVIEW_REQUIRED |
| orphan-body | verify FAIL, deep broken 0, VERIFIED_COMPLETE | verify FAIL, deep broken 1 → REVIEW_REQUIRED |
| wrong-side | demoted | demoted (`ARCHIVE_CLAIM_CONFLICT` and unverifiable) |
| 15 other cases (delete-row … duplicate-page) | fail closed | fail closed (same outcome, more precise codes) |
| MIXED / MIXED-CONFLICT | 5 January rows / FAIL | identical |
| orphan driver (valid-ID 503 copy) | "before FAIL after **PASS** … ledger **3 4** new sends 0" | "before FAIL after FAIL … ledger **3 3** new sends 0" |
| followup damaged / restored | REVIEW_REQUIRED / VERIFIED_COMPLETE 20 rows | identical (restoring the exact bytes is legitimate) |
| followup two claims | verify FAIL, deep broken 0, VERIFIED_COMPLETE | verify FAIL (`ARCHIVE_CLAIM_CONFLICT`), deep broken 1, REVIEW_REQUIRED |

In every "After" row, the actual CSV files were read: no incomplete window has a row.

## R7.G Commands, results and exit codes (sequential; 2026-12-03 11:44–11:50 IST; logs in `logs/m2_rev7/`)
| Command | Result | Exit |
|---|---|---|
| `.\.venv\Scripts\python.exe -B -m unittest discover -s level1_groundwater/tests -t . -v` | Ran **484**, OK (baseline 453 + 31) | 0 |
| `.\.venv\Scripts\python.exe -B -m unittest discover -s tools/tests -t . -v` | Ran **72**, OK (63 in the brief; the concurrent session added tests) | 0 |
| `.\.venv\Scripts\python.exe tools\verify_m0.py` | PASS (the version modified by the concurrent session at 11:43) | 0 |
| `.\.venv\Scripts\python.exe tools\verify_m1.py --full` | **FAIL** (see note) | 1 |
| `.\.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile sample` | PASS | 0 |

The summary is in `logs/m2_rev7/final_summary.txt`.

**verify_m1 note.**
- The checksum part passes: 11,765 checked, 0 mismatches.
- The only failing check is "no downloaded data, checkpoints or model artifacts in the project". It
  lists `logs/m2test__zlaipin/…` and `logs/m2test_j2p_modt/collection/cp.sqlite`.
- Both were created at 11:47:56 and 11:48:33. That was after my test runs ended and during the
  read-only verify_m1 run. They contain `m3_authorizations.json`, so they are workspaces of the
  concurrent M3 session's tests.
- I did not delete them (single-writer rule). A rerun gave the same result
  (`final_verify_m1_full_rerun.log`).
- verify_m1 should pass once their owner removes them.

## R7.H Sample integrity and data
- **Sample checkpoint SHA-256** `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7`. It
  matched before work (`data_hashes_before.txt`) and after (`sample_checkpoint_sha_after.txt`).
- **Data files.** All 156 files under `data/` are byte-identical before and after, with the same file
  set (`data_hashes_check.txt`, 156 OK, 0 different).
- **Sample against the stricter rules.** It was checked read-only (`immutable=1`) before implementing:
  - all 8 window IDs recompute exactly;
  - all 23 archived data requests equal the planned requests;
  - `verify --profile sample` passes under Revision 7.
- No live request was made. No historical dataset, original checkpoint or Recycle Bin item was
  touched. There was no M3, M4 or M5 work. `verify_m0` was not modified by this revision.

## R7.I Reproduction commands (from `E:\classification`)
```
set PYTHONPATH=.
.venv\Scripts\python.exe -B logs\m2_rev7\probes_after\cases-input.log
.venv\Scripts\python.exe -B logs\m2_rev7\probes_after\followup-input.log
.venv\Scripts\python.exe -B logs\m2_rev7\probes_after\orphan-input.log
.venv\Scripts\python.exe -B -m unittest level1_groundwater.tests.test_v_revision7_evidence_contract -v
```

## R7.J Risks and recovery limits
- **Permanent block.** A window with an unrecognised envelope, a changed plan or a duplicate archive
  claim stays REVIEW_REQUIRED, and requeue cannot clear it. Resolution needs a durable operator
  decision record and a new collection identity. Neither is implemented (Codex's recommendation; future
  work).
- **Undecodable bytes.** Bytes that name no total field are treated as stating nothing. A truncated
  body could have lost a total.
- **Forged orphans.** A forged but fully consistent orphan (its own fresh body, the planned request, a
  unique well-formed UID) cannot be told apart from a genuine unrecorded transmission. It is promoted
  and charged, which is conservative for the budget.
- **Plain resume.** It does not inventory files. Ownership problems are found by `--revalidate`,
  `verify`, audit export and the executor before any request on that window.
- **Cost.** The per-window folder listing and the double rebuild per execution have not been measured
  at nationwide scale.
- **Live data.** The live API sends no pagination metadata, so requirement checks remain no-ops on
  live data. The identity, request and ownership checks always apply.

## R7.K Instructions for Codex (independent verification)
1. Read ADR-0011 and R7.B–R7.D.
2. Rerun your Revision 6 scripts unchanged (R7.I) and compare with R7.F. Read the CSVs yourself.
3. Try further adversarial fixtures, for example:
   - an orphan with its own fresh body;
   - an envelope with only a new field and no totals;
   - a corrupt body with a truncated total;
   - a changed `dataset_code`;
   - a copy in another window's folder.
4. Run the §9 sequence (R7.G). Clear or wait for the concurrent session's `logs/m2test_*` leftovers
   before `verify_m1`.
5. Confirm the sample hash (R7.H).

**Verdict requested:** M2 Revision 7 PASS or FAIL. M2 remains REVIEW PENDING until then.

# Revision 6 handoff — M2 Revision 6: ledger/archive reconciliation (false verified completion)

## R6.A Summary
- **Implementer:** Claude Code. **Reviewer:** OpenAI Codex. **Date:** 2026-12-03, 10:31–11:15 IST.
- **Input:** the user's "M2 critical defect correction — final data-integrity repair" brief, and Codex's
  final independent report with its probe scripts (read only):
  - `logs/combined_20261203043859/probe-input.log`;
  - `logs/independent_20261203045102/extra-input.log`.
- **Ownership.** No other session was writing when work began: no process ran, and no M2 file had
  changed since 2026-12-02 23:11. The M3 modules and handoff were not touched.
- **Both HIGH findings are corrected**, and Codex's unchanged probe scripts now show fail-closed
  results (R6.D).
- **Status:** M2 stays **REVIEW PENDING**. It is not self-approved and no milestone status was changed.
- **Design record:** `docs/decisions/ADR-0010-m2-revision6-ledger-archive-reconciliation.md`.

## R6.B Root cause (exact)
`evidence.advertised_constraints`, the single source of a window's pagination requirement for the
executor, requeue, deep resume, verify and export, rebuilt the requirement from **mutable ledger
fields** and silently skipped an attempt in two places (Revision 5 code, `evidence.py` about lines
290–307):
1. **H1.** `cls = ac.classify(a["http_status"], body)` used the **ledger's** HTTP status. Set it to 503
   and the authentic response advertising 2 pages and 20 records classified as TRANSIENT, so it
   contributed no requirement. Nothing compared the ledger status with the checksum-verified
   sidecar, which still said 200: neither `receipt_problem` nor `audit.verify` (the sidecar check at
   `audit.py:87` compared only the attempt ID and body checksum).
2. **H2.** `if archive.verify(body) != "OK": continue` dropped any missing or corrupt body. Verify then
   downgraded the loss to an "acknowledged loss" warning once the receipt was invalidated
   (`audit.py:54`).

With the requirement gone, the re-fetched 10 + 1 records looked like an ordinary short-page ending,
so the window was certified VERIFIED_COMPLETE and exported.

## R6.C Files changed
| Path | Change |
|---|---|
| `level1_groundwater/src/evidence.py` | `advertised_constraints` rewritten, same signature. New helpers: `_window_attempt_evidence` (ledger rows plus sidecars in the window's archive folders), `_reconcile_attempt`, `_add_if_advertised`, `_could_advertise`. `AdvertisedConstraints` gains `problems`, `add_problem`, `integrity_problem` and `blocking`. `end_problems` and `binding` now include problems, and `summary` gains `evidence_problems`. `receipt_problem` compares `http_status` across receipt, ledger and sidecar. Empty confirmations are classified with the sidecar status and must match the ledger status. New codes: `LEDGER_ARCHIVE_CONFLICT`, `ADVERTISED_EVIDENCE_UNVERIFIABLE` |
| `level1_groundwater/src/pagination.py` | `run` stops on `cons.blocking()` (integrity, then conflict) before any request |
| `level1_groundwater/src/audit.py` | `verify`: ledger/sidecar disagreement on intact files (`http_status`, `window_id`, `page`, `kind`, `body_file`) is an issue, never an acknowledged loss. `normalise_profile`: `windows_excluded_from_verified_export` with status and reason |
| `level1_groundwater/src/__init__.py` | `CODE_VERSION` 0.2.3 (Revision 6). Schema and parser versions unchanged |
| `level1_groundwater/tests/test_u_ledger_archive_reconciliation.py` | **New** group U: 25 tests covering brief tests A–J |
| `level1_groundwater/tests/test_d_checkpoint.py` | 2 tests updated to the stricter expectation (commented "Revision 6") |
| `level1_groundwater/tests/test_i_failures.py` | 1 test updated (commented) |
| `level1_groundwater/tests/test_n_evidence_status.py` | `missing_body` and `checksum_mismatch` subtests updated (commented). The other tamper types keep the original repair assertions |
| `docs/decisions/ADR-0010-…md`, this handoff, `MILESTONES.md` (M2 history line only) | documentation |

**Not changed:**
- any `m3_*` module, `plan_m3.py`, or M3 test or document;
- `config/`, `tools/`;
- `collector.py`, `checkpoint.py`, `response_archive.py`;
- `data/` (all hashes identical, R6.G).

**Why the 5 existing tests changed (not weakened).** They expected a damaged HTTP 200 body to be
re-fetched and the window to end VERIFIED_COMPLETE. That is precisely the H2 path Codex rejected:
- every detection assertion is kept: the issue text, the ARCHIVE_* error, the invalidated receipt,
  and the damaged file kept;
- the outcome assertions are now stricter: REVIEW_REQUIRED with `ADVERTISED_EVIDENCE_UNVERIFIABLE`,
  **no request sent**, and no verified export.

## R6.D Mandatory fault-injection results (group U; all offline, temporary fixtures under `logs/m2test_*`)
| Brief test | Test(s) | Result |
|---|---|---|
| **A** exact failure: 20 advertised, then 200→503, then 10 + 1 | `test_a_exact_200_to_503_fault_is_fail_closed_on_every_path`, `test_a_requeue_again_still_blocks_without_requests`, `test_a_mutation_after_an_honest_shortfall_and_a_forged_completion_are_rejected` | REVIEW_REQUIRED `LEDGER_ARCHIVE_CONFLICT` ("http_status: ledger 503 != archive 200"). 0 data requests sent. Requirement (2, 20) kept with its source UID and body SHA. verify FAIL, audit REFUSED, CSV files absent. Two deep resumes never certify. A forged VERIFIED_COMPLETE/11 is rejected |
| **B** valid 10 + 10 control | `test_b_consistent_history_10_plus_10_completes_and_exports_20`, `test_b_normal_window_without_totals_is_unaffected` | VERIFIED_COMPLETE 20. verify and audit PASS. **20 CSV rows** read from the file. Deep resume finds 0 broken. A plain 25-record window exports 25 |
| **C** status mutations | page 0, 1 and 2 changed to 503, 500, 404 and 429; the receipt copy alone; a VERIFIED_EMPTY confirmation (200→404); a genuine archived HTTP 503 relabelled 200; the advertising attempt moved to another window, page changed, body checksum changed, body path changed; ledger row deleted | Every case: verify FAIL or blocked, audit refused, never certified. A deleted row is rebuilt from its sidecar by recovery, and the 20-record requirement still applies |
| **D** missing evidence | historical body deleted, corrupted, or both body and sidecar deleted; sidecar deleted with the body intact; damage on a complete window | Unreadable body: `ADVERTISED_EVIDENCE_UNVERIFIABLE`, 0 requests, 0 export, a forged completion rejected. Intact body without a sidecar: the requirement is still enforced (`PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED`) |
| **E** restart and deep resume | process killed (`KeyboardInterrupt`) while page 1 was in flight, SQLite reopened, resumed and deep-resumed twice; status mutation then 3 restart and deep-resume cycles | The requirement survives every reopen. Never certified |
| **F** re-fetch without totals | `test_f_requirement_survives_a_refetch_that_omits_totals` | REVIEW_REQUIRED `PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED`. 0 exported. The excluded window is listed with its reason |
| **G** conflicting totals | 20 versus 30; conflict plus a ledger mutation | `PAGINATION_ADVERTISED_CONFLICT`. A later "complete" answer is not used and no request is sent. Both problems are reported |
| **H** export safety | four windows: verified, short, conflicting, damaged | audit PASS. **Exactly 5 CSV rows, all from the verified window.** The 3 excluded windows are listed with their reason categories. Coverage says "incomplete". A ledger conflict anywhere refuses the whole export |
| **I** crash and transaction safety | crash while deep resume demotes; crash while the executor records the block; crash mid-refetch of a shortfall | The rolled-back transaction leaves the old status, but verify and audit still refuse. A restart blocks again. VERIFIED_COMPLETE never appears in the status history |
| **J** repeated reproduction | `test_j_exact_reproduction_repeated_on_fresh_fixtures` | 2 independent temporary fixtures, both fixed |

**Codex's own probe scripts**, unchanged, on the corrected code (run twice):
- `B historical ledger HTTP mismatch`: REVIEW_REQUIRED, 0 records, `LEDGER_ARCHIVE_CONFLICT`, verify
  FAIL (was VERIFIED_COMPLETE 11, PASS).
- `ledger-only`: verify FAIL, audit FAIL, deep resume broken 1, then REVIEW_REQUIRED (was PASS
  everywhere).
- `missing-history` and `changed-history`: REVIEW_REQUIRED, audit input 0 (was VERIFIED_COMPLETE 11,
  audit input 11).
- `B control`: VERIFIED_COMPLETE 20. `B short`: REVIEW_REQUIRED. The version downgrade still fails.
  Budget and Retry-After are unchanged.

**Mutation check** (scratch, in memory via `mock.patch`, no source edits). Four mutations were run
against group U, and **all 4 were killed**:
- the Revision 5 builder restored: 23 of 25 tests fail, and tests A, J and D-historical all fail with
  Codex's exact "VERIFIED_COMPLETE … 11 record(s)";
- integrity problems dropped: 23 of 25 fail;
- the executor ignores integrity: 23 of 25 fail;
- unreadable advertisements ignored: 15 of 25 fail.

The controls (B) and the intact-body case pass under the Revision 5 builder, as intended: they guard
against over-blocking.

## R6.E Revision 5 regression results
- **Version downgrade:** group R (47 tests) passes unchanged. Codex's probe "A downgrade" still gives
  PROVENANCE_CONFLICT, audit refused and deep resume demoting the window.
- **Archived record count after requeue:** group R `AdvertisedRecordConstraintTests` pass. Group U
  confirms the protection now also survives changed ledger metadata (H1) and damaged history (H2).
- **Other guarantees:** groups A–P pass, covering:
  - reserve-before-send and the durable budget;
  - Retry-After deadlines;
  - atomic split;
  - verified-empty evidence;
  - archiving and checksums;
  - crash recovery;
  - station identity;
  - aliases;
  - redirects.

  Codex's budget and Retry-After probes give the same results as before.
- **The genuine sample copy** (group R `GenuineSampleTests`) passes verify, audit and deep resume.

## R6.F Complete test results (logs: `logs/m2_rev6/`, exit codes in `summary.log`)
| # | Command | Time (IST) | Exit | Result |
|---|---|---|---|---|
| A | `.\.venv\Scripts\python.exe -B -m unittest discover -s level1_groundwater/tests -t . -v` | 10:51–10:52 | 0 | **453 passed** (428 + 25 new), 0 failed, 0 errors, 0 skipped |
| A′ | same with `-W default` after fixing a ResourceWarning in a new group U test | 10:59–11:01 | 0 | 453 passed, **0 warnings** |
| B | `.\.venv\Scripts\python.exe -B -m unittest discover -s tools/tests -t . -v` | 10:52 | 0 | 63 passed, 0 skipped, 0 warnings |
| C | `.\.venv\Scripts\python.exe -B tools/verify_m0.py` | 10:52, and again 11:01 | 0 | RESULT: PASS (19 checks) |
| D | `.\.venv\Scripts\python.exe -B tools/verify_m1.py --full` | 10:52–10:59 | 0 | RESULT: PASS, checked=11,765, mismatches=[] |
| E | `.\.venv\Scripts\python.exe -B level1_groundwater/collect_groundwater.py verify --profile sample` | 10:59 | 0 | PASS: 30 attempts, 20 valid receipts, 5 VERIFIED_COMPLETE and 3 VERIFIED_EMPTY, 0 issues, 0 warnings, 30 of 30 requests used, 0 evidence problems |

- **Safety of the commands, checked before running:**
  - the unit suites use `FakeWris` and temporary workspaces (`logs/m2test_*`, all removed afterwards);
  - `verify_m0` and `verify_m1` read and hash only;
  - sample verify opens the checkpoint read-only.
- **No India-WRIS request was made.**
- **M3 unaffected:** `plan_m3.py --today 2026-12-02` gives output byte-identical to
  `docs/architecture/m3_planning/dry_run_rev2/` (temporary copy compared, then removed).

## R6.G Original M2 sample integrity
- **Checksums.** SHA-256 of all 156 files under `data/` was recorded before any code change and
  compared after the final run: **all identical**. That covers the checkpoint `ed1730a8…5ae7`, the
  30 response bodies, the sidecars, the processed exports and the sample audit.
- **Disposable copies only.** No destructive test touched the real sample. Group R copies the sample
  into a temporary workspace.
- **Read-only verification.** The sample verifies with 30 attempts, 20 receipts, 5 + 3 terminal
  windows and **no evidence problems**: every ledger row agrees with its archived sidecar.

## R6.H Remaining technical issues (unresolved)
1. **No operator resolution path for blocked windows (design gap, by intent).** A window with a
   ledger/archive conflict or an unreadable HTTP 200 body now stays REVIEW_REQUIRED, and requeue
   sends nothing for it. This applies even when the lost body was a current receipt that a re-fetch
   could replace, and even under the live contract, which advertises no totals.

   A controlled, auditable resolution needs a design decision. Options:
   - a recorded operator decision with evidence;
   - re-collection under a new window identity;
   - persisting advertisements at ingest (ADR-0010, "Alternatives").

   Until then, damage costs coverage, never correctness.
2. **Coordinated multi-field tampering remains undetectable.** For example, rewriting a sidecar and
   its ledger checksum together. The archive is local and unsigned; the same limit applied in
   Revision 5.
3. **A conflict anywhere fails verify for the whole checkpoint**, and audit then refuses the whole
   export, not just that window. This is fail-closed and consistent with the existing design for
   tampered evidence. Per-window exclusion applies to honest review states (shortfall, conflicting
   totals, unreadable history after demotion).
4. **Not M2, recorded for completeness.** Codex finding H3 (MEDIUM, M0) is out of this brief's scope
   and was not touched: `tools/verify_m0.py` accepts arbitrary extra files under
   `docs/architecture/m3_planning/dry_run_rev2/`.
5. **M3 integration IR-1 to IR-5 is not implemented** (brief §9). `M2_GATE_INTEGRATION` stays False,
   and `M3-A-0001` stays DRAFT.

## R6.I Instructions for Codex (independent verification)
1. **Reproduce the original failure:**
   - Run `Get-Content -Raw logs\combined_20261203043859\probe-input.log | .\.venv\Scripts\python.exe -B -`.
     The `B historical ledger HTTP mismatch` line must **not** show VERIFIED_COMPLETE.
   - Run `Get-Content -Raw logs\independent_20261203045102\extra-input.log | .\.venv\Scripts\python.exe -B -`.
     Expect: `ledger-only` verify FAIL; `missing-history` and `changed-history` REVIEW_REQUIRED with
     audit input 0.
2. **New regressions:**
   `.\.venv\Scripts\python.exe -B -m unittest level1_groundwater.tests.test_u_ledger_archive_reconciliation -v`
   (25 tests). The fixtures are in the file, and `Base.advertised_fixture` is the Codex starting point.
3. **Full suites and verifiers:** commands A–E in R6.F.
4. **Independent probes worth adding:**
   - mutate other ledger fields: `kind`, `meta_rel`;
   - plant an extra sidecar in a window's archive folder;
   - remove a window's archive folder entirely;
   - confirm that changing any single field never yields VERIFIED_COMPLETE with fewer records than
     advertised;
   - inspect the CSV directly.
5. **Review points:**
   - ADR-0010 supersedes ADR-0008's acceptance of acknowledged loss;
   - the stricter behaviour for damaged current receipts (R6.H.1);
   - the 5 updated tests (R6.C).

## R6.J Status
**M2 CORRECTION IMPLEMENTED — READY FOR CODEX REVIEW.** M2 remains REVIEW PENDING.

---

# Revision 5 handoff — M2 Revision 5: final evidence-integrity corrections

## R5.A Executive summary
- **Milestone:** M2 — Groundwater Collector Development. **Implementer:** Claude Code. **Reviewer:**
  OpenAI Codex. **Date:** 2026-12-02, about 22:35–23:30 IST (17:05–18:00 UTC).
- **Input:** the user's "M2 Revision 5 — final evidence-integrity corrections" brief and the Codex
  report (read only).
- **Both HIGH defects were reproduced first**, on the unchanged Revision 4 code, with the exact Codex
  steps. Both are now corrected:
  1. **Version downgrade.** Mutable `runs.code_version` can no longer select the legacy rules.
     Provenance is corroborated by four independent markers, two of them in the checksum-verified
     archived sidecar. A conflict or a missing marker fails closed.
  2. **Lost record count.** Every `totalPages` and every record total an archived response advertised
     is a persistent constraint, rebuilt from the immutable archive with its source attempt. Pages
     and records must both equal it. Contradictions go to review. Enough pages never stand in for
     records.
- **Shared validator:** the executor, structural and deep resume, verify and audit/export use the same
  functions.
- **Tests:** 47 new tests (group R). 3 existing tests that relabelled modern evidence as historical
  were replaced by the full historical form plus a negative downgrade check, as Codex asked.
  Collector suite 353/353, tools 63/63, verify_m0 PASS, verify_m1 `--full` PASS. Mutation check:
  11/12 killed; the 1 survivor is an equivalent mutant (R5.H).
- **The original sample is unchanged and still verifies PASS.** It has 30 attempts, all corroborated
  LEGACY, no constraints, 13,444/13,012 recounted in a copy. Checkpoint SHA-256 `ed1730a8…5ae7`;
  all 75 evidence files are byte-identical before and after.
- **Status:** M2 stays **REVIEW PENDING**. M2 PASS is not claimed. M3 is not started by this work.
- **Design record:** `docs/decisions/ADR-0008-m2-revision5-provenance-and-pagination.md`. The brief
  asked for ADR-0007, but that number was taken during this revision by the concurrent M3
  planning session (R5.J).

## R5.B Version-downgrade root cause and correction
- **Reproduction** (Revision 4 code):
  - a VERIFIED_EMPTY receipt written by 0.2.1 had its list removed → verify FAIL;
  - then only the receipt run's `code_version` was set to `level1_groundwater 0.1.0 (M2)` → verify
    **PASS**, audit **PASS**, deep resume **0 broken**.
- **Root cause:** `evidence.written_by_legacy_code` selected the rules from `runs.code_version`
  alone. The archived sidecar, which still said 0.2.1, was never consulted.
- **Correction:** `evidence.attempt_provenance` (ADR-0008 D1).
  - **Markers:** run `code_version`, ledger `parser_version`, and the sidecar's `collector_version`
    and `archive_format`. The sidecar is read only after its checksum matches the ledger.
  - **Conflicts:** markers that disagree; a run version different from the sidecar writer version
    (also within one generation); a legacy run after a modern run.
  - **Unknown:** any missing or unrecognised marker.
  - **Legacy** needs all four markers agreeing on 0.1.x.
  - **Applied to:** every receipt (ledger markers in the structural resume check, all markers in deep
    checks), every listed confirmation, every ledger confirmation of the legacy form, and every
    attempt in `verify`.
- **Result:** the exact Codex case now FAILs verify (`PROVENANCE_CONFLICT`) and audit (export
  refused). The structural resume check and deep resume both move the window to REVIEW_REQUIRED, and
  repeated restarts never restore VERIFIED_EMPTY.

## R5.C Historical compatibility design
- **Narrow path.** The legacy evidence form (a VERIFIED_EMPTY receipt without a confirmation list) is
  accepted only when:
  - the receipt's attempt is corroborated LEGACY;
  - every ledger page-0 no-data attempt of the window is corroborated LEGACY;
  - all the Revision 4 confirmation checks pass (checksums, sidecar identity, strict re-parse,
    metadata, independence).
- **Modern receipts.** A modern receipt that lost its list is FAIL ("confirmation list missing from a
  receipt written by corrected code") and never reaches this path.
- **Why the genuine sample passes.** All 30 sample sidecars say `aquaviz-gw-raw-1` /
  `level1_groundwater 0.1.0 (M2)`, all 30 ledger rows say `gw-parser-1`, and all 16 runs say
  `level1_groundwater 0.1.0 (M2)`. Modern code writes `aquaviz-gw-raw-2`, `gw-parser-2` and 0.2.x, so
  the generations are distinguishable without hard-coding any sample filename, UID or hash.
- **Later runs.** A modern run after legacy runs is consistent history, so the sample stays valid
  when resumed by current code. This is tested on a copy: deep resume reports 0 broken and sends
  0 requests.

## R5.D Persistent pagination and record-count design
`evidence.advertised_constraints` (ADR-0008 D2/D3):
- **Sources:** every archived, checksum-verified OK/EMPTY response of the window that advertised
  `totalPages` or a record total. Each source keeps its attempt UID, page, body SHA-256, request time
  and values. Removed, edited, corrupted or invalidated receipts cannot erase a constraint.
- **Conflict:** two different `totalPages` values, two different record totals, or `totalPages`
  inconsistent with a total give `PAGINATION_ADVERTISED_CONFLICT`. No value is chosen; both versions
  stay archived.
- **Completion** needs:
  - evidenced data pages **equal** to the advertised page count (`PAGINATION_PREVIOUSLY_ADVERTISED`;
    Revision 4 accepted more pages);
  - evidenced records **equal** to the advertised total (`PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED`;
    shortfall or excess).
  VERIFIED_EMPTY must satisfy the constraints with 0 pages and 0 records.
- **Executor:**
  - constraints are rebuilt before any request, and an archived conflict stops the window with
    0 requests;
  - each new response is added after the in-run checks, and a conflict stops before the next request;
  - both rule sets apply at the end of pagination;
  - a window with advertised totals is never split (`SPLIT_BLOCKED_BY_ADVERTISED_TOTALS`); `verify`
    flags such a SPLIT window.
- **No double counting:** only current VALID receipts count records. Invalidated receipts still
  count as constraints.
- **Reporting:** `verify` reports `pagination_constraints` per window with their sources, and
  `evidence_provenance` (`by_era`, `conflicts`).
- **Interpretation of brief §4A ("Verification FAIL, Audit FAIL, Export refused").**
  - A window the collector correctly holds in REVIEW_REQUIRED is consistent evidence. Its exit code
    and run status report it, and audit exports nothing from it (asserted: `records_in` 0).
  - The claim the defective code made, VERIFIED_COMPLETE with 11 of 20 records, now FAILs verify,
    FAILs audit with the export refused, and is demoted by deep resume.
  - Making `verify` FAIL for every review window would change an existing, tested contract. I did
    not do it; Codex may judge (R5.K).

## R5.E Exact source files modified
- **Code:**
  - `level1_groundwater/src/evidence.py`:
    - new: `AdvertisedConstraints`, `advertised_constraints`, `code_version_era`,
      `parser_version_era`, `Provenance`, `attempt_provenance`;
    - removed: `advertised_floor`, `floor_problem`, `written_by_legacy_code`;
    - changed: `receipt_problem`, `window_issues`, `_empty_issues`.
  - `level1_groundwater/src/pagination.py`: constraints at start, per new response and at end;
    `_confirm_empty`; split blocked when totals were advertised.
  - `level1_groundwater/src/audit.py`: `verify` checks and reports provenance for every attempt, and
    reports constraints.
  - `level1_groundwater/src/__init__.py`: `CODE_VERSION` `level1_groundwater 0.2.2 (M2 Revision 5
    provenance and pagination)`.
- **Tests:**
  - new: `level1_groundwater/tests/test_r_provenance_and_constraints.py`;
  - `tests/helpers.py`: additive `rewrite_sidecar`, `make_legacy` and legacy constants;
  - updated, each commented "Revision 5": `test_m_contract_empty.py` (1 test),
    `test_p_evidence_integrity.py` (2 tests).
- **Documents:**
  - this handoff and ADR-0008;
  - `MILESTONES.md` (M2 section only);
  - in `data/audit/m2/`: `collector_readiness_report.md`, `test_execution_report.md`,
    `pagination_test_report.md`, `checkpoint_integrity_report.md`.
- **Not modified:**
  - the sample checkpoint, raw archive, processed outputs and sample audit;
  - the Codex report and `config/`;
  - the M3 planning files (`m3_planning.py`, `plan_m3.py`, group Q, `docs/architecture/m3_planning/`,
    ADR-0007, `M3_implementation_report.md`);
  - `level1_groundwater/README.md`;
  - earlier AquaViz projects and the Recycle Bin.

## R5.F New regression tests (group R, 47 tests)
| Class | Tests | Covers |
|---|---|---|
| `VersionDowngradeTests` | 9 | Exact Codex case through verify, audit/export and deep resume. Every run downgraded. Runs and parser downgraded, sidecar still 0.2.x. Structural resume. Restarts never restore VERIFIED_EMPTY. Intact modern receipt PASS (era MODERN). Modern receipt missing its list. Intact list with run downgraded (conflict). Altered checksum, duplicate, missing and foreign confirmations after the downgrade |
| `LegacyProvenanceTests` | 13 | Full 0.1.0 form PASS (era LEGACY). Later modern runs are fine. Sidecar writer and format conflicts. Missing `collector_version` / `archive_format`. Ambiguous versions (bare name, foreign product, empty). NULL run version. Parser conflict. Legacy run after a modern run. Missing sidecar file. Damaged confirmation body. Missing, foreign and duplicate ledger confirmations |
| `ProvenanceOnDataReceiptsTests` | 3 | Run/sidecar conflict on a VERIFIED_COMPLETE window (verify, audit, deep resume). Same-generation relabels (0.2.0, 0.1.9). Provenance reported by verify |
| `GenuineSampleTests` | 5 | Copy of the real 30-request sample (originals only read). PASS with 30 attempts and 20 receipts; 5 complete + 3 empty; `by_era` `{LEGACY: 30}`; audit 13,444 / 13,012. No constraints. Deep resume 8 checked, 0 broken, 0 requests. Relabelled sidecar or parser FAILs |
| `AdvertisedRecordConstraintTests` | 17 | (A) exact 20 → 10 + 1 case: REVIEW_REQUIRED, nothing exported, forged claim FAILs verify and audit, deep resume demotes. (B) 10 + 10 control: VERIFIED_COMPLETE, verify and audit PASS, 20 records (no double count), deep resume 0 broken, constraint reported with its source. (C) removed metadata; removed row; corrupted receipt; restart after the first re-fetched page; partial then resume; contradictory totals (shrinking source); contradictory pages; growing source; more records; more pages (only `totalPages` advertised); missing page; empty re-fetch; repeated body (no split); duplicate page evidence; constraints rebuilt from the archive alone |

## R5.G Independent pre-fix failure reproductions
A scratch module, briefly placed in `level1_groundwater/tests/` and then deleted, ran on the
**unchanged Revision 4 code** with temporary checkpoints and the fake transport. It used only
existing APIs:

```
D1 after stripping list: verify FAIL
D1 after run downgrade: verify PASS audit PASS deep-resume broken 0
D2 initial: REVIEW_REQUIRED
D2 after re-fetch 10+1: VERIFIED_COMPLETE 11 verify PASS audit PASS
```

Both match Codex's report. After the correction, group R asserts the opposite of each defective
result.

## R5.H Final offline test results (2026-12-02, about 23:05–23:25 IST, from `E:\classification`)
| Check | Command | Exit | Tests | Passed | Failed | Skipped |
|---|---|---|---|---|---|---|
| Collector tests | `.\.venv\Scripts\python.exe -B -m unittest discover -s level1_groundwater/tests -t . -v` | 0 | 353 | 353 | 0 | 0 |
| Tools tests | `.\.venv\Scripts\python.exe -B -m unittest discover -s tools/tests -t . -v` | 0 | 63 | 63 | 0 | 0 |
| M0 foundation | `.\.venv\Scripts\python.exe -B tools/verify_m0.py` | 0 | RESULT: PASS | | | |
| M1 full | `.\.venv\Scripts\python.exe -B tools/verify_m1.py --full` | 0 | RESULT: PASS (0 added/removed/modified) | | | |
| Sample verify | `.\.venv\Scripts\python.exe -B level1_groundwater/collect_groundwater.py verify --profile sample` | 0 | PASS: 30 attempts, 20 receipts, 5 + 3 windows, 0 issues, 0 warnings, provenance `{LEGACY: 30}`, 0 conflicts, 0 constraints | | | |

- **Collector count:** 280 (Revision 4) + 26 (group Q, added by the concurrent M3 planning session)
  + 47 (group R) = 353. No test was deleted, disabled or weakened.
- **Before each command,** I checked that it does not write to the real checkpoint and makes no
  request: `verify` opens SQLite `mode=ro`, attaches no log file and uses no transport. Every test
  uses temporary workspaces under `logs/` and the fake transport.
- **Warnings during the session:**
  - an earlier full run showed group-Q failures while the concurrent session was editing group Q,
    and `data/audit/m3/` existed (created at 22:43 and removed at 22:57 by that session, not by
    this work);
  - the final run is clean.
- **Mutation check:** scratch copy of the package. The project files were never mutated. The
  genuine-sample tests skip in the copy.
  - 12 mutations: 11 killed.
  - The survivor M5 makes the legacy-form gate use ledger markers only and ignore its problem. It is
    an equivalent mutant: the same attempt is re-checked deeply by the per-confirmation provenance
    loop and by `receipt_problem`, so one layer of defense in depth cannot change the outcome.
  - Details: `data/audit/m2/test_execution_report.md`.

## R5.I Original sample checksum verification
- **Checkpoint:** SHA-256 `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7` before
  any change and after all work; it matches the recorded value.
- **Evidence files:** 75 files in total, SHA-256 per file, compared before and after with `diff`:
  **identical**.
  - 30 bodies and 30 sidecars;
  - 4 processed files;
  - 11 sample-audit files.
- **Read-only access:** the sample was opened only read-only, or copied into temporary test
  workspaces. No discrepancy was found by the stricter validation.

## R5.J Remaining technical limitations
1. **Checksums, not signatures.** Someone who rewrites sidecars and their ledger checksums
   consistently can forge provenance (ADR-0008 §3). Even then, the legacy path checks the ledger's
   archived no-data attempts in full.
2. **A changed source stays in review.** A source that changes between requests keeps the window in
   REVIEW_REQUIRED. No evidence-based resolution mechanism exists yet; designing one is a **user
   decision**.
3. **Acknowledged losses drop constraints.** A damaged archived body contributes no constraint once
   its loss is acknowledged. Without metadata live, this has no practical effect.
4. **No split with advertised totals.** Such a window goes to review instead of being split.
5. **Pagination metadata has never been observed live.** The constraint rules are tested offline
   only.
6. **Concurrent session.** A separate Claude Code session did user-authorized M3 offline planning in
   this workspace at the same time:
   - it edited `MILESTONES.md` (M3 section) and `level1_groundwater/README.md`;
   - it created ADR-0007 and group Q;
   - it created and later removed `data/audit/m3/`.
   I did not edit any of its files. My only `MILESTONES.md` change is the M2 section, made after a
   fresh read. Under the single-writer rule, the user should confirm that only one session writes
   to shared status files from now on.
7. **Carried over:**
   - uncertain-attempt deadline;
   - registry INCOMPLETE;
   - 2020 and manual availability UNKNOWN;
   - padded spellings unresolved;
   - legacy preservation plan with the user;
   - M0 pip inventory reconciliation.

## R5.K Readiness for Codex independent review
**READY FOR CODEX RE-VERIFICATION.** M2 stays **REVIEW PENDING**. I do not claim M2 PASS.

Suggested checks for Codex:
1. Re-run both disposable probes from the Codex report against this code:
   - the 0.2.1 receipt with its list removed and `runs.code_version` set to 0.1.0;
   - 20 advertised, then 10 + 1 re-fetched without metadata.
2. Review `evidence.attempt_provenance`, including the `UNRECORDED` exemption, and
   `AdvertisedConstraints` (exact-equality pages, record totals, conflict rule), plus their use in
   `receipt_problem`, `_empty_issues`, `window_issues`, `pagination.run`, `_split_or_review` and
   `audit.verify`.
3. Judge the §4A interpretation (R5.D): a correctly held REVIEW_REQUIRED window verifies, while the
   false VERIFIED_COMPLETE claim fails.
4. Confirm the genuine sample's provenance markers independently (30 sidecars, 30 ledger rows,
   16 runs).

# Revision 4 handoff (kept as history; superseded where marked)

## R4.1 Summary
- **Milestone ID:** M2 — Groundwater Collector Development
- **Responsible agent:** Claude Code (implementation). **Reviewer:** OpenAI Codex.
- **Date:** 2026-12-02, correction work about 16:15–17:30 UTC.
- **Input:** the user's "M2 final evidence-integrity corrections" brief and the Codex report
  `docs/milestone_reports/M2_verification_report.md` (read only; not edited).
- **Authorization:** offline corrections and tests only; zero live requests; no collection,
  rainfall/ET, M3 or model training; no change to earlier AquaViz projects or the Recycle Bin.
- **Resulting status:** M2 stays **REVIEW PENDING**. **Readiness: READY FOR CODEX RE-VERIFICATION.**
  M2 PASS is not claimed.
- **Design record:** `docs/decisions/ADR-0006-m2-evidence-integrity.md`.

## R4.2 Findings corrected in this revision
Each finding was first reproduced by a new test against the unchanged Revision 3 code: all 29
group-P tests were run before any fix: 23 failed (37 failures and errors counting sub-tests) and
6 passed. The 6 are 5 controls plus the registry-storage check, which already passed because the
registry stored exact spellings and the defect was in `geography.pairs`. After the fix all 29 pass.

| # | Codex finding (report item) | Severity | Root cause | Correction | Regression tests (group P) |
|---|---|---|---|---|---|
| 1 | Two page-0 no-data envelopes advertising `totalPages=2`, `totalRecords=20` became VERIFIED_EMPTY; verify and audit passed (item 5) | HIGH | The empty path never looked at the envelope's pagination metadata; the validator only re-classified the body | `evidence.empty_page0_problem` (same `PaginationState` rules): checked on the first response and on every confirmation before another request, and by the validator on the stored receipt and on every archived confirmation (listed and legacy form). Contradiction gives `REVIEW_REQUIRED` / `EMPTY_METADATA_CONFLICT` | `FalseEmptyTests`: Codex case (1 request, no receipt), 6 contradicting fields, consistent zero metadata accepted, contradiction on the 2nd confirmation, verify/audit/revalidate on consistently forged archived bodies, legacy-form confirmations |
| 2 | Removing the receipt's stored metadata, then requeue: VERIFIED_COMPLETE with one send; deep verify passed although the archive said `totalPages=2` (item 4) | HIGH | Executor and validator read pagination metadata from the mutable receipt | Receipt metadata must equal the archived body's (`PAGINATION_META_MISMATCH`); executor and verify read metadata from the bodies; mismatched receipts are rebuilt from the body (`RECEIPT_META_REPAIRED`, no request); the most pages any archived response advertised is a floor (`PAGINATION_PREVIOUSLY_ADVERTISED`) | `DamagedPaginationReceiptTests`: Codex case (requeue: still REVIEW_REQUIRED, 0 extra requests, receipt repaired, verify PASS afterwards), 5 manipulated/inconsistent forms, window forged to COMPLETE (verify, audit, revalidate), requirement kept across a re-fetch without metadata, control |
| 3 | Second confirmation checksum replaced by 64 zeros: verify and audit PASS (item 7) | HIGH | The validator checked the ledger attempt's file but never compared the checksum recorded in the receipt; a missing or damaged list fell back to the legacy rules | `confirmation_form` (LISTED / LEGACY / MALFORMED, strict entry shape); recorded vs ledger checksum (also in the structural resume check), the receipt's own entry vs the receipt, attempt identity, page, kind, classification, body and sidecar checksums, sidecar identity, strict re-parse, metadata, independent files; legacy form only for receipts written by code 0.1.x | `EmptyConfirmationEvidenceTests`: Codex case (verify, audit, revalidate), structural resume, own checksum, missing and foreign attempts, mismatched body, tampered sidecar (checksums made consistent), shared archived file, 9 malformed lists, unparseable metadata, removed list on a new receipt, genuine legacy receipt (PASS, then tampered: FAIL) |
| 4 | `geography.pairs` stripped and de-duplicated padded spellings before alias processing (item 10) | MEDIUM | Names were trimmed when the registry became request triples | Exact source spellings only; padded spellings are not requested and are reported as UNRESOLVED (`plan`, `status`/registry summary, `audit`, variant notes) unless a VERIFIED alias names them; legacy import keeps spellings | `GeographicWhitespaceTests` (discover → plan → collect → audit): exact registry, Codex case, reporting in status/notes/audit, verified whitespace alias resolves only its variant, unverified alias resolves nothing, internal whitespace sent exactly, `pairs` never strips |

## R4.3 Previous findings independently resolved
Codex report items and their state after this revision:

| Codex item | Codex result (2026-12-02 report) | This revision |
|---|---|---|
| 1 Budget | PASS | unchanged |
| 2 Retry deadline | PASS (limitation: an uncertain attempt's unknown deadline cannot be reconstructed; 900 s cooldown) | unchanged; limitation still recorded |
| 3 Split | PASS | unchanged |
| 4 Pagination | **FAIL** | corrected (finding 2) |
| 5 Response validation | **FAIL** | corrected (finding 1) |
| 6 Empty transaction | PASS (semantic defect = item 5) | unchanged |
| 7 Evidence reconciliation | **FAIL** | corrected (finding 3) |
| 8 Run status | PASS ("upstream false terminal states still propagate") | the false terminal states of items 4, 5, 7 are removed at the source |
| 9 Identity | PASS | unchanged |
| 10 Aliases | **FAIL** (whitespace) | corrected (finding 4) |
| 11 Redirect | PASS | unchanged |

## R4.4 Files
- **Created:**
  - `level1_groundwater/tests/test_p_evidence_integrity.py` (29 tests);
  - `docs/decisions/ADR-0006-m2-evidence-integrity.md`.
- **Modified, code:**
  - `level1_groundwater/src/evidence.py`: `empty_page0_problem`, `stored_pagination_meta`,
    `advertised_floor`, `floor_problem`, `body_pagination_meta`, `confirmation_form`,
    `written_by_legacy_code`, `receipt_problem` (metadata vs body), `window_issues`/`_complete_issues`
    (metadata from bodies, floor), `_empty_issues` rewritten;
  - `level1_groundwater/src/pagination.py`: metadata of reused pages from the body, receipt metadata
    repair, floor at every end of pagination, contradicted-empty check before and during confirmation
  [Revision 5: the page floor lost the record total (Codex HIGH); it is replaced by
  `advertised_constraints`, see R5.D];
  - `level1_groundwater/src/geography.py`: `representable`, exact `pairs`, `unrepresentable_rows`,
    `variant_notes` (UNRESOLVED whitespace notes), `registry_summary` (unresolved count and rows),
    exact legacy import;
  - `level1_groundwater/src/collector.py`: planner reports or alias-resolves unrepresentable rows
    (`unresolved_geographic_variants`); `audit` lists `unresolved_geographic_coverage`;
  - `level1_groundwater/src/__init__.py`: `CODE_VERSION` 0.2.1.
- **Modified, tests** (each change commented "M2 correction (Codex re-verification ...)"):
  - `test_g_workspace.py::test_legacy_snapshot_imported_read_only_and_unverified`: asserted 2
    request pairs after trimming `Tarn Taran `. It now asserts 1 request pair plus 2 unresolved
    padded rows with exact spellings;
  - `test_m_contract_empty.py::test_pre_correction_evidence_form_is_checked_as_strictly`: removing
    the list from a new receipt now FAILs first; PASS only after the run is marked as 0.1.0 code.
    The tamper check that follows is unchanged.
- **Modified, documents:** this handoff, `MILESTONES.md`, `level1_groundwater/README.md`,
  `docs/decisions/ADR-0005-m2-correction-design.md` (superseded notes), and in `data/audit/m2/`:
  `collector_readiness_report.md`, `test_execution_report.md`, `pagination_test_report.md`,
  `checkpoint_integrity_report.md`, `resume_test_report.md`, `api_contract_validation.md`,
  `geographic_registry_validation.md`.
- **Not modified:** the sample checkpoint, raw archive, processed outputs and sample audit; the
  Codex report; `config/`; earlier AquaViz projects; the Recycle Bin.

## R4.5 Commands and results (final run, 16:49–16:55 UTC, from `E:\classification`)
| Check | Command | Exit | Passed | Failed | Errors | Skipped |
|---|---|---|---|---|---|---|
| Collector tests | `.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t . -v` | 0 | 280 | 0 | 0 | 0 |
| Tools tests | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v` | 0 | 63 | 0 | 0 | 0 |
| M0 foundation | `.venv\Scripts\python.exe tools\verify_m0.py` | 0 | RESULT: PASS | | | |
| M1 full | `.venv\Scripts\python.exe tools\verify_m1.py --full` | 0 | RESULT: PASS (11,765 re-hashed, 0 mismatches) | | | |
| Sample verify | `.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile sample` | 0 | PASS, 0 issues, 0 warnings | | | |
| Sample status | `... collect_groundwater.py status --profile sample` | 0 | 30/30, 5 complete + 3 empty, 0 unresolved spellings | | | |

Collector suite: 251 earlier tests + 29 new (group P) = 280. No test was skipped, deleted or
disabled.

Mutation check (scratch script, source restored byte for byte, SHA-256 checked):
- **11 Revision-4 mutations: all killed.** They are: executor accepts contradicted empties;
  validator ignores confirmation metadata; receipt metadata trusted; verify judges completeness from
  receipts; advertised floor forgotten; recorded checksums not compared; legacy form for new
  receipts; independence unchecked; confirmation sidecars unchecked; registry stripped and merged;
  unresolved spellings requested trimmed.
- **The 13 Revision-3 mutations, re-run: all still killed.**

## R4.6 Existing sample (read-only; nothing rewritten)
- 30 attempts, 30 bodies, 30 sidecars, 20 receipts. `verify` PASS under the stricter rules.
- **Recount:** recomputed in memory with the output in a temporary folder under `logs/`, then
  deleted. 13,444 source records, 432 exact duplicates, 13,012 telemetric rows, 0 conflicts,
  all identified by station code.
- **Evidence forms:** all 20 receipts store `{}` as pagination metadata, and no sample body
  carries metadata, so no metadata mismatch or advertised floor applies. The 3 VERIFIED_EMPTY
  receipts are the legacy form; their attempts belong to runs with `code_version`
  `level1_groundwater 0.1.0 (M2)`, so the legacy rules apply, with the full confirmation checks
  through the ledger (now including the metadata check).
- **No historical discrepancy found** by the stricter validation. The registry has no padded
  spelling (`unresolved_source_spellings` 0).
- **Digests** (identical to the original baseline before and after every check):
  - checkpoint SHA-256 `ed1730a8…5ae7`;
  - raw archive 60 files, 6,944,363 bytes, tree `71743e3e…d859`;
  - processed 4 files `96a23b83…55f5`;
  - sample audit 11 files `6f0f7639…9c61`.

## R4.7 Remaining limitations
- **Not observed live:** pagination metadata, error envelopes, 429/503, `Retry-After` and
  redirects. Their handling is tested offline only. With the live contract (no metadata) the new
  metadata checks are inert, and completeness rests on the short-page and no-data rules.
- **Source shrinkage:** the advertised-page floor sends a window to review if the source shrinks
  between requests. That is safe, but may need operator action.
- **Legacy rules:** they are selected by the run's recorded `code_version`. Someone able to rewrite
  both a receipt and `runs.code_version` could select them; they still check the ledger's page-0
  EMPTY attempts in full. [Revision 5: Codex showed that rewriting `runs.code_version` alone was
  enough (HIGH). This is corrected by corroborated provenance; see R5.B.]
- **Padded spellings:** they stay unresolved until evidence exists. Obtaining it needs an authorized
  live request, which is not authorized now.
- **Carried over:**
  - the uncertain-attempt cooldown cannot reconstruct an unknown server deadline (Codex item 2);
  - the registry is INCOMPLETE (2 of 32 district lists);
  - 2020 availability is UNKNOWN;
  - manual mode was not seen live;
  - the legacy preservation plan awaits the user;
  - `legacy_registry_snapshot` points into the Recycle Bin and is used only by an explicit import,
    which was not run;
  - M0's pip inventory reconciliation (Codex).

## R4.8 Changes requiring independent review (Codex)
1. Re-run the three disposable probes from the Codex report (items 4, 5, 7) and the whitespace
   registry case against this code.
2. Review `evidence.py` (`_empty_issues`, `receipt_problem`, `advertised_floor`) and
   `pagination.py` (`_valid_receipts`, `_confirm_empty`, `_end_problem`).
3. Review the legacy-form gate by `code_version`, and whether the receipt metadata repair is
   acceptable as derived-data repair.
4. Review the planner's unresolved-spelling reporting, and whether `COMPLETE_WITH_UNRESOLVED_SPELLINGS`
   is the right registry status.

# Revision 3 handoff (kept as history; superseded where marked)

> Implementation handoff from Claude Code to OpenAI Codex for independent verification.
>
> **Revision 3 answered Codex's first verdict "M2 FAIL — CORRECTIONS REQUIRED".** Codex's second
> review found four remaining defects in it (see Revision 4 above).

## R3.1 Summary
- **Milestone ID:** M2 — Groundwater Collector Development
- **Responsible agent:** Claude Code (implementation)
- **Date and time:** 2026-12-02, correction work 14:45–16:10 UTC (20:15–21:40 IST)
- **Input:** the user's "M2 critical correction and final implementation" brief. It lists 11
  defects verified by Codex. **The Codex verification report itself is not in the workspace**
  (`docs/milestone_reports/` holds no M2 report); the defects are taken from the brief.
- **Authorization:** offline corrections and tests only; zero live requests; no discovery, retry,
  collection, download, M3–M5, rainfall/ET or model training.
- **Resulting status:** M2 stays **REVIEW PENDING**.
- **Readiness:** **READY FOR CODEX RE-VERIFICATION**. M2 PASS is not claimed.

## R3.2 The 11 defects
| # | Defect (Codex, via the brief) | Root cause | Correction (files) | Regression and fault-injection tests |
|---|---|---|---|---|
| 1 | Request sent before it was charged; one-request budget could transmit twice | Ledger row written after the response | Reserve and commit before sending; `finalize_attempt`; recovery `RECOVERED_*`/`UNCERTAIN`; no refunds; same path for discovery, agency discovery, OpenAPI probe (`checkpoint.py`, `api_client.py`, `recovery.py`, `collector.py`) | J: `test_every_fault_point_is_charged_and_recovered`, `test_one_request_budget_never_transmits_twice` (6 fault points each), discovery/agency/probe tests; I: `test_failed_reservation_sends_nothing`, `test_failed_finalisation_after_send_is_recovered` |
| 2 | Server delay shortened or bypassed | Deadline written only with the outcome; large values "invalid" | Deadline committed before archival; restored from ledger/archive on start; no upper bound; unrepresentable → `BLOCKED_OPERATOR_REVIEW` until `--clear-retry-block`; deferral above the inline limit (`api_client.py`, `retry_policy.py`, `recovery.py`) | K: `test_next_send_never_before_the_server_deadline` (0/180/600/86400/HTTP-date/missing/invalid/negative × 429/503/application 429), crash during archival, failed ledger update, failed deadline commit, lost deadline row, restart before/after; unrepresentable block |
| 3 | SPLIT parent could be stranded without children | Separate transactions | One transaction (`pagination._split_or_review`); `repair_splits` on start; descendants in run scope (`checkpoint.py`) | L: failures before split / after first child / during second child / interrupt; restart; stranded repair; tiling; no duplicates; non-tiling → review |
| 4 | `totalPages=2` with 1 record marked complete | Advertised metadata not enforced | `evidence.PaginationState` in executor and validator; end at advertised last page | L: one page, two pages, exact multiple (with/without metadata), Codex case, advertised extra page, missing middle page, contradictory totals, total mismatch, duplicate page (index / no metadata), repeated body, interrupted traversal, metadata never replaced. **[Revision 4: incomplete; the metadata was read from the mutable receipt, so removing it bypassed the check (Codex item 4). Corrected in Revision 4, finding 2.]** |
| 5 | Lenient response parsing | Lossy decode; tolerated envelope changes | Strict contract for collection, verify, export (`api_contract.py`) | M: 24 contract cases (valid … changed envelope), unknown envelope → review in collection, application 429 retried, corrupted body retried; A updated |
| 6 | Interrupted empty confirmation gave VERIFIED_COMPLETE | Receipt and status separate; stale receipt trusted | One transaction; confirmation UIDs + body checksums in the receipt; stale page-0 receipt invalidated; legacy form validated equally (`pagination.py`, `evidence.py`). **[Revision 4: the recorded confirmation checksums were not compared, and a removed list fell back to the legacy form (Codex item 7); the no-data envelope's metadata was not checked (item 5). Corrected in Revision 4, findings 1 and 3.]** | M: first/second confirmation, interruption before commit, failure inside commit, Codex stale-receipt case, rate limit during confirmation, empty final page after data, inconsistent confirmations, duplicate identity, tampered evidence, legacy form |
| 7 | Receipt without attempt passed verify; missing receipt not repaired | Partial, separate checks | Shared validator `evidence.py` for verify, resume (structural), `--revalidate` (deep), executor, export; acknowledged-loss rule (`audit.py`, `collector.py`) | N: 9 tampers detected by verify; resume/revalidate detection and repair by re-fetch; missing ledger row rebuilt; IN_PROGRESS and RESERVED fail verify; export refused |
| 8 | 404 left the run COMPLETED; IN_PROGRESS checkpoint verified PASS | Status from loop end only; verify status computed early | Scope outcome `PENDING_/FAILED_WORK_REMAINS`; exit codes 0/1/2/3/4 (`RUN_EXIT`); verify status computed last; audit stops on FAIL (`collector.py`, `collect_groundwater.py`) | N: full plan, empty windows, 404, 429, failed page, incomplete split, scope with split children, interrupted, broken receipt (verify and audit exit 1), exit-code map |
| 9 | Unsafe observation identity | Name+coordinates identity; untyped fingerprint | Type-aware fingerprint; `UNRESOLVED_NO_STATION_CODE`; stations from codes only (`observations.py`, `audit.py`) | O: same name with different / missing coordinates, missing code variants, null vs "", identical records, modes/timestamps/agencies, conflicts, coverage never counts keys as stations |
| 10 | Case variants merged everywhere | One district's proof generalised | Evidence-backed alias file; only VERIFIED entries, exact state+agency; registry notes; late-arrival provisional windows (`request_planner.py`, `config.py`, `geography.py`, `collector.py`, `config/groundwater_request_aliases.json`) | O: verified, unverified, rejected, case, whitespace, scope (state/agency), duplicate source identities, alias validation, district IDs kept, late arrivals; G and E updated. **[Revision 4: the whitespace test started after the registry had already trimmed names (Codex item 10). Corrected in Revision 4, finding 4.]** |
| 11 | Redirects followed unchecked and uncharged | urllib default redirect handler | Deny-by-default opener; 3xx archived, charged once, window → review, run stops (`transport.py`, `api_contract.py`, `pagination.py`) | O: 301/302/303/307/308 to same host, other host, HTTP, loop; multiple redirects; unauthorized destinations never transmitted; redirect after a failed attempt; J: budget |

Each test file states which defect it covers. A mutation check reverted each correction in place
(13 mutations) and every one was caught (see R3.5).

## R3.3 Files created
- `level1_groundwater/src/evidence.py`: shared evidence validator, `PaginationState`.
- `level1_groundwater/src/recovery.py`: startup recovery of the ledger, deadlines and splits.
- `level1_groundwater/tests/test_j_budget_ledger.py`, `test_k_retry_deadlines.py`,
  `test_l_split_pagination.py`, `test_m_contract_empty.py`, `test_n_evidence_status.py`,
  `test_o_identity_geo_redirect.py` (91 tests).
- `config/groundwater_request_aliases.json`: alias evidence. Kept separate because
  `groundwater.json` must name no state (existing test).
- `docs/decisions/ADR-0005-m2-correction-design.md`.

## R3.4 Files modified
- **Code** (`level1_groundwater/src/`):
  - `__init__.py`: `CODE_VERSION` 0.2.0, `PARSER_VERSION` gw-parser-2; `SCHEMA_VERSION` unchanged at 1.
  - `api_contract.py`, `transport.py`, `response_archive.py`, `retry_policy.py`, `checkpoint.py`,
    `config.py`, `api_client.py`, `pagination.py`, `observations.py`, `request_planner.py`,
    `geography.py`, `audit.py`, `collector.py`.
  - CLI `collect_groundwater.py`: `--clear-retry-block`, exit codes via `RUN_EXIT`, audit FAIL → 1.
- **Config:** `config/groundwater.json`:
  - `network.uncertain_attempt_cooldown_sec` 900;
  - `collection.late_arrival_revisit_days` 90;
  - `geography.request_alias_file`.
- **Existing tests** (A, D, E, F, G, H, I): each assertion that encoded a defective behaviour was
  updated, with a comment naming the defect. Two tests were replaced by stronger ones. Nothing was
  deleted or skipped. Table in `data/audit/m2/test_execution_report.md` (Revision 3).
- **Documentation:**
  - `level1_groundwater/README.md`;
  - `data/audit/m2/collector_readiness_report.md`, `test_execution_report.md`,
    `pagination_test_report.md`, `checkpoint_integrity_report.md`, `resume_test_report.md`,
    `api_contract_validation.md`, `geographic_registry_validation.md`, `data_schema_validation.md`
    (each with a Revision 3 section; contradicted claims marked, not deleted);
  - `MILESTONES.md` (history entry; status unchanged).
- **Not modified:** the sample checkpoint, raw archive, processed outputs and `sample_run` audit
  tables (digests identical); `tools/`; anything outside `E:\classification`.
- **Removed:** none. Two functions were removed from `collector.py` and replaced by `recovery.py`
  and `revalidate_windows`: `reconcile_unrecorded_attempts` and `_revalidate_verified`.
- **Dependencies:** none added.

## R3.5 Commands executed and results (final run)
```text
.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t .   -> exit 0, Ran 251 tests, OK (0 skipped)
.venv\Scripts\python.exe -m unittest discover -s tools/tests -t .                -> exit 0, Ran 63 tests, OK (0 skipped)
.venv\Scripts\python.exe tools\verify_m0.py                                      -> exit 0, RESULT: PASS
.venv\Scripts\python.exe tools\verify_m1.py --full                               -> exit 0, RESULT: PASS (11,765 legacy files re-hashed, 0 mismatches)
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile sample  -> exit 0, PASS, 30 attempts, 20 receipts, 0 issues, 0 warnings
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py status --profile sample  -> exit 0, 30/30, no deadline/block, 0 reserved, 0 uncertain
(scratch, read-only) normalisation recomputed in memory                          -> 13,444 / 432 / 13,012 / 0 conflicts (identical to the record)
(scratch) mutation check, 13 mutations                                           -> 13 killed, 0 survived; src restored byte for byte
(scratch) sample evidence digests before vs after every check                    -> identical
```
The scratch scripts are in the session scratchpad, outside the project. They are not deliverables,
and their method is described in `test_execution_report.md`.

## R3.6 Existing sample evidence (brief §17, verified read-only)
- **Counts:** 30 attempts, 30 bodies and 30 sidecars (60 files), 20 receipts. 13,444 original rows,
  13,012 exported telemetric rows, 432 exact duplicates. 5 VERIFIED_COMPLETE and 3 VERIFIED_EMPTY.
  All confirmed under the corrected code.
- **Not modified:** nothing was rewritten. `audit` was not run on the sample, because it rewrites
  derived outputs.
- **Newly found 1:** the 3 VERIFIED_EMPTY receipts use the pre-correction evidence form, with no
  confirmation list. The validator now checks them through the ledger's page-0 EMPTY attempts
  (2 each) with the full checks. [Revision 4: the checks now also include the no-data envelope's
  metadata, and the legacy form is accepted only for receipts written by 0.1.x code.]
- **Newly found 2:** attempt #1 (`openapi`) is recorded `API_ERROR`, classified before
  `classify_openapi` existed. Under the current code it is `OK`. No window depends on it, and it
  was not rewritten.

## R3.7 Budget, retry, pagination, identity: guarantees and their limits
- **Budget:** no transmission without a committed reservation. Every reservation stays charged.
  A one-request budget transmits at most once, for every fault point tested.
  - **Limit:** a request reserved but never sent (crash before transmission) is also charged.
    This is deliberately conservative.
- **Retry:** no transmission before a persisted deadline, in any invocation, collection or
  discovery. The deadline is never shortened and is restored after loss.
  - **Limit:** if the process dies before the response is classified, the server's delay is
    unknown and the 900 s uncertain cooldown applies instead.
- **Pagination and checkpoint:** split, empty confirmation and receipt writes are atomic. One
  validator for every reader. Metadata is enforced when present.
  - **Limit:** the live API sends none, so live completeness still rests on short-page and
    no-data rules.
- **Identity and geography:** no merging by name or coordinates. Stations are counted from
  official codes only. Aliases only with archived evidence.
  - **Limit:** a single verified alias (one district, one day) exists. Every other variant costs a
    request.

## R3.8 Blockers, unverified items and external prerequisites
1. **Live behaviour NOT VERIFIED:** error envelopes, HTTP 4xx/5xx, 429, 503, application 429,
   `Retry-After`, redirects and pagination metadata were never observed live.
2. **Registry INCOMPLETE:** 2/32 district lists, 3 agency lists.
   - Agency discovery is bounded to the sample districts.
   - An agency listed for a district is not proof that data exists for it.
3. **Historical coverage UNKNOWN:**
   - 2020 availability not confirmed (one-day probe empty).
   - Windows finished less than 90 days after their period are provisional (late arrivals).
4. **Manual mode** not observed live.
5. **Legacy assets only in the Recycle Bin:**
   - `config/groundwater.json` `legacy_registry_snapshot` points into
     `E:\$RECYCLE.BIN\…\$RKM3CNG`. It is used only by an explicit
     `discover --import-legacy-registry`, which was not run.
   - Nothing was restored or copied. The preservation plan still awaits the user's decision (BLOCKED).
6. **M0 Python environment drift (checked read-only on 2026-12-02):**
   - `.venv` runs Python 3.13.14 with base `E:\classification\.python313`, the frozen copy of
     ADR-0002.
   - The installed Store package is still `3.13.3824.0`, the build that copy was taken from, so
     there is no drift today.
   - The copy does not receive Store updates; any rebuild follows ADR-0002.
   - `verify_m0` PASS. The M0 Codex re-check recorded in earlier handoffs is still outstanding.
7. **Historical M2 request authorization:** the 30 live requests were made under the original M2
   authorization while M1 was REVIEW PENDING (a recorded deviation; `MILESTONES.md`). No request
   has been authorized since.
8. Power loss and OS crash not simulated. The lock is Windows-only.
9. **External prerequisites before M3:**
   - Codex approval of M2;
   - user authorization for M3 (with `config/project.json` M3 IN PROGRESS and `--authorize-m3`);
   - an authorized full discovery;
   - a bounded 2020 probe;
   - a decision on legacy preservation.

## R3.9 Changes requiring independent review (Codex)
1. Reservation order in `WrisClient.attempt`. Can any path send without a committed reservation?
   Any path that refunds?
2. `recovery.recover_ledger` / `restore_deadlines` / `repair_splits`: correctness on the sample
   checkpoint (expected: 0 changes) and on pre-correction states.
3. The acknowledged-evidence-loss rule in `audit.verify`: is it too lenient?
4. Strict contract decisions: HTTP 200 + statusCode 200 + `[]` = UNKNOWN; HTTP 500 + no-data body =
   TRANSIENT.
5. Run-status mapping and exit codes (`RUN_EXIT`), and scope expansion to split children.
6. The alias evidence file and its validation; the late-arrival revisit strategy.
7. The updated existing tests: do the new assertions test the corrected behaviour and not
   something weaker?
8. Confirm no live request occurred: the ledger still holds 30 attempts and the raw archive 60
   files (checkpoint SHA-256 `ed1730a8…5ae7`).

---

# Revision 2 handoff (kept as history; superseded where marked)

> (Revision 2 header) Implementation handoff from Claude Code to OpenAI Codex for independent verification.
> This report covers all of M2: the collector built under the original M2 authorization,
> the 30-request live sample, and the offline remediation authorized on 2026-12-02.
> **No live request was made during the remediation.** All results below come from runs that
> actually happened. Where a claim was not tested, it says so.

## 1. Summary
- **Milestone ID:** M2 — Groundwater Collector Development
- **Responsible agent:** Claude Code
- **Role:** implementation
- **Date and time:** 2026-12-02, about 20:10 IST (UTC+05:30), i.e. 14:40 UTC
- **Resulting milestone status:** **REVIEW PENDING** (not COMPLETED; Codex must verify)
- **Readiness:** ~~READY FOR CODEX OFFLINE REVIEW~~ **[Codex: M2 FAIL — 11 defects; see Revision 3]**

### Label legend used in this report
| Label | Meaning |
|---|---|
| IMPLEMENTED | Code exists in `level1_groundwater/` |
| OFFLINE TESTED | Covered by a passing test in `level1_groundwater/tests` (157/157) |
| PREVIOUSLY LIVE TESTED | Observed in the 30-request sample (2026-12-02, 09:52–10:07 UTC), before the remediation |
| NOT VERIFIED | Not tested, or not observable without new live requests |
| BLOCKED | Needs a user decision or a new authorization |

### Authorization history
1. **2026-12-02:** M2 authorized, with up to 30 live India-WRIS requests. M1 was then REVIEW
   PENDING, a recorded deviation. The live sample used 30 of 30.
2. M2 was held by the user pending M1 approval (BLOCKED).
3. M1 became COMPLETED.
4. **2026-12-02 remediation brief.** The user lifted the hold for **offline code correction,
   offline testing and documentation only**. The remaining live budget is **zero**. The brief
   does not authorize live calls, discovery, sample continuation, collection, M3–M5, or
   rainfall/ET work. All of this is recorded in `MILESTONES.md` (M2 → History).

## 2. Structure and design (what Codex is reviewing)

| Area | Location | Label | Evidence |
|---|---|---|---|
| CLI (`status, discover, plan, sample, start, resume, verify, audit`) | `level1_groundwater/collect_groundwater.py`, `src/collector.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED | groups E, G; `README.md` commands |
| Config and path safety, M3 gate | `config/groundwater.json`, `src/config.py` | IMPLEMENTED, OFFLINE TESTED | group G |
| Request contract and classification | `src/api_contract.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED (OK and EMPTY envelopes only) | group A; `data/audit/m2/api_contract_validation.md` |
| Transport (urllib, host allow-list, error kinds, header redaction) | `src/transport.py` | IMPLEMENTED, OFFLINE TESTED | groups A, G, I |
| Retry, backoff, `Retry-After`, circuit breaker | `src/retry_policy.py`, `src/api_client.py` | IMPLEMENTED, OFFLINE TESTED; live `Retry-After` NOT VERIFIED | groups B, H, I |
| Immutable raw archive | `src/response_archive.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED | groups D, I; 60 live files |
| SQLite checkpoint (lock, transactions, transitions, recovery) | `src/checkpoint.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED (hard kill) | groups D, I; `checkpoint_integrity_report.md` |
| Window planning (half-open months, stable IDs, case-variant dedup **[superseded R3: verified aliases only]**, overlap-free re-plan) | `src/request_planner.py`, `collector._without_overlap` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED (no overlap re-plan live) | group C |
| Pagination and evidence rules | `src/pagination.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED (short-page end) | group B; `pagination_test_report.md` |
| Resume | `src/pagination.py`, `src/collector.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED (budget stop, hard kill) | groups E, H, I; `resume_test_report.md` |
| Discovery (states, districts, agencies) | `src/geography.py` | IMPLEMENTED, PREVIOUSLY LIVE TESTED (bounded: 32 states, 2 district lists, 3 agency lists) | `geographic_registry_validation.md`, `agency_registry_validation.md` |
| Observation parsing, identity, de-duplication, manual/telemetry split | `src/observations.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED (telemetry only) | group F; `data_schema_validation.md` |
| Verify, audit, coverage | `src/audit.py` | IMPLEMENTED, OFFLINE TESTED, PREVIOUSLY LIVE TESTED | groups D, I; `verify` PASS |

**Reused and modified legacy components.** See `data/audit/m2/existing_collector_reuse.md`
(revised in this remediation).
- Only `retry_policy.py` was copied from the legacy pilot (the Recycle Bin copy of
  `E:\classification model`, read in place). Its `Retry-After` cap was a defect, now removed.
- Seven designs were rewritten. Four modules were replaced because of verified defects.
- No legacy code is imported or executed at run time (group G `NoLegacyCodeTests`).

**Dependencies:** none added. Python 3.13 standard library only.

## 3. API and sample evidence (from the earlier live sample; unchanged)
- **Ledger:** 30 attempts. Ledger and archive: `data/checkpoints/groundwater_m2_sample.sqlite`,
  `data/raw/groundwater/m2_sample/` (60 files, 6,944,363 bytes).
- **Contract:** 20 items assessed in `api_contract_validation.md`.
  - VERIFIED: endpoint and method, date format and inclusivity, zero-based pages, empty-envelope
    semantics, case-insensitive district matching, no total metadata.
  - PARTIAL or NOT VERIFIED: error envelopes, manual mode, the maximum window, 2020 availability.
- **Sample results** (`sample_collection_report.md`, `pagination_test_report.md`):
  - 8 windows: 5 VERIFIED_COMPLETE (two 7-page months), 3 VERIFIED_EMPTY.
  - 13,012 records; 432 exact duplicates dropped; 0 conflicts.
  - Live resume after a budget stop and after a hard kill, with no page requested twice.

## 4. What the remediation changed

### 4.1 Retry-After (prerequisite: "honour the full delay")
- **Defect.** `compute_backoff_delay` capped `Retry-After` at `2 × max_delay_sec`, so 600 s
  became 180 s. This was inherited from legacy component C03 (the M1 finding).
- **Fix: `retry_policy.py`**
  - `parse_retry_after` accepts only RFC 9110 forms: digits only, or an HTTP-date evaluated
    against an injectable UTC clock.
  - Signed, fractional, empty and absurd (> 10 years) values are invalid. They are logged as a
    warning and ignored.
  - A past HTTP-date gives 0.
  - `compute_backoff_delay` returns `max(backoff, retry_after)`, with no cap.
- **Fix: `api_client.py`**
  - Any positive server delay is persisted **before waiting**. It goes into the checkpoint
    `meta` table as `retry_not_before_utc` and `retry_not_before_reason`, with a
    `RETRY_DEADLINE` error row. A later deadline is never replaced by an earlier one.
  - Waits up to `network.max_inline_retry_wait_sec` (120 s, validated 0–3600) are slept.
    Longer waits end the page as `deferred`.
  - The window goes to RETRY_PENDING or FAILED with the deadline in its reason. The run stops
    with `RetryDeferred`, recorded as `DEFERRED_RETRY_AFTER` (exit 3).
  - Every later attempt, discovery included, first checks the deadline:
    - remaining ≤ 0: send;
    - remaining ≤ 120 s: sleep the remainder;
    - otherwise: defer without sending and without changing any window state.
- **Bounds and evidence.**
  - Retries are bounded by `max_retries` per page within an invocation, and by
    `retry_limit_per_window` invocations (then FAILED). Tested: FAILED after 4 invocations.
  - 429 and 503 are TRANSIENT and never count toward VERIFIED_EMPTY, including during
    empty-confirmation.
- **No schema change.** SCHEMA_VERSION is still 1. The existing sample checkpoint opens
  unchanged; its `retry_not_before_utc` is null.
- **Label:** IMPLEMENTED, OFFLINE TESTED (group H, 26 tests). Live behaviour is NOT VERIFIED:
  India-WRIS never returned 429, 503 or `Retry-After` in the sample.
- **Mutation check:** with the legacy cap re-injected in memory, 2 group-H tests fail. See
  `data/audit/m2/test_execution_report.md`.

The brief asked for 12 Retry-After scenarios. Each maps to a group-H test:

| Brief scenario | Test(s) in `test_h_retry_after.py` |
|---|---|
| 600 s is never shortened to 180 s | `test_600_is_returned_exactly_and_never_capped`, `test_retry_after_600_slept_in_full_never_180` |
| 180 s | `test_180_is_returned_exactly`, `test_retry_after_180_deferred_with_default_inline_limit`, `test_retry_after_180_slept_in_full_when_inline_limit_allows` |
| 0 | `test_zero_means_no_extra_delay`, `test_retry_after_zero_retries_after_normal_backoff` |
| HTTP-date | `test_http_date_future_past_and_naive`, `test_retry_after_http_date` |
| invalid value | `test_invalid_values_are_ignored_not_guessed`, `test_invalid_retry_after_ignored_and_logged` |
| missing header | `test_missing_values`, `test_missing_retry_after_uses_bounded_backoff` |
| 429 | `test_rate_limits_are_transient_never_empty`, `test_429_never_verified_empty`, `test_429_during_empty_confirmation_prevents_verified_empty` |
| 503 | `test_503_short_retry_after_honoured_inline` |
| deadline persisted and resume blocked | `test_retry_after_600_defers_with_exact_persisted_deadline`, `test_deadline_format_is_utc_z`, `test_resume_before_deadline_sends_nothing_after_deadline_retries`, `test_short_remaining_wait_is_slept_exactly_then_sent`, `test_deadline_persisted_before_waiting_survives_interrupt` |
| repeated runs cannot bypass the deadline | `test_resume_before_deadline_sends_nothing_after_deadline_retries`, `test_deadline_blocks_discovery_too`, `test_later_deadline_is_never_replaced_by_an_earlier_one` |
| retry exhaustion is bounded | `test_retry_exhaustion_is_bounded`, `test_exhausted_retries_still_leave_deadline_for_next_invocation` |
| no real sleep, no network | Every collector test uses `FakeClock` and `FakeWris`. Sleeps are recorded, not performed |
All 26 names were checked against `def test_` lines in the file.

### 4.2 Network, filesystem and SQLite failures (prerequisite: "add the tests or correct the claim")
The readiness report claimed DNS, reset, disk-write and checkpoint-write failure tests that did
not exist. The claim is corrected in `collector_readiness_report.md` Revision 2, and the tests
now exist in group I (`test_i_failures.py`, 27 tests).

| Failure mode | Label | Notes |
|---|---|---|
| DNS failure | OFFLINE TESTED | `DNS`, retryable, counted, never empty |
| Connection refused | OFFLINE TESTED | new kind `CONNECTION_REFUSED` |
| Connection reset / remote disconnect | OFFLINE TESTED | |
| Connection lost during read | OFFLINE TESTED; **defect fixed** | `IncompleteRead` used to escape uncounted, and the run was marked COMPLETED. It is now `INCOMPLETE_READ` |
| Connect and read timeout | OFFLINE TESTED | |
| TLS error, protocol error | OFFLINE TESTED | `PROTOCOL` kind for other `HTTPException` |
| Rate limit (429/503) | OFFLINE TESTED | group H |
| Repeated failures | OFFLINE TESTED | circuit breaker after 6; bounded per window |
| Invalid data (bad JSON, schema, error envelope) | OFFLINE TESTED | never VERIFIED_EMPTY |
| Unexpected transport exception | OFFLINE TESTED; **defect fixed** | now counted as `TRANSPORT_EXCEPTION` |
| Permission denied on write | OFFLINE TESTED | FATAL_LOCAL_ERROR, page kept, DISK_WRITE error row, resume fetches only missing pages |
| Disk full / interrupted write | OFFLINE TESTED (injected `OSError(ENOSPC)` after a partial write) | no final or temp file left |
| Failure before rename/link | OFFLINE TESTED | |
| Metadata write fails after the body | OFFLINE TESTED; **defect fixed** | the body is referenced and checksummed (`ARCHIVE_WRITE_FAILED`) |
| Missing, corrupted, checksum-mismatched, truncated archive file | OFFLINE TESTED | groups D, I; only that page is re-fetched; the bad file is kept |
| SQLite locked (start, mid-run) | OFFLINE TESTED; **defect fixed** | a raw `sqlite3` error used to escape. Now FATAL_LOCAL_ERROR or CLI exit 1, with a resumable state |
| Failed checkpoint update | OFFLINE TESTED | no false completion |
| Failed ledger write after send | OFFLINE TESTED; **defect fixed** | ledger reconciliation (`UNRECORDED`, counted) |
| Interrupted transaction / rollback | OFFLINE TESTED | |
| Stale IN_PROGRESS / RUNNING | OFFLINE TESTED, PREVIOUSLY LIVE TESTED (hard kill) | |
| Duplicate insert | OFFLINE TESTED | refused, whole transaction rolled back |
| Power loss or OS crash during commit or `os.link` | **NOT VERIFIED** | not simulated; the claim is not made |
| Real disk exhaustion | **NOT VERIFIED** | faults are injected at the Python I/O boundary |

### 4.3 Other defects found and fixed during the remediation
1. An unexpected exception in a run was recorded as COMPLETED. It is now `ERROR`, logged, and
   re-raised.
2. Run closing and recovery in `finally` failed on a locked database. Both are now guarded, and
   the next writer start recovers.
3. Re-planning with a later end date (or on a later day for the current month) created
   overlapping windows. `plan` now plans only uncovered days (`windows_overlap_adjusted`;
   group C, +4 tests).
4. `page_count` on retryable stops ignored pages received in the failing run.
5. Busy timeout made a class constant: `Checkpoint.BUSY_TIMEOUT_SEC` = 30 s.
6. Config validation for `max_inline_retry_wait_sec`, `max_retries` and `retry_limit_per_window`.
7. A `NullHandler` on the `groundwater` logger, so library use does not print to stderr.

### 4.4 Verification-script decisions (prerequisite: "record an ADR")
`docs/decisions/ADR-0004-m2-verification-script-changes.md` records the two M2-time changes and
accepts both:
- the `verify_m0` M2 sample-data allowance (narrow, and tested by
  `test_m2_sample_areas_allowed_only_after_m2_started`);
- the `verify_m1` later-milestone check following `current_milestone`.

It proposes optional hardening, which was not applied.

### 4.5 Legacy collector preservation plan (prerequisite in the brief; nothing copied)
`data/audit/m2/legacy_asset_preservation_plan.md`, status PROPOSED.
- **Inventory** of the Recycle Bin copy: 1,369 files, 64,859,259 bytes, with a tree digest and
  subset digests.
- **Options:**
  - A: full copy (about 62 MiB; recommended);
  - B: code and documents only (1,265 files);
  - C: no copy.
- **Proposed destination:** `data/legacy_reference/classification_model_RKM3CNG/`.
- **Decision:** the user's. **BLOCKED** pending that decision.
- M2 has no runtime dependency on these assets.

## 5. Files created (this remediation)
| Path | Purpose |
|---|---|
| `level1_groundwater/tests/test_h_retry_after.py` | Group H: Retry-After and deadline (26) |
| `level1_groundwater/tests/test_i_failures.py` | Group I: network, filesystem, SQLite failures (27) |
| `docs/decisions/ADR-0004-m2-verification-script-changes.md` | ADR for the verify_m0 and verify_m1 changes |
| `data/audit/m2/legacy_asset_preservation_plan.md` | Preservation plan (no copy) |
| `data/audit/m2/test_execution_report.md` | Commands, counts, exit codes, mutation check, evidence digests |
| `docs/handoffs/M2_implementation_report.md` | This handoff |

## 6. Files modified (this remediation)
| Path | Change |
|---|---|
| `level1_groundwater/src/retry_policy.py` | RFC 9110 parsing, cap removed, deadline helpers |
| `level1_groundwater/src/api_client.py` | Persisted deadline, `RetryDeferred`, inline limit, transport-exception counting, partial-archive info |
| `level1_groundwater/src/pagination.py` | Deferral handling without state change; `_transient`; correct `page_count` |
| `level1_groundwater/src/collector.py` | Deferral, local-error and unexpected-error statuses; guarded `finally`; ledger reconciliation; overlap-free planning; deadline in `status` |
| `level1_groundwater/src/transport.py` | `INCOMPLETE_READ`, `CONNECTION_REFUSED`, `PROTOCOL`; `HTTPException` caught |
| `level1_groundwater/src/response_archive.py` | `ArchiveWriteError.partial` |
| `level1_groundwater/src/audit.py` | `verify` checksums bodies of ARCHIVE_WRITE_FAILED attempts |
| `level1_groundwater/src/config.py` | Validation of retry settings |
| `level1_groundwater/src/checkpoint.py` | `BUSY_TIMEOUT_SEC` |
| `level1_groundwater/src/__init__.py` | Code version `0.1.1 (M2 remediation)`; `NullHandler` |
| `level1_groundwater/collect_groundwater.py` | `sqlite3.Error` gives a message and exit 1 |
| `level1_groundwater/tests/fakes.py`, `tests/helpers.py` | `FakeClock`; clock injection |
| `level1_groundwater/tests/test_c_planning.py` | +4 re-plan overlap tests |
| `level1_groundwater/README.md` | Exit codes and run statuses, Retry-After, reconciliation, test groups, limitations |
| `config/groundwater.json` | `network.max_inline_retry_wait_sec: 120.0` |
| `config/project.json` | M2 status (now REVIEW PENDING) |
| `MILESTONES.md` | M2 history, status REVIEW PENDING, blockers |
| `data/audit/m2/existing_collector_reuse.md` | `retry_policy` reclassified; revision section |
| `data/audit/m2/api_contract_validation.md` | Retry-After revision note; "not established" list |
| `data/audit/m2/collector_readiness_report.md` | Revision 2: false claims corrected (criteria 15, 22), counts updated, new readiness decision |
| `data/audit/m2/checkpoint_integrity_report.md` | Revision section: defects and group I tests |
| `data/audit/m2/resume_test_report.md` | Revision section: deadline resume, reconciliation |
| `data/audit/m2/pagination_test_report.md` | Revision section |

**Not modified:**
- the sample checkpoint, the raw archive, the processed sample outputs, `data/audit/m2/sample_run/`
  (digests identical before and after);
- the M1 evidence and reports;
- `tools/verify_m0.py`, `tools/verify_m1.py`;
- any legacy or Recycle Bin path.

No file was removed.

## 7. Commands executed (final run) and results
```text
.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t .   -> exit 0, Ran 157 tests, OK
.venv\Scripts\python.exe -m unittest discover -s tools/tests -t .                -> exit 0, Ran 63 tests, OK
.venv\Scripts\python.exe tools\verify_m0.py                                      -> exit 0, RESULT: PASS
.venv\Scripts\python.exe tools\verify_m1.py                                      -> exit 0, RESULT: PASS (M1=COMPLETED current=M2)
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify        -> exit 0, PASS, 30 attempts, 20 valid receipts, 0 issues
(scratch) mutation check, legacy cap re-injected in memory                        -> group H: 2 failures, as intended
(scratch) evidence tree digests before vs after                                   -> identical content
```

## 8. Tests performed and actual results
| Test / check | Result | Notes |
|---|---|---|
| Collector suite (A–I) | PASS 157/157, 0 skipped | A 15, B 13, C 15, D 15, E 9, F 14, G 23, H 26, I 27 |
| Tools suite | PASS 63/63, 0 skipped | |
| verify_m0 | PASS | |
| verify_m1 | PASS | `--full` not re-run (no legacy access in this remediation) |
| Sample checkpoint verify (read-only) | PASS | |
| Live tests | **NOT RUN** | not authorized; budget zero |

## 9. Blockers and remaining problems
1. **Live behaviour NOT VERIFIED:** India-WRIS error envelopes, HTTP 4xx/5xx, 429, 503 and
   `Retry-After` were never observed. All handling is offline-tested only.
2. **Geographic registry INCOMPLETE:** 2 of 32 state district lists, 3 agency lists. Full
   discovery is about 800 master requests and needs new authorization.
3. **2020 availability UNKNOWN:** a one-day probe was empty, while the legacy inventory shows
   2020 records.
4. **Manual mode not observed live:** parsing is tested offline only.
5. **Legacy assets exist only in the Recycle Bin.** Preservation awaits the user's decision
   (BLOCKED). `legacy_registry_snapshot` remains UNRESOLVED.
6. **Open-ended (current-month) windows:** M3 needs a defined procedure for re-collecting the
   final, still-growing month. Planning is now overlap-free, but a VERIFIED_COMPLETE open-ended
   window is not re-opened automatically.
7. Power loss and OS crash were not simulated, and the lock is Windows-only (`msvcrt`).
8. An attempt whose archive write failed stays an open `verify` issue by design, until an operator
   reviews it.
9. The M0 Codex re-check recorded in earlier handoffs is still outstanding.
10. Any live request needs new, explicit user authorization. The current live budget is zero.

## 10. Prerequisites before M3
- M2 independently verified by Codex and set COMPLETED.
- User authorization for M3, with M3 set to IN PROGRESS in `config/project.json`. The CLI also
  requires `--authorize-m3`.
- An authorized and reviewed full discovery, so the registry is no longer INCOMPLETE.
- A decision on the legacy asset preservation plan.
- A bounded 2020 window early in M3, and monitoring of the `errors` table for the first live
  error, 429 or `Retry-After`.

## 11. Future commands (for reference only; none are authorized now)
```powershell
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py status
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify
# M3 only, after authorization:
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py discover --profile collection --authorize-m3 --max-requests <N>
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --profile collection --authorize-m3 --start 2020-01-01
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py start --profile collection --authorize-m3 --max-requests <N>
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py resume --profile collection --authorize-m3 --max-requests <N>
```
Check the exact flags with `--help` before use.

## 12. Changes requiring independent review (Codex)
1. `retry_policy.py`, `api_client.py`, `pagination.py`:
   - the deadline is never shortened;
   - persistence happens before any wait;
   - deferral leaves window state unchanged;
   - discovery is blocked by the deadline;
   - retries are bounded.
2. **[Removed in R3; replaced by `recovery.recover_ledger` and reserve-first accounting]** `collector.reconcile_unrecorded_attempts`: does it count correctly and never create receipts?
   Is it safe on the existing sample checkpoint (0 rows reconciled expected)?
3. `collector._without_overlap`: is coverage correct, and does it never drop days that are not
   planned?
4. `cmd_collect` error mapping and the guarded `finally`.
5. Group H and I tests:
   - do they test what they claim?
   - re-run the mutation check by replacing `compute_backoff_delay` with
     `max(backoff, min(ra, 2 × max_delay_sec))`.
6. Report revisions: is every claim traceable, and are the superseded claims marked rather than
   deleted?
7. ADR-0004 decisions.
8. Confirm no live request occurred: the ledger still holds 30 attempts, and the raw archive is
   still 60 files.
