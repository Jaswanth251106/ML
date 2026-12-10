# ADR-0006 — M2 Revision 4: evidence-integrity corrections

- **Status:** Accepted by the implementing agent (Claude Code); subject to independent Codex verification.
- **Date:** 2026-12-02
- **Context:** `docs/milestone_reports/M2_verification_report.md` (Codex, M2 FAIL — CORRECTIONS
  REQUIRED). Fault injections against Revision 3 found three HIGH evidence-validation defects
  (Codex items 4, 5 and 7) and one MEDIUM geographic-alias defect (item 10). Codex items 1, 2, 3, 6,
  8, 9 and 11 passed. This ADR extends ADR-0005; where the two differ, this ADR applies.
- **Scope:** offline corrections and tests only. No live request (the remaining budget is zero).

## D1. A no-data envelope must not contradict itself
A page-0 no-data envelope (`statusCode 500`, the documented message, `data == []`) is accepted
only when its own pagination metadata is absent or consistent with "no records":
- `totalPages` 0;
- every total 0;
- page index 0;
- `numberOfElements`/`count` 0;
- `size` equal to the requested size.

`evidence.empty_page0_problem` runs this check. It uses the same `PaginationState` rules as data
pages and applies them at three points:
- in the executor, for the first response and for each confirmation, before any further request
  is spent;
- in the validator, for the receipt's stored metadata and for every confirmation's archived body;
- for listed and legacy-form confirmations alike.

A contradiction sends the window to `REVIEW_REQUIRED` (`EMPTY_METADATA_CONFLICT`). It is never
`VERIFIED_EMPTY`.

## D2. Pagination requirements come from the immutable archive
- **The receipt must match its body.** A receipt's `pagination_meta_json` is derived data. The
  validator compares its pagination fields with `api_contract.total_metadata` of the archived body
  (`PAGINATION_META_MISMATCH`). Completeness checks in `verify`, `audit` and resume use the
  metadata re-read from the bodies whenever the body verifies.
- **The executor reads metadata from the body.** It never reads a reused page's metadata from the
  receipt.
- **A mismatched receipt is repaired, not re-fetched.** Its metadata is rebuilt from the body,
  because every other receipt check has already passed, so the body is intact and authoritative.
  The repair is logged as `RECEIPT_META_REPAIRED`. This costs no request and cannot erase a
  requirement.
- **Advertised page floor.** The most pages any archived, checksum-verified OK/EMPTY response of a
  window ever advertised (`totalPages`, or `ceil(total / size)`) is a floor
  (`evidence.advertised_floor`). Pagination must reach it before `VERIFIED_COMPLETE` or
  `VERIFIED_EMPTY` (`PAGINATION_PREVIOUSLY_ADVERTISED`). This keeps a stated requirement across
  requeue, resume, receipt invalidation and a re-fetch whose response omits metadata.
  - Trade-off: if the source genuinely shrinks between requests, the window goes to review instead
    of completing. Review is the safe outcome.

## D3. Every listed empty confirmation is checked against the ledger and the archive
`evidence.confirmation_form` distinguishes three forms:

| Form | Meaning |
|---|---|
| LISTED | Each entry is exactly `{attempt_uid, body_sha256}`: a non-empty string and a lowercase 64-hex digest. |
| LEGACY | Valid JSON object without the key. |
| MALFORMED | Anything else: unparseable, not a list, wrong entry shape. Never treated as legacy. |

Each confirmation is checked for:
- existence in the ledger;
- the same window, page 0, a `data` kind and `EMPTY` classification;
- an archived body;
- recorded checksum equal to the ledger checksum (checked structurally on every resume, without
  reading files);
- with deep checks:
  - body and sidecar checksums;
  - sidecar identity (uid, checksum, window, page);
  - strict re-parse as the no-data envelope;
  - D1 metadata.

Across all confirmations:
- the receipt's own entry must carry the receipt's body checksum;
- confirmations must be independent (distinct archived body and sidecar files);
- envelopes must be identical.

**Legacy form.** The pre-correction form (no list) is accepted only when the receipt's attempt
was made by a run whose `code_version` starts with `level1_groundwater 0.1.`. That is exactly the
M2 sample. Removing the list from a receipt written by corrected code is a FAIL, not a fallback.
`CODE_VERSION` is now `level1_groundwater 0.2.1`.

## D4. Source spellings are exact; padded spellings are unresolved, not trimmed
- **Requests use exact spellings.** `geography.pairs` returns registry triples exactly as the
  source spells them. It never strips or de-duplicates by a normalised form. Internal whitespace
  is sent as is.
- **Padded spellings are reported, not requested.** A spelling with surrounding whitespace cannot
  be sent as its own request, because the request validator refuses padded names, and trimming it
  assumes an equivalence nobody has verified. Such rows (`geography.unrepresentable_rows`) are not
  requested. They are reported:
  - as `unresolved_geographic_variants` in `plan`;
  - in `registry_summary` (`unresolved_source_spellings`; registry status
    `COMPLETE_WITH_UNRESOLVED_SPELLINGS` when it would otherwise be complete);
  - as `unresolved_geographic_coverage` in `audit`;
  - as `WHITESPACE_VARIANT` notes with status `UNRESOLVED`.
- **Exception: a VERIFIED alias.** A row is resolved only by a VERIFIED alias, with archived
  evidence, that names the padded spelling exactly for its state and agency and maps it to a
  sendable spelling.
- **Legacy import keeps spellings.** The legacy-snapshot import also keeps spellings exactly.

## Consequences
- The sample checkpoint is unchanged and still verifies PASS:
  - its receipts store `{}` and its bodies carry no metadata;
  - its three VERIFIED_EMPTY receipts were written by 0.1.0.
- `SCHEMA_VERSION` stays 1. No migration.
- Residual limitation: anyone able to rewrite `runs.code_version` and the receipt together could
  select the legacy rules. Those rules still verify the ledger's page-0 EMPTY attempts with the
  same deep checks, so this does not weaken the evidence required.
