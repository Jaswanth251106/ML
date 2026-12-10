# M3 pre-live independent safety review: authorization correction, M2 Revision 7, Phase A

- **Date:** 2026-12-03, 16:22–17:20 IST.
- **Evidence folder:** `logs/m3_prelive_review_20261203T105208/` (the folder name uses UTC).
- **Reviewer:** a separate Claude Code session. It did not implement ADR-0011, ADR-0014, ADR-0015 or
  the M3 pipeline, and approves none of its own work.
- **Scope:** the focused pre-live boundary for M3 Phase A only. This is not a full milestone verification.
- **Method:**
  - Offline only. Four probe modules were written by this session and saved as `*-input.log` (the M0
    rule). They reuse the project's fixture infrastructure (`Workspace`, `FakeWris`, `VCase`) only to
    build temporary workspaces under `logs/m2test_*`, which are removed automatically.
  - Network interception is at the lowest urllib layer that still runs the real code:
    `urllib.request.HTTPSHandler.https_open` is replaced by an in-process fake. So `urllib_transport`,
    `reaches_network`, the opener, the redirect policy and the error processors all run for real, as a
    *live* transport. `socket.connect`, `create_connection` and `getaddrinfo` fail the test if called.
  - A **positive control** proves that the harness detects transmissions. With both guards removed
    (the pre-ADR-0015 code path emulated), it counted **3 transmissions**.
- **Nothing changed:**
  - no live request;
  - no authorization activated and no register created;
  - `M2_GATE_INTEGRATION` stays False;
  - no status, code, test, config, checkpoint or raw-archive change;
  - no Recycle Bin, M4 or M5 work.
- **Concurrency:** no other session was writing. The files under review were last modified at
  16:02 IST, 20 minutes before the review started.

## J. Final decision

**M3 PRE-LIVE REVIEW APPROVED — READY FOR USER AUTHORIZATION**

No unauthorized HTTP transmission path was found. No incomplete dataset was certified or exported.
Approval means the focused pre-live safety requirements passed. It does not complete M2 or M3
verification. Live Phase A still needs these steps, each the user's decision or a reviewed change:
1. M2 set to COMPLETED.
2. A reviewed change that sets `M2_GATE_INTEGRATION = True`.
3. M3 set to IN PROGRESS.
4. Activation of the rev2 `M3-A-0001` record.
5. A preflight approval reference.

## A. Authorization-bypass reproduction (before/after)

The same scenario was run before and after the correction: an edited `sample` profile with budget
1000, a new checkpoint and no M3 authorization.

| | Transmissions | Exit | Checkpoint |
|---|---|---|---|
| Before. Implementation's `repro_BEFORE.log`, plus this review's positive control (guards removed) | **3** | 0 | written |
| After. This review, `probe_AB_run2.log` | **0** | 2, `LEGACY_ACQUISITION_DISABLED` | unchanged, or not created |

Every route below sent 0 requests and left the target checkpoint byte-identical (exit 2, or exit 1
when the config is invalid). Each was run against a checkpoint that already held a registry and
planned windows, so a send would have happened if the refusal had failed.

| Brief item | Routes |
|---|---|
| 1 | `sample`; `sample --max-requests 1000` |
| 2 | `start --profile sample`; `start --window-ids <all>` |
| 3 | `resume`; `resume --requeue-failed --revalidate --clear-retry-block` |
| 4 | `discover`; `discover --states --districts --include-openapi` |
| 5 | `resume --requeue-failed` after forcing a window to FAILED |
| 6 | a different config path |
| 7 | a new checkpoint, with `discover` and with `sample`. The checkpoint is **not created** |
| 8 | budget 10⁹; budget null (config error) |
| 9 | a changed data endpoint; changed master endpoints; another host in `base_url` and `allowed_hosts`; `sample` marked `requires_m3_authorization` |
| 10 | other `--states`; `--states --districts` |
| 11 | `--profile collection --authorize-m3` with M3 IN PROGRESS and the flag patched **on**: `discover`, `start`, `resume --requeue-failed`, `start --window-ids` |
| + | the real script entry (`runpy`, `__main__`) |

The offline commands `status`, `verify`, `plan --dry-run` and `sample --dry-run` still work, with 0
transmissions.

**Defence in depth.** With the collector refusal removed and the old live legacy client restored,
the transport boundary alone held: 0 transmissions.

## B. Live transmission-boundary assessment

`urllib_transport` calls `m3_gate.transmission_problems` before `opener.open` on every live send
(`transport.py:166-175`). It counts the send before transmitting. An exception after that point
still counts.

Static checks:
- Only `transport.py` imports a network library.
- `urllib_transport(` is called only in `collector.py:223` and `m3_collect.py:108`, and both pass the
  allowed decision.
- No `os.environ`, `importlib`, `eval` or `pickle` seam exists in the collector code.
- No CLI option of either entry point names a transport, handler, host, endpoint, register or project
  file.
- `m3_collect.Env.transport_factory` is reachable only from Python.

Unit probes against the transport (`B_TransportUnit`). Each of the following sent **0**:
- no authorization;
- the production flag (False) with a valid-looking decision;
- `allowed=False`;
- a phase A decision used on the data endpoint;
- a phase D decision without window IDs, or with IDs that do not hash to the scope;
- a forged run tag;
- a zero or bool budget;
- a dict, or a duck-typed object, in place of a `GateDecision`;
- an unknown phase;
- `example.org` allow-listed in config;
- a subdomain;
- `http`;
- port 8443;
- credentials in the URL;
- a path prefix;
- `../` traversal;
- a real `HTTPSHandler` subclass (treated as live).

With `max_sendable` 3, asking 6 times sent 3 and refused 3.

Probes through `m3_collect` with the **real** `live_transport_factory` (`B_ThroughM3Collect`):

| Check | Result |
|---|---|
| Transmissions = ledger attempts | 3 = 3 |
| Production flag | refused, 0 sent, checkpoint not created |
| Authorization naming another checkpoint | refused, 0 |
| A phase A record used for phase B, or for `collect --phase D` | refused, 0 |
| Scope change, record without expected codes | the new state's district list is **not sent** |
| Scope change, record with expected codes | `STOPPED_REGISTRY_DRIFT` after the state list only (1 sent) |
| 503 storm, cap 7 | 4 transmissions = 4 charged; then refused with "budget insufficient" |
| Interrupt during the 2nd send | ledger 2 = 2 transmissions; the attempt stays RESERVED, then UNCERTAIN on resume, still charged |

**Accepted by design.** A `GateDecision` built by hand in-process, with the flag on, is accepted
(probe: 1 send). The transport trusts the decision object and does not re-read the register. This is
not reachable from either CLI, and the production flag blocks it. See I, N1.

## C. M2 false-export regressions

The real M2 CLI ran with an injected fake source, page size 10, on one August window
(`probe_C_run3.log`, 15/15).

| Case | Window | Verify | Audit | Exported rows |
|---|---|---|---|---|
| Control: 20 of 20 | VERIFIED_COMPLETE | PASS | PASS | 20 |
| 1: 20 advertised, 11 re-fetched after 503s and requeue | REVIEW_REQUIRED | PASS* | PASS* | **0** |
| 1b (legitimate): 20 delivered = 20 advertised, resumed at page 2 | VERIFIED_COMPLETE | PASS | PASS | 20 |
| 2: ledger HTTP 200 changed to 503 | REVIEW_REQUIRED | **FAIL** (even before resume) | FAIL | 0 |
| 3 / 3b: page size changed from 10 to 11 or 5 after partial collection | REVIEW_REQUIRED, **0 new sends** | PASS* | PASS* | 0 |
| 4a: unrecognised envelope (extra field, total 20) | REVIEW_REQUIRED | PASS* | PASS* | 0 |
| 4b: contradictory totals (20, then 11) | REVIEW_REQUIRED | PASS* | PASS* | 0 |
| 4c: duplicated `totalRecords` key | REVIEW_REQUIRED (SCHEMA_ERROR) | PASS* | PASS* | 0 |
| 5a: page-1 sidecar replaced by page 0's | REVIEW_REQUIRED | PASS* | PASS* | 0 |
| 5b: renamed orphan sidecar and body in a pending window | REVIEW_REQUIRED, ledger +0, sends 0, `ARCHIVE_ORPHAN_REJECTED` | FAIL | FAIL | 0 |
| 6: copy of an attempt in another kind folder | after a plain resume, still VERIFIED (documented H2); after `--revalidate`, REVIEW_REQUIRED | **FAIL** | **FAIL** | 0 |
| 6b: unowned body in the window folder | REVIEW_REQUIRED | FAIL | FAIL | 0 |
| 7: one bit flipped in an HTTP 200 body | REVIEW_REQUIRED | **FAIL** (before resume) | — | 0 |
| 7b: the advertising body corrupted, then 11 re-fetched | REVIEW_REQUIRED | FAIL | FAIL | 0 |

\* PASS here is correct. The window is not claimed as verified, so it is withheld from the export.
Nothing false is asserted.

## D. M3 Phase A budget and discovery safety

The real rev2 `M3-A-0001` draft was used: 32 expected codes, 33 tasks, cap 37, per run 20. It was
copied into a **temporary** register, marked ACTIVE and re-hashed there only. The real draft's hash
was checked unchanged (`probe_DE_run4.log`, 16/16).

| # | Check | Result |
|---|---|---|
| 1 | Missing record | refused, 0 sent, checkpoint not created |
| 2 | DRAFT, CLOSED or REVOKED status; the real draft as is | refused, 0 |
| 3 | Cap raised without re-hashing | refused ("record_sha256 does not match") |
| 4 | Task scope edited | refused (hash, and "task_ids do not equal the phase A tasks of expected_state_codes") |
| 4 | Agency endpoint added, re-hashed | refused |
| 5 | `--max-requests` missing or 0 | refused ("missing never means unlimited") |
| 6 | `--max-requests 21` | refused, not reduced |
| 6 | Record with `per_run_limit` 40 > cap | refused |
| 7 | First run | **exactly 20** sent |
| 8 | Next run with `--max-requests 17` | 13 sent, phase DONE. A third run sends 0. Ledger 33; 0 duplicate payloads. `--max-requests 20` with 17 left is refused, not reduced |
| 9–11 | 503 storm over 12 invocations | ledger 4, 8, …, 36, then 37 (BUDGET_EXHAUSTED); later runs refused ("0 of 37 left"). Transmissions = ledger = **37**, never more |
| 12 | Report write fails | `REPORT_WRITE_FAILED` (exit 5); the next run is refused ("has no phase report"), 0 sent |
| 13 | A state added, or a state missing | `STOPPED_REGISTRY_DRIFT` after 1 request, then 0 |
| 14 | Claim | `NO_NATIONWIDE_CLAIM`. With one district list failing, the outcome is STOP, not DONE |

## E. Disk space, recovery and checkpoint safety

- **Preflight before any request:**
  - assumed sizes without an approval give `NEEDS_OPERATOR_APPROVAL`, refused, 0 sent;
  - a full disk gives `BLOCKED_INSUFFICIENT_SPACE`, refused, 0 sent, checkpoint not created;
  - an unmeasurable drive is refused.
- **Archive immutability and reconciliation:** after a second invocation, all 20 earlier archive
  files are byte-identical. The report shows 30 used / 37 = the ledger by run (10 + 20).
- **Interruption** is charged (section B), and resume repeats no completed task (section D, #8).
- **Damaged-window recovery** is a data-phase feature, not on the Phase A path. It was not probed
  here. Evidence comes from existing group X tests, which ran in the targeted run, with their
  assertions read:
  - the diagnostic bundle leaves the checkpoint and archive hashes unchanged;
  - recollection goes to round R01 under its own record `M3-D-R01`;
  - a recollection targeting the base round (R00) is refused;
  - original evidence is never rewritten;
  - a verified window cannot be recovered.

  The rule "an authorization naming another checkpoint is refused" was also confirmed independently
  (section B).

## F. Test changes and version

- **`test_i` `send` helper:** it now supplies `live_send_decision("D", 10)` with the flag patched on
  for that call. Every classification assertion is unchanged, and `assert_called_once()` still
  requires the transmission. **Not weakened.**
- **`test_w`:** one source literal now reads `live_transport_factory(cfg, decision)`. The AST checks
  remain: no top-level network import, `urllib_transport` only inside the factory, and the factory
  called after `return EXIT_REFUSED`. **Not weakened.** Group Y also adds a decision-required check.
- **`CODE_VERSION`** stays at `0.2.4`. The provenance contract (`evidence.code_version_era`) only
  separates 0.1.x (LEGACY) from ≥0.2 (MODERN), and ADR-0015 changes no evidence, parser or archive
  format. **A bump is not required.**
  - **Recommendation (optional):** a patch bump to `0.2.5`, so that runs recorded after ADR-0015 are
    traceable.
  - It must stay at 0.2 or above, which keeps the sample's provenance valid.
  - No test pins the string.

## G. Original sample integrity

Read only, through an immutable SQLite URI (`sample_integrity_before.txt`).

| Item | Result |
|---|---|
| SHA-256 | `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7`, before and after |
| Attempts | 30, with 30 body and 30 sidecar references |
| Files | 30 bodies and 30 sidecars |
| Pages | 20 VALID |
| Windows | 5 VERIFIED_COMPLETE, 3 VERIFIED_EMPTY |
| Integrity | errors table 0; `integrity_check` ok |
| `verify --profile sample` | PASS, 0 issues, 0 warnings |

## H. Exact test results

All commands ran sequentially from `E:\classification`.

| Command | Exit | Result |
|---|---|---|
| `PYTHONPATH=. .venv/Scripts/python.exe -B <dir>/probe_AB-input.log` | 0 | 20 OK (`probe_AB_run2.log`) |
| `… probe_C-input.log` | 0 | 15 OK (`probe_C_run3.log`) |
| `… probe_DE-input.log` | 0 | 16 OK (`probe_DE_run4.log`) |
| Targeted groups Y I G W X S T B L E J N P R U V, under the socket guard (`targeted_command.txt`) | 0 | **399 OK**, 0 warnings (`-W default`), **0 real socket or DNS attempts** |
| `.venv\Scripts\python.exe -B -m unittest discover -s level1_groundwater/tests -t . -v` | 0 | **571 OK**, 0 warnings |
| `.venv\Scripts\python.exe -B -m unittest discover -s tools/tests -t . -v` | 0 | **72 OK** |
| `.venv\Scripts\python.exe -B tools/verify_m0.py` | 0 | PASS |
| `.venv\Scripts\python.exe -B tools/verify_m1.py --full` | 0 | PASS |
| `.venv\Scripts\python.exe -B level1_groundwater/collect_groundwater.py verify --profile sample` | 0 | PASS |

- **Could these commands reach India-WRIS?** No. The production flag is False, so every live send is
  refused at the transport. The suites use fakes or patched openers, and the targeted run had 0
  socket attempts.
- **Disclosed: earlier probe runs failed because of errors in the probes, not the implementation.**
  The logs are kept as `*_run1/2/3`. The errors were:
  - the control lacked a decision object;
  - an interrupt was expected to re-raise, but the CLI returns 130;
  - an empty `statusCode 200` page was used as the terminal page;
  - in case 1b, and in case 5b's ordering, the scenario did not produce the intended state;
  - the preflight approval was missing;
  - 20 was requested with 17 left.
- **Protected hashes:** 82 code and config files and 156 `data/` files are identical before and after
  (`*_before.txt` / `*_after.txt`). The reviewed sources match the implementation's recorded
  after-hashes:
  - `transport.py` `83410310…`
  - `m3_gate.py` `2fad623e…`
  - `collector.py` `128dadaa…`
  - `m3_collect.py` `cef095bf…`

  No `logs/m2test_*` folder remains, and `config/m3_authorizations.json` is absent.

## I. Remaining blocking defects

**None.**

### Nonblocking improvements
- **N1.** Authorization is trust in local file control.
  - `record_sha256` is an unkeyed self-hash: it detects edits, but anyone able to write
    `config/m3_authorizations.json` can create a valid ACTIVE record.
  - The transport trusts any in-process `GateDecision`.
  - Acceptable for a single-operator workstation. Record it in ADR-0015 as an explicit assumption.
- **N2.** Two DRAFT files carry the ID `M3-A-0001`. Rev1 has no `expected_state_codes`, so it has no
  drift stop. The procedure correctly uses rev2. Mark rev1 SUPERSEDED to avoid a wrong activation.
- **N3.** In `discover`, `--measured-sizes` is an operator claim that the code does not check. For
  Phase A the risk is negligible (20 × 64 KiB against a 5 GiB reserve).
- **N4.** A run that reaches its per-invocation limit ends with run status `BUDGET_EXHAUSTED` (exit 4,
  PAUSE). That can be misread as the authorization being exhausted. The report's
  `requests.remaining` is correct.
- **N5.** A plain resume does not check archive ownership (case 6; Revision 7 contract, earlier H2).
  `verify` and `audit` refuse the export. The runbook should require `--revalidate` before any M3
  export.
- **N6.** Tasks found out of scope during a run (for example a new state's district list) are not
  sent. However, the CLI's `out_of_scope_deferred` is computed before the run and showed `[]`. Surface
  the run's own list.
- **N7.** The gate is evaluated before the checkpoint writer lock is taken.
  - With several ACTIVE records on one checkpoint, concurrent invocations could exceed one record's
    cap. The ledger ceiling (the sum of ACTIVE caps) is enforced inside the reservation transaction,
    so the total always holds.
  - For Phase A, with a single ACTIVE record, 37 is enforced in that transaction.
  - This is inferred from the code; concurrency was not probed.
- **N8.** Records whose `dataTime` lies outside the requested window are kept and flagged
  (`TIME_OUTSIDE_REQUESTED_WINDOW`, `records_outside_window`), not rejected. This is consistent with
  the verbatim policy, but analysis must honour the flag.
- **N9.** `collect_groundwater.py` attaches its log file before the refusal, so a refused live
  command still leaves a small log under `log_dir`. No checkpoint is touched. Cosmetic.
- **N10.** `CODE_VERSION` patch bump: optional (section F).
