# ADR-0005: Design of the M2 correction after Codex "M2 FAIL — CORRECTIONS REQUIRED"

- **Status:** Accepted by the implementer. Codex verification pending.
- **Date:** 2026-12-02 (correction work 14:45–16:00 UTC).
- **Deciders:** Claude Code (implementation). Authorization: the user's "M2 critical correction
  and final implementation" brief. It allows offline corrections and tests only, with zero
  remaining live requests.
- **Input:** Codex's verdict reached the implementer only through the user's brief, which describes
  the 11 defects. The Codex verification report itself is not in the workspace
  (`docs/milestone_reports/` holds no M2 verification report). Every "Codex found" statement
  below paraphrases the brief.

## Context
Codex found that several M2 guarantees held only in the happy path. A crash between two
writes could leave inconsistent state, or a lenient rule accepted evidence it should have
rejected. The collector is not rebuilt. Each decision below closes one class of defects with
the smallest change that makes the guarantee hold under interruption.

## Decisions

### D1. Reserve before send (defect 1)
The attempts table doubles as the reservation ledger, so `SCHEMA_VERSION` stays 1 and the existing
sample checkpoint stays readable without migration.
- `Checkpoint.reserve_attempt(limit, ...)` counts the ledger and inserts a `RESERVED` row in one
  `BEGIN IMMEDIATE` transaction, and raises at the limit.
- Only after it commits does the client send.
- `finalize_attempt` updates that row, and only while it is still `RESERVED`.
- The budget is `COUNT(*)` of the ledger, so reservations, uncertain attempts and recovered
  attempts all count. Nothing is refunded automatically.
- The destination check (scheme, host, port, credentials) runs before the reservation: a refused
  URL costs nothing and sends nothing.

*Rejected:* a separate reservations table, which would need a schema migration of the sample
checkpoint. Also rejected: refunding attempts that "probably" never left, which cannot be proven
after a crash.

### D2. Recovery from the ledger at every writer start (defects 1, 2, 3)
`recovery.py` runs before any request in `sample`, `start`, `resume` and `discover`.
- A `RESERVED` attempt with a matching archived sidecar becomes `RECOVERED_<kind>`, and its
  `Retry-After` is re-applied from the archived headers relative to `received_utc`.
- A `RESERVED` attempt without a sidecar becomes `UNCERTAIN`. It stays charged, and a cooldown
  (`network.uncertain_attempt_cooldown_sec`, default 900 s) starts at its reservation time.
- Sidecars with no ledger row (pre-correction code only) are added as `UNRECORDED`.
- `restore_deadlines` recomputes the retry deadline from every retryable attempt that carried
  `Retry-After`. It only ever extends the stored deadline, so a lost `meta` row cannot shorten a wait.
- `repair_splits` gives a stranded `SPLIT` parent its missing children. It computes them
  deterministically, so the window IDs are identical. Parents whose children cannot tile the
  parent range go to `REVIEW_REQUIRED`.

### D3. Retry-After is committed before archival (defect 2)
For a retryable response, the deadline is committed in its own transaction right after
classification, before the archive write. If that commit fails, the response is still archived,
and recovery re-applies the deadline from it.
- Numeric values have no upper bound.
- A value that cannot be represented (timedelta or datetime overflow) sets
  `retry_operator_review`. No request is sent until an operator runs
  `resume --clear-retry-block`; the clearing is recorded so the restorer does not re-block.
- Waits longer than `max_inline_retry_wait_sec` are deferred, never slept.

### D4. Split is one transaction (defect 3)
The parent `SPLIT` status, both children and their parent links are inserted in one transaction.
`select_windows` and `runnable_windows` expand selected window IDs to their split descendants, so
`--window-ids` runs continue through the children, and run status covers them.

### D5. Pagination metadata is authoritative when present (defect 4)
`evidence.PaginationState` records every page's index, size, element count, `totalPages` and
totals, and never replaces an earlier value. The executor and the validator use the same class.
- A short page while more pages are advertised, a missing or out-of-order page, contradictory
  totals, or data beyond `totalPages` all send the window to `REVIEW_REQUIRED`.
- A repeated page or response body causes a split.
- The live API sends no pagination metadata (M2 evidence), so for live data these checks are inert
  and the short-page / no-data rules apply.

### D6. One strict response contract (defect 5)
`api_contract.classify` is used by collection, by `evidence.receipt_problem` (verify, resume,
revalidation) and by export. It applies:
- strict UTF-8 and JSON, with no BOM, no `NaN`/`Infinity` and no duplicate keys;
- an exact envelope `{statusCode, message, data}` plus integer pagination fields;
- application 429/503 (inside HTTP 200) classified as `TRANSIENT`;
- `UNKNOWN` (review) for any other envelope.

The documented no-data envelope is `statusCode 500` with the no-data message and `data == []`,
inside HTTP 200, as seen live. With HTTP 500 the same body is a transient server error.

### D7. Empty windows are confirmed atomically (defect 6)
The page-0 no-data receipt and `VERIFIED_EMPTY` are written in one transaction. The receipt's
`pagination_meta_json.empty_confirmations` lists every confirmation attempt UID with its body
checksum. A page-0 no-data receipt found on a window that is not `VERIFIED_EMPTY` is invalidated
and confirmation starts again; it is never read as end-of-pagination.

The pre-correction form, used by the M2 sample, has no confirmation list. It is validated through
the ledger's page-0 `EMPTY` attempts with the same checks: count, receipt membership, body
checksum, strict re-parse, identical envelopes. [Superseded by ADR-0006 D1 and D3: listed
checksums are compared with the ledger, metadata is checked, and the legacy form is accepted only
for receipts written by 0.1.x code.]

### D8. One evidence validator (defect 7)
`evidence.window_issues` judges a window's evidence against its status. It serves `verify` (deep),
every `resume` (structural), `resume --revalidate` (deep), the executor before reusing a receipt,
and export, which refuses to export from any failing window.

A damaged archive file stays a `verify` FAIL until two conditions hold:
- the damage was recorded against that exact attempt (an `ARCHIVE_*` error written when its
  receipt was invalidated);
- no valid receipt relies on that attempt any more.

It is then reported as an *acknowledged evidence loss* (a warning plus
`acknowledged_evidence_losses`): visible permanently, but no longer blocking. Without this rule a
single lost file would make PASS unreachable even after the page was re-fetched.

### D9. Run status reflects the work left (defect 8)
A run that finishes its loop ends `COMPLETED` only when nothing in its scope is pending, failed,
under review or blocked. Otherwise it ends `PENDING_WORK_REMAINS` or `FAILED_WORK_REMAINS`.

CLI exit codes: 0 completed; 1 error, verify FAIL or refused export; 2 refused by a safety
control; 3 resumable work remains; 4 operator work remains. `verify` derives PASS/FAIL from its
issue list last, so an `IN_PROGRESS` window or a `RUNNING` run fails verification. `audit` runs
`verify` first and writes nothing derived when it fails.

### D10. Identity without a station code is unresolved (defect 9)
Fingerprints are type-aware (`null` ≠ `""` ≠ `0`, and `5` ≠ `"5"`). A record without an official
station code gets `UNRESOLVED_NO_STATION_CODE` and a key from its whole record, so only identical
source records share a key. It is never merged by name or coordinates and never counted as a
station. Coverage counts stations from official codes only and reports unresolved observations in
their own column.

### D11. Aliases need evidence (defect 10)
Request aliases live in `config/groundwater_request_aliases.json`, referenced from
`geography.request_alias_file`. They are kept out of `groundwater.json` because that config must
name no state (existing test `test_shipped_config_has_no_state_hardcoding_or_credentials`).
- Each entry records state, agency, variants, canonical name, status (VERIFIED / UNVERIFIED /
  REJECTED), evidence attempt UIDs (at least 2 for VERIFIED) and scope.
- Only VERIFIED entries suppress a request, and only for exactly that state and agency spelling.
- The single shipped entry is Tamil Nadu / CGWB / COIMBATORE ≡ Coimbatore. Sample attempts #19 and
  #20 returned byte-identical bodies.
- All other case or whitespace variants are requested separately and reported. Different
  district IDs and different agencies are never merged. [Superseded by ADR-0006 D4: surrounding
  whitespace was trimmed before this rule applied. Padded spellings are now reported unresolved.]

Late arrivals: windows completed less than `collection.late_arrival_revisit_days` (default 90)
after their last day, and all open-ended windows, are listed as provisional by `status` and
`audit`. They are not re-requested automatically.

### D12. Redirects are denied by default (defect 11)
The opener has a redirect handler that refuses every redirect. A 3xx response is returned,
archived, charged as the single attempt it was, classified `REDIRECT`, sends the window to
`REVIEW_REQUIRED` and stops the run. urllib can no longer send an unchecked, uncharged second
request.

## Consequences
- The existing sample checkpoint verifies PASS under the corrected code without modification. Its
  13,444 / 432 / 13,012 counts reproduce in memory.
- An interrupted transmission now delays a resume by up to 900 s (the uncertain-attempt cooldown).
- A pre-correction checkpoint holding a page-0 no-data receipt on a non-empty window is
  re-confirmed with two new requests, which are charged.
- The changes are covered by 91 new tests (groups J–O). A 13-mutation check passed: each fix,
  reverted in place, is caught by its tests.
