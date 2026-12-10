# ADR-0010 — M2 Revision 6: the archive states the source requirement; ledger/archive disagreement fails closed

- **Status:** Proposed by the implementing agent (Claude Code), subject to independent Codex review.
  M2 remains **REVIEW PENDING**.
- **Date:** 2026-12-03.
- **Supersedes:** the part of ADR-0008 that accepted an unreadable historical advertisement as an
  "acknowledged loss" whose totals become unknown. Everything else in ADR-0008 stays in force.
- **Context:** Codex's final independent review
  (`docs/milestone_reports/M0_M1_M2_final_independent_20261203045102.md`, §D and §H) reproduced two HIGH
  defects in Revision 5:
  - **H1.** `evidence.advertised_constraints` classified each archived body with the **ledger's**
    `attempts.http_status`. Changing that one field from 200 to 503 made an intact response advertising
    2 pages and 20 records contribute nothing. A 10 + 1 re-fetch then became VERIFIED_COMPLETE, verify,
    audit and deep resume passed, and 11 rows were exported as verified. Changing the status on a
    valid window was not detected at all, because `audit.verify` did not compare the sidecar's HTTP
    status with the ledger.
  - **H2.** A missing or corrupted historical advertising body was skipped (`continue`), so its
    requirement vanished, and verify reported only an "acknowledged loss" warning.

## Root cause
The requirement was **recomputed on demand from mutable ledger fields**:
- which attempts belong to the window (`attempts.window_id`);
- whether each body could carry totals (`attempts.http_status`);
- whether each body was readable (`attempts.body_rel`, `attempts.body_sha256`).

Wherever one of those inputs said "not applicable", the requirement was silently dropped, instead of
being reported as unknown. The archive held the authentic statement (the body, and a sidecar written
once at archive time with the HTTP status, window, page, attempt ID and body checksum), but nothing
reconciled the ledger with it.

## Decision
1. **The attempt set comes from two independent sources.** It is the ledger rows for the window, plus
   every `*.meta.json` sidecar found in the window's archive folders
   (`responses/<kind>/<window_id>/`, the layout `ResponseArchive.store` writes). A ledger row that was
   deleted or re-pointed cannot hide an archived advertisement. An archived sidecar with no matching
   ledger row is `LEDGER_ARCHIVE_CONFLICT`. Its totals are still read.
2. **Classification uses the checksum-verified sidecar's HTTP status,** never the ledger copy.
3. **Reconciliation.**
   - The ledger and the authenticated sidecar must agree on `attempt_uid`, `window_id`, `page`,
     `http_status` and `body_sha256`, and on `body_file` and `kind` where the sidecar records them.
   - A VALID receipt's own copies must agree with the ledger and the sidecar, now including
     `http_status`.
   - Any disagreement is `LEDGER_ARCHIVE_CONFLICT`. The authentic totals are kept as a requirement
     either way.
4. **An unreadable advertisement is an unknown requirement.** A response that could have carried
   totals is one whose authenticated status is 200, or whose status cannot be authenticated. If its
   body is missing or fails its checksum, the result is `ADVERTISED_EVIDENCE_UNVERIFIABLE`. A body whose
   status cannot be authenticated, because the sidecar is missing or damaged, is still read
   conservatively, as if it were HTTP 200. Reading it this way can only add a requirement, never
   remove one.
5. **Fail closed everywhere through one function.** `AdvertisedConstraints.problems` feeds
   `blocking()` and `end_problems()`, and `binding` is True when problems exist. It is used by:
   - the executor, which returns REVIEW_REQUIRED **before sending any request**;
   - requeue;
   - deep resume (`window_issues`, which demotes the window);
   - verify, which reports a FAIL for a VERIFIED window;
   - export (`normalise_profile` and audit).

   `audit.verify` also reports a ledger/sidecar disagreement on intact files as an **issue**, never as
   an acknowledged loss.
6. **Export reporting.** `normalisation_summary.windows_excluded_from_verified_export` lists every
   window that is not verified, with its status, reason category and detail.
7. **No schema change.** `SCHEMA_VERSION` stays 1 and `PARSER_VERSION` is unchanged. `CODE_VERSION`
   becomes `0.2.3` (Revision 6), which is still the MODERN era for the provenance rules.

## Alternatives considered
- **Persist each advertisement in a new table at ingest** (Codex's suggestion in H2). This would let a
  window with a damaged body be re-fetched and checked against the stored value. It was not adopted
  now:
  - the stored row would itself be a mutable SQLite field, so its absence or edit still has to fail
    closed, which gives no safety gain;
  - it needs a schema migration.

  It remains the natural basis for a future evidence-backed **resolution** step (see Consequences).
- **Treat the ledger status as authoritative when the sidecar disagrees.** Rejected: that is the
  exploited behaviour.
- **Hard-code a check for the 20-record case.** Rejected. The rule is general: any totals, any page,
  any response class.

## Consequences
- **Single-field changes cannot certify a shortfall.** No single change to a ledger or receipt field
  (status, window, page, body path or checksum, or deleting the row) can make an archived requirement
  disappear and certify a shortfall.
- **Damage now means review.** A window with **any** unreadable HTTP 200 body, including the body of
  a current receipt whose page could be re-fetched, now goes to REVIEW_REQUIRED, and requeue sends no
  request for it. Revision 5 instead re-fetched the page and could complete the window.
  - This is stricter, and it applies even under the live contract, which advertises no totals, because
    the absence of totals in a lost body cannot be proven.
  - Five existing tests (groups D, I and N) encoded the old behaviour. They were updated to the
    stricter expectation, with comments.
- **There is no operator resolution path yet.** A blocked window stays REVIEW_REQUIRED until a
  controlled, auditable resolution exists, for example:
  - a recorded operator decision with evidence;
  - re-collection under a new window identity;
  - the persisted-advertisement table above.

  Designing that is outside this repair and is listed in the handoff as a remaining item.
- **Cost.** Each window evaluation now also lists its archive folder and hashes each sidecar. That is
  linear in the window's own attempts, with no global scan.
- **Remaining limit.** A coordinated rewrite of a sidecar **and** its ledger checksum, or of a body
  **and** both recorded checksums, is not detectable without an external signature or anchor. This
  limit is unchanged from Revision 5. The archive is local and unsigned.
