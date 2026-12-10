# M3 pre-live safety check: final gate before India-WRIS Phase A

- **Date:** 2026-12-03 (IST). **Evidence folder:** `logs/m3_prelive_20261203T152035/`.
- **Performed by:** a Claude Code session. **Independence disclosure:** this is the same session
  that implemented the M3 collector integration (ADR-0014). This check is therefore **not** the
  independent verification required by ADR-0013. It does not replace it, and it approves nothing.
- **Method:** offline only. Fake India-WRIS transports and temporary workspaces (`logs/m2test_*`,
  removed automatically). The real sample checkpoint was used only through an immutable read-only
  SQLite connection, plus one byte copy inside a temporary workspace.
- **Nothing changed:**
  - no live request, discovery or download;
  - no authorization or live-gate activation;
  - no milestone status change;
  - no collector or test change;
  - no checkpoint or raw-data write;
  - no Recycle Bin operation.

## J. Decision

**M3 PRE-LIVE SAFETY PASSED — AWAITING USER AUTHORIZATION**

No command reproduced a request that skipped the budget. No incomplete verified export was
reproduced. One hardening item (H1) is recorded below. It sends only requests that are bounded by a
budget, and only from configuration the operator wrote. The independent verification session
should confirm that H1 does not block. If it judges otherwise, this result becomes FAILED.

## A. Live authorization safety (brief §3)

Probe: `probe_prelive-input.log`, a Python unittest module saved as `.log` so the M0 "no code under
logs/" rule still holds. Run log: `probe_prelive_run3.log`: **22 tests, OK**.

Each refusal case checks three things: the exit code is 3; `network_requests_sent` is 0; and both
the fake transport and the transport factory recorded **zero calls**.

| # | Case | Result |
|---|---|---|
| 1 | Missing authorization | refused: "not recorded in the durable register" |
| 2–4 | DRAFT, REVOKED, CLOSED (each one re-hashed, so only the status differs) | refused: "is X, not ACTIVE" |
| 5 | Wrong phase (D record used for C, and for discovery) | refused |
| 6 | Wrong checkpoint (re-hashed) | refused: "names checkpoint" |
| 7 | Wrong geographic scope (manifest states ≠ authorized scope id) | refused: "!= authorized scope" |
| 8 | Modified window list: (a) forged `scope_id`, re-hashed; (b) forged in-memory decision with an extra window, passed directly to `collector.cmd_collect` | (a) refused at the gate; (b) `col.Refused`, 0 sends |
| 9 | Invalid checksum (cap raised without re-hashing) | refused: "record_sha256 does not match" |
| 10–11 | Missing limit, zero limit | refused: "max_requests must be a positive integer" (never read as unlimited) |
| 12–13 | Exhausted budget; retry after exhaustion (including `--requeue-failed`) | the first run sends exactly 3/3 (all 503) and returns BUDGET_EXHAUSTED; later runs are refused with "budget insufficient" and 0 sends |
| 14 | Resume after interruption | 1 UNCERTAIN attempt is charged, the cumulative total stays ≤ cap, and transmissions match charged attempts |
| 15 | The old `collect_groundwater.py --profile collection --authorize-m3` route (start, resume with requeue, start with window IDs, discover), with M3 IN PROGRESS | all return `EXIT_REFUSED`, 0 sends |
| 16 | M2 sample budget reuse | an M3 record naming the sample checkpoint is refused; an M3 run on the `sample` profile is refused. On a **byte copy** of the real sample checkpoint, with the production budget of 30: `start` returns 0 and sends 0 (all 8 windows already verified); `discover` returns 3 with "profile used 30/30, this invocation 0/1"; `resume --requeue-failed` sends 0 |
| + | Production flag (`M2_GATE_INTEGRATION=False`, the value in the repository) | discovery and data runs refused with BLOCKED_BY_M2_INTEGRATION; 0 transport or factory calls |

The live status today (`m3_collect.py status`) is `live_execution: BLOCKED`, with four blockers:
- the flag is False;
- M2 is REVIEW PENDING;
- M3 is NOT STARTED;
- `config/m3_authorizations.json` does not exist.

**Only these code paths can build a network client:**
- `collector._client`: M3 profiles need a valid C/D decision; other profiles need a positive
  cumulative budget.
- `m3_discovery.run_phase`: needs an allowed decision.
- `m3_collect.live_transport_factory`: called only after an allowed decision.

The existing tests `test_each_layer_refuses_on_its_own` and `test_no_command_touches_a_socket` cover
this structure, and both passed.

## B. M2 evidence scenarios A–F (brief §4)

The earlier probes were re-run unchanged against the current code. Outputs are in `probes/*.log`;
exit codes are in `probes/exit_codes.txt`.

| Scenario | Result |
|---|---|
| A: 20 advertised, 11 received | REVIEW_REQUIRED, exported rows 0. The control (20 of 20) is VERIFIED_COMPLETE, which is legitimate |
| B: a 200 response edited to 503 in the ledger | REVIEW_REQUIRED, LEDGER_ARCHIVE_CONFLICT, verify FAIL; an archived provenance downgrade gives verify FAIL (PROVENANCE_CONFLICT) |
| C: page-size or window-size mutation | 0 sent, REVIEW_REQUIRED, and still REVIEW_REQUIRED after requeue |
| D: corrupted body | REVIEW_REQUIRED; restoring the original bytes gives VERIFIED_COMPLETE and verify PASS |
| E: sidecar substitution (duplicate, wrong or extra sidecar; orphan body) | Plain resume keeps the status (as Revision 7 documents), but `verify` and the audit FAIL and **export is refused**. A deep resume (`--revalidate`) demotes the window to REVIEW_REQUIRED |
| F: duplicate archives / two claims | ARCHIVE_CLAIM_CONFLICT, verify FAIL. Orphan ledger: "ledger 3 3, new sends 0" |
| Mixed or empty envelopes, request-query fixture | REVIEW_REQUIRED or verify FAIL |

**All 22 `cases` export 0 rows.** No incomplete window was exported as verified. The `X` group
tests `test_incomplete_advertised_pagination_is_never_certified_or_exported` and
`test_corrupt_evidence_fails_verification_and_export_and_page_size_mutation_survives_requeue`
passed.

## C. Phase A at real size (brief §5)

The fake source has 32 states, each with its own district list, giving 33 tasks. The record is
cap 37, per run 20.

| Check | Result |
|---|---|
| Is 37 still the proposed cap? | `phase_a_requirement` over the 32 state codes archived in the sample checkpoint gives `{state_list 1, district_lists 32, base 33, retry_allowance 4, cap 37}`. Draft rev2: 37 / 20 / DRAFT, 33 task IDs, expected codes equal to the archive |
| Per-run limit | `--max-requests 21` is refused, not reduced; 20 sends exactly 20 |
| Cumulative cap and no repeats | 20 + 13 = 33 requests, PHASE_COMPLETE, 33 unique payloads; a further invocation sends 0 |
| Retries charged; cap holds in a 503 storm | 10 invocations, with charged = transmitted after each: 4, 8, …, 36, 37. Exit 5 STOPPED_RATE_LIMITED, then BUDGET_EXHAUSTED; a 38th request is refused with "budget insufficient" |
| Interruption | 5 completed tasks are each sent exactly once over all resumes; total ≤ 37 |
| Missing districts | Failed district lists for states 07 and 19 stay unresolved and visible; outcome is not PHASE_COMPLETE; coverage claim is `NO_CLAIM` |
| Same-name districts | 32 districts called "Same Name" keep 32 distinct IDs (32 agency tasks, in Phase B scope) |
| State-list drift | `test_added_state_code_stops_before_any_district_list` and `test_missing_state_code_stops_and_nothing_is_skipped_silently` pass |
| Empty agency lists need confirmation | `test_agency_list_empty_confirmation_needs_a_later_invocation` and `test_empty_agency_list_is_confirmed_only_by_a_later_invocation` pass |
| Missing report blocks the next run | Forced report-write failure gives REPORT_WRITE_FAILED; the next invocation is refused ("has no phase report") with 0 sends |
| 32 state IDs ≠ nationwide | The report's `nationwide_claim` is NONE. Mizoram, Sikkim, Ladakh and Lakshadweep stay UNKNOWN or absent |

## D. Storage and checkpoint safety (brief §6)

| Check | Evidence |
|---|---|
| Preflight before HTTP; ASSUMED sizes need an approval | Probe `Storage`: no approval gives NEEDS_OPERATOR_APPROVAL, refused, 0 sends. A nearly full disk is refused even with approval. Also `test_insufficient_space_*`, `test_uncertain_estimate_*` and `test_preflight_writes_nothing` |
| Every attempt accounted for; crash recovery | Probe case 14; `test_crash_keeps_the_budget_charged_and_resumes_without_repeats`; group U ledger–archive reconciliation |
| Archives immutable; recovery never deletes; recollection needs a new authorization | `test_diagnose_decide_and_recollect_in_a_new_round_without_touching_old_evidence`, `test_a_verified_window_cannot_be_recovered_and_no_action_marks_data_verified` |
| Revisit rounds keep provenance | `test_revisit_rounds_use_their_own_storage_that_both_guards_allow`, plus the T-group round tests |
| Reports reconcile with the ledger | `test_report_accounts_for_every_task_and_attempt`, `test_phase_d_completes_without_re_requesting_probes_and_reports_reconcile_with_the_ledger` |

## E. Historical settings: dates and modes (brief §7)

All of the following tests passed (groups S, W, X):
- `test_date_policy_refuses_running_month_future_and_pre_2020_ranges`
- `test_future_and_running_month_end_dates_are_refused`
- `test_timezone_is_ist_and_the_clock_is_supplied`
- `test_year_boundary`
- `test_recent_segment_is_separate_provisional_and_never_contains_today` (the partial month)
- `test_explicit_range_is_never_shortened` (refused, never clamped)
- `test_verified_export_keeps_manual_and_telemetric_source_values_and_provenance` (modes and units verbatim)
- `test_no_fictitious_requests_or_completions`
- `test_phase_c_probes_establish_availability_from_archived_evidence_only`. NO_DATA_IN_PROBED_WINDOWS says nothing about unprobed months.
- `test_phase_d_completes_without_re_requesting_probes_*`

## F. Sample (brief §8): read-only

| Item | Expected | Observed |
|---|---|---|
| SHA-256 | `ed1730a8…5ae7` | `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7` (before and after) |
| Attempts | 30 | 30 |
| Valid page receipts | 20 | 20 (`VALID`) |
| Windows | 5 VERIFIED_COMPLETE, 3 VERIFIED_EMPTY | 5 / 3 |
| Integrity | none | `errors` table 0, `PRAGMA integrity_check` ok, `verify --profile sample` exit 0 with no issues, warnings or conflicts; budget 30/30 |

No fault was injected into the original. Fault probes used fixtures and one byte copy in a
temporary workspace.

## G. Tests (run sequentially, each once)

| Command | Exit | Result | Warnings | Log |
|---|---|---|---|---|
| Pre-live probe module | 0 | 22 OK | 0 | `probe_prelive_run3.log` |
| Focused groups W X S T J K L M N P R U V | 0 | 328 OK (197 s) | 0 (`-W default`) | `focused_tests.log` |
| `unittest discover -s level1_groundwater/tests` | 0 | 550 OK | 0 | `full_level1.log` |
| `unittest discover -s tools/tests` | 0 | 72 OK | 0 | `full_tools.log` |
| `tools/verify_m0.py` | 0 | RESULT: PASS | — | `verify_m0.log` |
| `tools/verify_m1.py --full` | 0 | RESULT: PASS | — | `verify_m1_full.log` |
| `collect_groundwater.py verify --profile sample` | 0 | PASS | none | `sample_verify.log` |

**Disclosed: first attempts that failed because of this check.**
- The first run of `tools/tests` failed 2 tests, and `verify_m0` returned FAIL. The cause was this
  check's own probe scripts, saved as `.py` under `logs/`, which the M0 rule forbids. They were
  renamed to `*-input.log` / `*.pysrc.log` (the earlier Codex probe convention), and both commands
  were re-run once. The first-attempt logs are kept: `full_tools_first_attempt.log`,
  `verify_m0_first_attempt.log`, `full_exits_first_attempt.txt`.
- The first two probe-module runs (`probe_prelive_run1.log`, `run2.log`) had errors in **the probe
  itself**, not in the implementation:
  - a ledger helper ran before the checkpoint existed;
  - test 16 expected a non-zero exit from a no-op `start`;
  - the fixture's sample budget was 60 rather than the production 30;
  - the retry-storm loop did not advance the fake clock past retry deadlines.

  None of these involved a request beyond the budget. Run 3 is the result.

**Protected hashes:**
- The `data/` tree (156 files) is identical before and after (`data_hashes_before.txt`,
  `data_hashes_after.txt`).
- All 35 code and config files are unchanged (`code_config_hashes_before.txt`):
  - `collector.py` 5d6d1842…
  - `m3_gate.py` 774522c7…
  - `m3_collect.py` 809bd650…
- No `logs/m2test_*` folders are left.
- `M2_GATE_INTEGRATION = False`.
- No authorization register exists.

## H. Defects

**Blocking:** none found.

**Hardening, not blocking (for the independent verifier's judgement):**
- **H1. Config-trust residual on M2 profiles.**
  - `config.validate` accepts any profile names. It only requires that `sample` has a finite
    budget and that no two profiles share a checkpoint.
  - So `collect_groundwater.py discover --config <operator-written file>` with a raised `sample`
    budget **does send requests** (the probe sent 3 of 3, exit 0) with no M3 authorization.
  - The requests stay bounded by the budget in that file, and they go to whatever checkpoint that
    file names. The same is true if `config/groundwater.json` itself is edited.
  - It cannot happen from the repository's current configuration: the sample is exhausted at 30/30,
    `collection` is refused, and other profiles need a positive cumulative budget.
  - Recommended fix (needs a separately authorized change): pin the `sample` profile's budget and
    checkpoint to the reviewed values, or refuse unknown or edited configs (config hash), so that no
    M2 profile can reach India-WRIS outside the M2 sample.
- **H2.** Plain resume does not check archive ownership. This is Revision 7's documented contract:
  `verify`, export and `--revalidate` do check it, as shown in B. An operator runbook should run
  `--revalidate` before any export of an M3 checkpoint.
- **H3.** Throughput, storage and evidence-check timings at nationwide scale are unmeasured (ADR-0014).
  Measure them in Phase C before large Phase D batches.

## I. Exact prerequisites before Phase A (none are met today, by design)

1. Independent verification by a **separate** Claude Code session of M2 Revision 7, ADR-0014 and this
   report, written to `docs/milestone_reports/`. It should rule on H1.
2. The user sets M2 **COMPLETED** (`MILESTONES.md`, `config/project.json`).
3. A reviewed one-line change sets `M2_GATE_INTEGRATION = True` in `level1_groundwater/src/m3_gate.py`.
4. The user sets M3 **IN PROGRESS**, and `verify_m0` passes.
5. The user creates `config/m3_authorizations.json` from
   `M3_phase_A_authorization_draft_rev2.json`, as follows:
   - `M3-A-0001` once, **ACTIVE**;
   - `authorized_by` (a role) and `authorized_date`;
   - `max_requests` 37 (not below 33), `per_run_limit` 20;
   - `record_sha256` recomputed with `m3_collect.py record-hash`, until `matches_recorded: true`.

   If the archived state list has changed, regenerate the draft first.
6. `m3_collect.py status` shows:
   - an empty `live_blockers` list;
   - an empty `missing_reports` list;
   - no `record_problems`.
7. A preflight approval reference, needed because the first run uses ASSUMED sizes. No other
   process may be using `data/checkpoints/groundwater.sqlite`. Record the data-tree hashes before
   the run.

**The documented command (§10) was inspected, not run.** `discover --help` confirms every flag:

```powershell
.\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py discover --phase A --authorization-id M3-A-0001 `
    --max-requests 20 --bytes-per-response 65536 --sidecar-bytes 4096 --reserve-gib 5 `
    --preflight-approval "<reference>"
```

- The command is complete, and no correction is needed.
- The second invocation should use `--max-requests 17` or less: 37 − 20, or the `remaining` value
  shown by `status`.
- Phase A needs at least two invocations, and the cap is 37.
- After the run, perform the checks in procedure §6.

This report activates nothing. Whether to run Phase A is the user's decision, after step 1.
