# M2 independent verification, 2026-12-02

## Decision and scope

**M2 FAIL — CORRECTIONS REQUIRED.** Three disposable checkpoint probes exposed false acceptance of contradictory or damaged pagination and empty-confirmation evidence. The existing 30-request sample passed. No live requests, legacy writes, production checkpoint changes, status edits, or code corrections were performed.

## Execution evidence

Working directory was E:\classification. Each command used .\.venv\Scripts\python.exe -B and PYTHONDONTWRITEBYTECODE=1. The five commands finished sequentially. The complete output and precise UTC boundaries are in logs/independent_m2_A.log through independent_m2_E.log.

| Log | Arguments after -B | UTC start–finish | Result |
|---|---|---|---|
| A | -m unittest discover -s level1_groundwater/tests -t . -v | 16:11:15.803–16:12:10.865 | 251 passed |
| B | -m unittest discover -s tools/tests -t . -v | 16:12:12.733–16:12:20.813 | 63 passed |
| C | tools/verify_m0.py | 16:12:22.546–16:12:25.798 | 19 checks passed |
| D | tools/verify_m1.py --full | 16:12:27.605–16:13:51.604 | 12 checks passed, 11,765 checksum checks, zero mismatches or snapshot changes |
| E | level1_groundwater/collect_groundwater.py verify | 16:13:53.615–16:13:54.274 | PASS, zero issues or warnings |

All exits were zero. Both suites had zero failures, errors and skips. The prior report incorrectly attributed the overlapping workspace scan to fixture leakage.

## Fault injections and corrections

1. Budget PASS. Group J exercises reservation, interruption and restart across data and discovery.
2. Deadline PASS for recoverable responses. Independent 429/600 plus failed finalize_attempt sent at +0 and +601 seconds only. Restart at +180 sent zero. Group K covers archival failure, restoration, large delays and operator blocks. An uncertain attempt remains charged. Its 900-second cooldown from reservation cannot reconstruct an unknown deadline.
3. Split PASS. Group L injects child insertion failure, checks rollback and repairs missing children or flags ranges requiring review.
4. Pagination FAIL. A short nonempty first page advertising two pages correctly entered review. Removing only the fixture receipt's pagination metadata and requeuing converted it to VERIFIED_COMPLETE with one total send. Deep verify passed despite the unchanged archived totalPages=2.
5. Response validation FAIL. Known invalid encodings, shapes and application errors were rejected in tests. Two page-zero no-data bodies with totalPages=2 and totalRecords=20 produced VERIFIED_EMPTY. Both verify and audit passed.
6. Empty transaction PASS. Group M covers interruption, stale empty receipts and atomic confirmation/status. The semantic defect in item 5 is separate.
7. Evidence reconciliation FAIL. Changing only the second entry's body_sha256 in the fixture empty_confirmations list to 64 zeros still yielded PASS from verify and audit.
8. Run status PASS for the original failure scenarios. Group N covers failed, incomplete, interrupted and filtered work and CLI exit codes. Upstream false terminal states still propagate.
9. Identity PASS for the reviewed cases. Group O distinguishes JSON null and empty text, preserves conflicts and excludes unresolved station identities from station counts.
10. Aliases FAIL for the blanket suppression claim. Scoped case aliases work. geography.pairs strips whitespace and deduplicates before alias processing. variant_notes exposes padded spellings as unverified, but they are not separate requests. The group O whitespace assertion starts after registry conversion.
11. Redirect PASS. Groups J and O exercise denied destinations, blocked automatic redirects, charge counts and window status offline.

High priority: validate every empty confirmation against its advertised metadata before committing. On resume, verification and export, derive or cross-check pagination fields from immutable bodies; check the UID and exact body hash of each new-format confirmation. Keep old-format sample compatibility. Add the three independent fixtures above. Resolve the whitespace discrepancy by keeping unqueryable spellings explicitly unresolved, with coverage limited accordingly. See pagination.py lines 209 and 221, evidence.py functions receipt_problem and _empty_issues, and geography.py line 137.

## Evidence and readiness

Independent immutable SQLite inspection returned integrity ok and zero FK violations. All 30 bodies and 30 sidecars matched the ledger hashes, all 20 receipts joined to the correct attempt, all stored data query parameters matched the windows, and there were no unreferenced files. Five windows completed with data and three had legacy confirmed-empty evidence. Source rows numbered 13,444, with 13,012 distinct records and 13,012 telemetry CSV rows. Only OpenAPI attempt 1 changed classification on reparse (API_ERROR to OK). The last ledger request occurred at 10:07:17 UTC. No local evidence of additional requests was found. Complete network history is unavailable.

M0 runtime and foundation checks pass. The pip-only historical inventory and 99 currently visible distributions remain unreconciled. M1 is completed. The verified preservation plan covers 1,369 files and 64,859,259 bytes including 1,191 pilot responses. Loss of the Recycle Bin copy would jeopardize reuse and provenance. The groundwater collector and synthetic tests have no mandatory runtime dependency on it.

The registry covers district lists for two of 32 state entries and agency lists for three district IDs. M3 requires a scoped plan, explicit authorization, registry and agency discovery, historical checks, and a late-arrival procedure. M2 acceptance depends on correcting the software findings and independent offline re-verification. No M3 activity was started.

## Revision 4 independent re-verification

**M2 FAIL — CORRECTIONS REQUIRED.** The five commands passed. Two additional fixture probes reproduced blocking false acceptance. No live requests or milestone status changes.

| Finding | Result | Observed behavior |
|---|---|---|
| 1. Contradictory empty response | PASS | Page-zero no-data with totalPages=2 and totalRecords=20 produced REVIEW_REQUIRED on the first response and on the second confirmation. Archived contradictory empty evidence failed verification and audit and blocked export. |
| 2. Pagination receipt | FAIL across re-fetch | Removing receipt metadata failed verify. Resume reconstructed totalPages=2 and totalRecords=15 from the body, sent zero further requests and retained REVIEW_REQUIRED. Conflicting totals across pages failed. However, invalidating a receipt after a five-record first page advertised two pages and 20 records, then re-fetching two pages of 10 and 1 records without metadata, produced VERIFIED_COMPLETE with only 11 records. Verify and audit both passed. |
| 3. Confirmation integrity | FAIL on compatibility downgrade | A zeroed second digest failed verify and audit, and resume demoted the window. Missing, foreign, duplicate and mismatched attempts were rejected. Removing the list from a 0.2.1 fixture receipt failed. Changing only its run code_version at that point to the historical 0.1.0 value converted the result to PASS with zero issues and warnings. Audit passed and deep resume reported zero broken windows. The archived sidecar still said 0.2.1. |
| 4. Whitespace variants | PASS | Fake discovery through planning, execution and audit produced two representable exact requests and three unresolved source triples at district IDs 603, 604 and 605. Internal double spaces survived. Verified alias tests confined suppression to the documented scope. |

**HIGH, blocking.** evidence.py:287 uses mutable run metadata to select legacy validation. Require independent historical provenance, such as verified legacy archive sidecars and pinned identities/hashes for the three known legacy receipts. Fail when run and archived versions disagree or a modern receipt lacks its list. Replace the synthetic compatibility test that treats a relabelled modern fixture as historical with genuine historical evidence and a negative downgrade test. Check verify, audit/export and deep resume.

**HIGH, blocking.** evidence.py:164 retains historical pages but reduces the advertised record count to a page count. Retain the archived record requirement and its source UID through invalidation and re-fetch. Conflicting totals or fewer records than advertised must keep the window in review. Use the same rule for execution, verification and export. Add the 20-to-11 reproduction with a control that delivers all 20.

Sequential commands used .\.venv\Scripts\python.exe -B from the project root. Output and exit codes are in logs/m2_r4_codex_A.log through m2_r4_codex_E.log. A: groundwater unittest discovery, 280 passed. B: tools unittest discovery, 63 passed. Both had zero errors, failures and skips. C: verify_m0.py PASS. D: verify_m1.py --full PASS, 11,765 checksum checks and zero snapshot changes. E: collect_groundwater.py verify PASS, zero issues and warnings.

Before and after the review, the sample checkpoint SHA-256 was ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7. All 30 body hashes and 30 sidecar hashes matched the ledger. The aggregate SHA-256 of sorted relative path, space, and hex digest lines joined with LF (no trailing LF) was 401c943db3cebbc0e3c99892f48d138a6161289290f697b0ea3e4a98889109e2 both times. Integrity check was ok. The sample had 30 attempts, 20 receipts, five complete and three empty windows, 13,444 source observations and 13,012 telemetry CSV rows.

The unknown-response cooldown cannot reconstruct an unobserved server deadline. Nationwide discovery, incomplete historical and manual coverage, the legacy preservation decision, and explicit live authorization remain operational items. M3 has not started.
