# ADR-0011 — M2 Revision 7: one evidence-integrity contract (requirements, planned identity, archive ownership)

- **Status:** Proposed by the implementing agent (Claude Code), subject to independent Codex review.
  M2 stays **REVIEW PENDING**.
- **Date:** 2026-12-03.
- **Context:** Codex's review of Revision 6
  (`docs/milestone_reports/M2_Revision6_independent_r6_codex_20261203053709.md`) reproduced four defects:
  - three of them exported 11 of 20 advertised records as verified;
  - one left a window VERIFIED_COMPLETE after deep resume although verify rejected it.
- **Supersedes:** nothing. It extends ADR-0008 (persistent requirements) and ADR-0010 (ledger/archive
  reconciliation).
- **New dependencies:** none.

## D1. Pagination assertions are separated from envelope acceptance
`evidence.pagination_assertion(body)` reads what any archived body that could be an HTTP 200 envelope
asserts, whatever its classification:

| Archived body | Result | Effect |
|---|---|---|
| JSON object with only `statusCode`/`message`/`data` and integer pagination fields | ASSERTED or NONE | Totals are binding requirements, even from an undocumented `statusCode 200, data: []` |
| JSON object with any other top-level field, or a mistyped pagination field | UNVERIFIABLE | `REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE` blocks completion; readable integer totals are still kept |
| Bytes that fail strict decoding but name a total field (e.g. a duplicated `totalRecords`) | UNVERIFIABLE | Contradictory totals are never silently dropped |
| Other undecodable bytes, non-object JSON | NONE | Nothing legible was stated (see Risks) |

An authenticated non-200 sidecar status still states nothing.

`AdvertisedConstraints.requirement_status` reports one of:
- `NO_ADVERTISED_REQUIREMENT`: every archived response was read and none stated a total;
- `ADVERTISED_REQUIREMENT`;
- `REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE`: any integrity problem.

Unknown is never converted to "no requirement".

**Alternative rejected:** accepting unrecognised envelopes as data. That would weaken the strict
contract, which stays unchanged.

## D2. A window is bound to its planned identity; completion never depends on a mutable page size
The window ID is a hash of dataset, state, district, agency, dates and `page_size`.

| Check | When it fails | Code |
|---|---|---|
| The current window row reproduces its ID; the API dates match the planned half-open range | Any planned parameter was changed after planning | `WINDOW_IDENTITY_CONFLICT` |
| Every archived request equals `data_params(window, page, page_size)`, in both sidecar and ledger (`download` may be `true` or `false`) | The archived request is not the planned one | `REQUEST_IDENTITY_CONFLICT` |
| Ledger and sidecar record the same request | They differ | `LEDGER_ARCHIVE_CONFLICT` |

Short-page termination is therefore always judged at the size actually requested. On conflict:
- the evidence is kept and the conflict is reported precisely;
- the window goes to REVIEW_REQUIRED before any request;
- nothing is reset.

The structural (non-deep) resume also runs the identity and ledger-request checks, because they need
only the ledger.

**Alternative rejected:** reading the size from the archived query and silently adapting. A changed
plan is an operator matter, not something to repair automatically.

## D3. Every archive file of a window has exactly one owner
`_window_attempt_evidence` inventories **every path** in `responses/*/<window_id>/`. Revision 6 kept a
dict keyed by UID, so a second copy was invisible. The rules:
- each ledger attempt must reference its canonical paths (`ResponseArchive.paths_for`);
- each file in the window's folders must be one of those paths.

Each of these is `ARCHIVE_CLAIM_CONFLICT`:
- a second copy of an attempt (any kind folder);
- a re-pointed ledger path;
- a file whose UID the ledger assigns to another window;
- an unowned body.

An unowned sidecar is `LEDGER_ARCHIVE_CONFLICT` (as in Revision 6), and its totals are still read.
`verify` applies the same canonical-path and request checks to every attempt. Nothing is deleted.

## D4. New transmission, recovery and reconciliation are distinct; no fictional transmission
| Case | Behaviour |
|---|---|
| **New transmission** | Unchanged: the attempt is reserved in the ledger before sending, so every send is charged. |
| **Recovery** of a RESERVED attempt | The sidecar at its path is used only when `reserved_sidecar_problem` finds nothing: same UID, kind, window and page, same request (method, URL, query, JSON body), and its own body path with a matching checksum (or no body). Otherwise the attempt becomes UNCERTAIN (still charged), `ARCHIVE_SIDECAR_REJECTED` is recorded, and the sidecar is kept and blocks its window. |
| **Reconciliation** of an unreferenced sidecar | Promoted (and charged) only when `orphan_sidecar_problem` finds nothing: a well-formed UID equal to its file name; stored at its canonical path; no other sidecar with that UID anywhere; its own body, checksum-verified and not owned by another attempt; and, for data, a planned window with the planned request for its page. An ambiguous orphan is recorded once (`ARCHIVE_ORPHAN_REJECTED`), never charged and never deleted. |

Invariant tested in group V: every charged data attempt is a request the transport received.

## D5. One deterministic contract everywhere
`evidence.advertised_constraints` is the single contract. It is used by:
- the executor, before any request and again in `_final_gate` immediately before VERIFIED_COMPLETE
  or VERIFIED_EMPTY is committed;
- requeue and restart, because the executor rebuilds it;
- deep resume and verify (`window_issues`, which now reports every integrity problem with its own
  code for every terminal status);
- export (`normalise_profile` through `window_issues`).

Problems are ordered deterministically, with `WINDOW_IDENTITY_CONFLICT` first. Because the contract
is rebuilt from the archive every time, a conflict survives restart, requeue and resume.

## Consequences and risks
- **Permanent block.** A window with an unrecognised envelope, a changed plan or a duplicate archive
  claim stays REVIEW_REQUIRED. No automatic resolution exists. A durable operator decision record
  plus a new collection identity is the future path (Codex's recommendation), not implemented here.
- **Undecodable bytes that name no total field** are treated as stating nothing. A truncated body
  could have lost a total, but the alternative would block every window after any corrupted
  transfer.
- **A forged but fully consistent orphan** (its own fresh body, the planned request, a unique UID)
  cannot be told apart from a genuine unrecorded transmission. It is promoted and charged, which is
  conservative for the budget. The ledger itself is equally forgeable.
- **Cost.** Each per-window check lists the window's folders. The executor rebuilds the contract
  twice per window execution. This is acceptable for the sample and M3 Phase A. It must be measured
  before a nationwide run.
- The live India-WRIS contract sends no pagination metadata, so every requirement check remains a
  no-op on live data. The identity, request and ownership checks always apply. The M2 sample passes
  all of them: its 8 window IDs recompute exactly and its 23 archived data requests match the plan.
