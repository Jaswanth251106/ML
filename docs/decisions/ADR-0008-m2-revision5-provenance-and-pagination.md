# ADR-0008 — M2 Revision 5: corroborated evidence provenance and persistent pagination constraints

- **Status:** Accepted by the implementing agent (Claude Code); subject to independent Codex verification.
- **Date:** 2026-12-02.
- **Numbering note:** the user's Revision 5 brief asked for
  `ADR-0007-m2-revision5-provenance-and-pagination.md`. While this revision was in progress, a separate
  Claude Code session doing the user-authorized M3 offline planning created
  `docs/decisions/ADR-0007-m3-offline-planning.md`. To avoid two records with one number, this record is
  ADR-0008. Nothing in ADR-0007 was changed.
- **Context:** `docs/milestone_reports/M2_verification_report.md`, "Revision 4 independent
  re-verification" (Codex: **M2 FAIL — CORRECTIONS REQUIRED**). Two HIGH findings remained. This ADR
  extends ADR-0006; where the two differ, this ADR applies.
- **Scope:** offline corrections and tests only. No live request (the remaining budget is zero). No
  schema change: `SCHEMA_VERSION` stays 1, and the M2 sample checkpoint is read without migration.

## 1. Defect reproductions (before any fix, on the unchanged Revision 4 code)
A scratch reproduction used only existing APIs, temporary checkpoints and the fake transport. It
reproduced both findings exactly:

| Finding | Steps | Result on Revision 4 |
|---|---|---|
| Version downgrade | VERIFIED_EMPTY receipt written by 0.2.1 → confirmation list removed → `verify` | FAIL (correct) |
| | → only `runs.code_version` of the receipt's run set to `level1_groundwater 0.1.0 (M2)` | `verify` **PASS**, `audit` **PASS**, deep resume **0 broken** (defect) |
| Lost record count | page 0 advertised `totalPages=2`, `totalRecords=20` (5 records) → REVIEW_REQUIRED | correct |
| | → receipt invalidated, requeue, re-fetch of 10 + 1 records without metadata | **VERIFIED_COMPLETE with 11 records**, `verify` **PASS**, `audit` **PASS** (defect) |

## 2. Root causes
1. **Version downgrade.** `evidence.written_by_legacy_code` chose the validation rules from
   `runs.code_version` alone: one mutable SQLite field that nothing corroborated. The archived sidecar
   of the same attempt, whose bytes the ledger checksums, still named writer 0.2.1, but it was never
   compared.
2. **Lost record count.** `evidence.advertised_floor` turned every archived advertisement into a
   *page* floor (`max(totalPages, ceil(total / size))`) and discarded the record total. Two pages
   satisfied the floor whatever they held. Both the executor and the validator used the floor, so
   both accepted 11 of 20 records.

The common cause: a decision about whether evidence is sufficient rested on derived or mutable
metadata instead of on what the immutable archive independently states.

## 3. Evidence trust boundaries

| Evidence | Mutable? | Trusted for |
|---|---|---|
| Archived response bodies (`*.body`) | Immutable once written (hard-link write, never overwritten). The ledger holds their SHA-256 | Source content and every pagination advertisement. Authoritative once the checksum matches |
| Archived sidecars (`*.meta.json`) | Immutable once written. The ledger holds their SHA-256 | Writer identity (`collector_version`), archive format, attempt identity, window, page |
| Ledger `attempts` | Mutable SQLite | Links to the archive; `parser_version` as one provenance marker. Never sufficient alone |
| `runs.code_version` | Mutable SQLite | One provenance marker. Never selects rules alone |
| Receipts (`pages`) | Mutable, derived | Which attempt supports which page. Their `pagination_meta_json` is a cache of the body (ADR-0006 D2) |

**Residual trust assumption.** The archive is protected by checksums held in the same writable
checkpoint, not by signatures. Someone who rewrites a sidecar *and* updates its checksum in the
ledger (and every other marker consistently) can forge provenance. That is outside the threat model
of an offline local collector. Even then, the legacy path checks the ledger's archived page-0 no-data
attempts in full (identity, checksums, strict re-parse, metadata, independence). §8 records this
limitation.

## 4. D1 — Historical compatibility: corroborated provenance (`evidence.attempt_provenance`)
Each attempt's writer generation (LEGACY = `level1_groundwater 0.1.x`, MODERN = 0.2 and later) is
determined from four independent markers:

| Marker | Where | Legacy value (M2 sample) | Modern value |
|---|---|---|---|
| Run version | `runs.code_version` of the attempt's run | `level1_groundwater 0.1.0 (M2)` | `level1_groundwater 0.2.x (...)` |
| Parser version | `attempts.parser_version` | `gw-parser-1` | `gw-parser-2` |
| Writer version | Sidecar `collector_version`, read only after its checksum matches the ledger | `level1_groundwater 0.1.0 (M2)` | `level1_groundwater 0.2.x (...)` |
| Archive format | Sidecar `archive_format` | `aquaviz-gw-raw-1` | `aquaviz-gw-raw-2` |

Rules (fail closed):
1. **Two known markers that disagree** are a `PROVENANCE_CONFLICT`.
2. **A run version not equal to the sidecar's writer version** is a `PROVENANCE_CONFLICT`, even
   within one generation (for example 0.2.1 relabelled 0.2.0).
3. **A legacy run recorded after a modern run** is a `PROVENANCE_CONFLICT`: collector code is never
   downgraded within a checkpoint.
4. **Any missing or unrecognised marker** (no sidecar, unreadable sidecar, `collector_version` or
   `archive_format` absent, NULL run version, a bare or foreign version string) is
   `PROVENANCE_UNKNOWN`. It is never treated as legacy.
5. **Legacy needs all four markers present and agreeing** on 0.1.x.
6. **Rows rebuilt from an unrecorded sidecar** (`UNRECORDED`) have no writer run. Their run and
   parser markers are not compared. Only the sidecar can then name the writer, and it must be
   recognised.

Where the rules apply:
- **Every receipt** (`receipt_problem`): a ledger-only check in the structural resume check, and a
  full check with the sidecar in deep checks. This covers verify, audit/export, resume and the
  executor's reuse of receipts.
- **The legacy evidence form** (`_empty_issues`): a VERIFIED_EMPTY receipt without a confirmation list
  is accepted only when its own attempt *and every ledger page-0 no-data attempt it relies on* is
  corroborated LEGACY. A modern receipt missing its list never reaches the legacy path.
- **Every listed confirmation**: its provenance must be sound.
- **Every attempt in `verify`**: conflicts and unknowns are verification issues. `verify` reports
  `evidence_provenance` (`by_era`, `conflicts`).

No filename, attempt UID or hash of the sample is hard-coded. The genuine sample passes because its
30 sidecars, 30 ledger rows and 16 runs all say 0.1.0.

## 5. D2 — Persistent pagination constraints (`evidence.advertised_constraints`)
`AdvertisedConstraints` is rebuilt from every archived, checksum-verified OK/EMPTY response of a
window. For each response that advertised `totalPages` or a record total (`totalElements`,
`totalRecords`, `total`, `totalCount`), it keeps:
- the attempt UID;
- the page index;
- the body SHA-256;
- the request time;
- the advertised values.

Because the source is the archive, removing, editing, corrupting or invalidating a receipt, a
requeue, a restart and a re-fetch without metadata cannot erase a constraint.

Rules:
- **Conflict** (`PAGINATION_ADVERTISED_CONFLICT`):
  - archived responses advertised two different `totalPages` values;
  - or two different record totals;
  - or a `totalPages` inconsistent with a record total at the window's page size.
  No value is chosen (not the maximum, not the latest). Both versions stay archived and the window
  needs an evidence-based resolution.
- **Pages** (`PAGINATION_PREVIOUSLY_ADVERTISED`): the evidenced data pages must **equal** the
  advertised page count (or `ceil(total / size)` when only a total was advertised). Revision 4's
  floor accepted more pages.
- **Records** (`PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED`): the evidenced records must **equal** the
  advertised total. A shortfall and an excess are both reported. Enough pages never substitute for
  records.
- **Empty windows**: VERIFIED_EMPTY must satisfy the same constraints with 0 pages and 0 records.

## 6. D3 — Recovery behaviour
- **Executor start:** the constraints are rebuilt from the archive before any request. If the
  archive already contradicts itself, the window goes to REVIEW_REQUIRED and no request is spent.
- **Each new response:** after the in-run `PaginationState` checks (which keep their categories), the
  response is added to the constraints. A contradiction with an earlier archived response stops the
  window before the next request.
- **End of pagination:** both `PaginationState.end_problem` and the archive constraints must be
  satisfied before VERIFIED_COMPLETE or VERIFIED_EMPTY.
- **No double counting:** only the current VALID receipts count toward pages and records.
  Invalidated receipts still contribute constraints, never records. Repeated bodies and repeated page
  signatures are still detected per execution.
- **No split away from a requirement:** a window with any non-zero advertised total is not split
  (repeated page, cross-page duplicates, page limit). It goes to REVIEW_REQUIRED
  (`SPLIT_BLOCKED_BY_ADVERTISED_TOTALS`), because child windows cannot inherit the parent's total.
  `verify` also flags a SPLIT window with archived totals (`SPLIT_DISCARDS_ADVERTISED_TOTALS`).
- **Shared rules:** verify, audit/export (`normalise_profile` uses `window_issues`), deep resume
  (`revalidate_windows`) and the executor use the same functions, so the same archive gives the same
  answer. `verify` reports `pagination_constraints` per window, with their source attempts.

## 7. Consequences
- **The M2 sample is unchanged and verifies PASS.** It has 30 attempts, all corroborated LEGACY, no
  conflicts and no pagination constraints. Recount: 13,444 / 13,012. Its checkpoint SHA-256
  `ed1730a8…5ae7` was unchanged before and after all checks.
- **`CODE_VERSION` is now `level1_groundwater 0.2.2`.** Later runs on a 0.2.1 checkpoint are
  consistent history: each attempt is compared with its own run.
- **Live behaviour is unchanged.** India-WRIS sends no pagination metadata, so the constraint checks
  are inert live. Provenance checks apply to every attempt.
- **Interpretation for "Verification FAIL" (brief §4A).** A window that the collector correctly holds
  in REVIEW_REQUIRED is consistent evidence: `verify` reports it through the run status and exit
  codes, and `audit` exports no observation from it. What must never verify is the *claim* the
  defective code made (VERIFIED_COMPLETE with 11 of 20 records). That claim now fails verify, audit
  (export refused) and deep resume. Changing `verify` to FAIL whenever any window is under review
  would alter an existing, tested contract, and was not done.

## 8. Remaining limitations
1. **Checksum-protected, not signed.** See §3: a consistent rewrite of sidecars and ledger checksums
   can forge provenance.
2. **No resolution path for a changed source.** A source that changes between requests leaves the
   window in REVIEW_REQUIRED. No resolution mechanism exists: the design of an explicit,
   evidence-based resolution (for example an operator record citing a later complete collection) is
   a user decision for a later revision.
3. **Damaged archived bodies contribute no constraint.** The damage itself fails `verify` until it is
   acknowledged. Once acknowledged as a loss, anything that response advertised is no longer known.
   Under the live contract, which has no metadata, this has no practical effect.
4. **Splitting is blocked when totals were advertised.** Such a window needs review instead of
   automatic splitting.
5. **Pagination metadata has never been observed live.** These rules are tested offline only.

## 9. Regression coverage
- **New group R:** `level1_groundwater/tests/test_r_provenance_and_constraints.py`, 47 tests. It
  covers:
  - the exact downgrade reproduction (verify, audit/export, structural and deep resume, restarts);
  - legacy-form fixtures carrying every 0.1.0 marker;
  - run/sidecar, parser, format, ordering and same-generation conflicts;
  - missing and ambiguous markers;
  - confirmation tampering after a downgrade;
  - a copy of the genuine 30-request sample (PASS, 13,444/13,012, 0 constraints, deep resume
    0 broken and 0 requests; relabelled sidecar or parser FAILs);
  - the exact 20 → 10 + 1 reproduction and its 10 + 10 control;
  - removed metadata, removed row, corrupted receipt, restart after the first page, partial
    collection then resume;
  - contradictory totals and pages, source shrinking and growing, more records or more pages than
    advertised, missing page, an empty re-fetch;
  - a repeated body (no split), duplicate page evidence, and constraints rebuilt from the archive
    alone.
- **Existing tests updated:** three tests had relabelled a modern fixture as legacy through
  `runs.code_version` alone, which Codex asked to replace. They now assert that this relabel FAILs,
  and use the full historical form (`tests/helpers.make_legacy`) for the PASS case:
  - `test_m_contract_empty.py::test_pre_correction_evidence_form_is_checked_as_strictly`;
  - `test_p_evidence_integrity.py::FalseEmptyTests::test_legacy_form_confirmations_get_the_same_metadata_check`;
  - `test_p_evidence_integrity.py::EmptyConfirmationEvidenceTests::test_genuine_legacy_receipt_still_verifies_and_is_still_checked`.
- **Mutation check:** recorded in `data/audit/m2/test_execution_report.md` (Revision 5).
