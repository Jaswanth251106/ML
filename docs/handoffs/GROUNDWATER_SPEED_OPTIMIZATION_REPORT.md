# Groundwater Speed Optimization Report

Date: 2026-12-05. Implementation session. Status: **REVIEW PENDING. Fixes staged and tested, NOT applied to the live
collector.**

## 1. Architecture
`collect_nationwide.py` (long-running) starts `m3_collect.py collect` once per 200-request batch, which: rebuilds the
authorization scope, runs gate and preflight checks, collects (0.5 requests/s, one worker), then writes the run report
in the same process. `verify` runs every 10 batches and when the runner stops. Checkpoint:
`data/checkpoints/groundwater.sqlite` (47 MB, rollback journal).

## 2. Measured baseline (live, before any change)
| Metric | Run 87 | Run 88 |
|---|---:|---:|
| Batch wall time (launch to exit) | 1,450 s | 1,602 s |
| of which request phase | 427 s | 494 s |
| of which report after run end | 961 s | 769 s |
| Successful requests/hour | 497 | 450 |
| Windows resolved/hour (distinct, verified or empty) | 132 | 263 |
| Records retrieved/hour | 436,000 | 50,000 |
| Median / mean API latency | 1.09 / 1.19 s | 0.42 / 0.54 s |
| Idle between batches | 1 s | 3 s |

- Records/hour depends mostly on which districts are in the batch, so it is not a speed measure.
- "Records retrieved" is not a count of new unique observations; uniqueness was not measured.
- Timeouts, whole ledger: 32 of 13,808 attempts, plus 1 connection reset (0.2%). No HTTP 429.
- Worker memory 113-154 MB. Free RAM seen between 0.6 and 2.0 GiB, below the preferred 2 GiB.
- `verify` took 1,779 s and 2,292 s in the latest runs (78 s early on). At 1 per 10 batches that is about 3-4 minutes per
  batch at the current size.
- Runs 87-88 overlapped this session's offline profiling and tests, which may have slowed them somewhat. Report latency
  in earlier runs was about 100 s (runs 55-68), before 18,315 windows were registered for three more states.

## 3. Root causes
1. **Run report: quadratic query.** `_scope_status` ran a recursive query per scope window over
   `windows.parent_window_id`, which has no index (8,610 windows against 35,244 rows).
2. **Scope rebuild: reads every archived body.** `build_scope` opened 11,381 response files only to fill
   `acquisition_modes_observed`, which `collect` and `data-report` do not use.
3. **Missing reports (runs 82, 83).** The report is written after the run is closed in the checkpoint. A process that
   ends in that window leaves a closed run without a report. The window had grown to 13-16 minutes. The checkpoint
   shows the runs ended cleanly; what ended the processes is **not established** (no log of it).
4. **A bug in today's earlier recovery code.** `data-report` exits with the run's outcome class (4 for
   `BUDGET_EXHAUSTED`), but the runner continued only on exit 0. It would write the report and then stop. Its test
   mocked exit 0.

## 4. Fixes (staged in `data/interim/gw_speed/staging`)
| File | Change |
|---|---|
| `level1_groundwater/src/m3_data.py` | `_scope_status` reads the window tree once (`_window_tree`, `_tree_leaves`). No schema or index change. |
| `level1_groundwater/m3_collect.py` | `collect` and `data-report` call `build_scope` with `raw_dir=None`. The separate discovery-evidence check still reads the archive. |
| `level1_groundwater/collect_nationwide.py` | `report_valid` + `ensure_report`: reuse a valid report, generate once for a closed run, judge success by the file (phase, authorization, run ID, status), write it right after a batch that lacks one, stop if it cannot be produced. Runs still marked running are not auto-reported. |

One behaviour difference: the scope rows built by these two commands now carry no observed acquisition modes. Window
IDs and `scope_id` are unaffected. Source and run semantics, gate, ledger, caps and rate are unchanged.

## 5. Measured effect (offline, same checkpoint snapshot)
| Step | Before | After |
|---|---:|---:|
| `_scope_status`, 8,610 windows | 401.6 s | 0.4 s (output digest identical) |
| `build_scope` | 48 / 156 / 242 s in three runs | 2.9-3.1 s per state |
| `scope_id` equals the authorization record | - | yes, all four states |

The three old `build_scope` timings vary with machine load. **End-to-end live throughput after the change is
UNMEASURED.**

## 6. Tests
- `level1_groundwater/tests`, same sandbox layout: original 579 tests, patched 583; both have the same 1 failure and
  3 errors. The errors need the M2 sample database, which the sandbox lacks. The failure is a "no subprocess" rule that
  `collect_nationwide.py` already breaks. Not verified in the live tree.
- New: pause-exit recovery for runs 82 and 83, no-report stop, valid-report reuse, invalid report rejected, tree query
  equals recursive query with splits. NWDP manifest: 2 tests, pass.
- **Not newly tested:** duplicate-runner lock, ledger atomicity, rate limiting, budgets, circuit breaker, cooldown,
  crash recovery (existing suite only); state-scheduling fairness (no scheduling code was written); queue handover and
  the apply script (check mode only).

## 7. Batch size, SQLite, concurrency
- Every record has `per_run_limit` 200. A larger batch needs new authorization records. After the fix the fixed
  overhead per batch is small, so the main remaining gain would be fewer `verify` runs. Not recommended now.
- `verify_every_invocations` (10) was left alone; it is a safety control. Changing it is an operator decision.
- No write settings, transactions or indexes changed. Window selection costs 0.1-0.5 s, inside the 2 s pacing interval.
- One worker is kept.

## 8. Four-state scheduling
The runner finishes one authorization before the next, so Odisha, Rajasthan and Tamil Nadu wait for Madhya Pradesh
(11,220 requests left at run 89's start, about 56 batches). It has no round-robin.
**Option needing your decision, no code:** at the same restart, reorder `queue` in
`config/groundwater_four_state_queue.json` to Odisha, Rajasthan, Tamil Nadu, Madhya Pradesh. Authorizations and caps do
not change. True round-robin would need new, separately reviewed code. Priority by assessment unit and year was not
analysed.

## 9. Forecast (estimates, not measurements)
| State | Pending windows | Requests per resolved window so far | Estimated requests | Cap remaining |
|---|---:|---:|---:|---:|
| Madhya Pradesh | 6,013 | 2.37 | ~14,300 | 11,420 (at snapshot) |
| Odisha | 5,164 | 1.99 | ~10,300 | 13,000 |
| Rajasthan | 7,980 | 2.41 | ~19,200 | 20,100 |
| Tamil Nadu | 5,401 | 2.72 | ~14,700 | 13,800 |

- **Madhya Pradesh and Tamil Nadu may exhaust their caps** before finishing; continuation authorizations would be needed.
  The ratios for the other three states come from small samples.
- About 50,000-60,000 requests, so at least 28-33 hours of pacing at 0.5/s.
- With retries, verification and per-batch overhead: roughly **40-60 hours of uninterrupted running after the fix**,
  against well over 100 hours at the current batch time. Both are extrapolations.
- NWDP removes no requests today (see the reuse report).

## 10. Remaining bottlenecks
Pacer (by design), `verify` duration (not profiled), low RAM, Madhya Pradesh-first ordering.

## 11. Process state at writing
Groundwater runner PID 28208 (run 89 started 11:42 IST) and rainfall PID 6104 were left running. ET not restarted.

## 12. Applying the fixes (controlled handover, your decision)
```powershell
# 1. ask the runner to stop at the next batch boundary; it then runs verify (about 30 min) and exits
New-Item -ItemType File logs\groundwater_nationwide\STOP
# 2. when no collect_nationwide / m3_collect process remains: check, then apply
.\.venv\Scripts\python.exe -B data\interim\gw_speed\apply_to_live.py
.\.venv\Scripts\python.exe -B data\interim\gw_speed\apply_to_live.py --apply
# 3. test, then resume with the same command as before
.\.venv\Scripts\python.exe -B -m unittest discover -s level1_groundwater/tests -t .
.\.venv\Scripts\python.exe -B level1_groundwater\collect_nationwide.py --queue config\groundwater_four_state_queue.json
```
The script refuses if a collector is alive or a target file has changed. Rollback: copy the three files in
`data/interim/gw_speed/original/` back.

**Until applied:** if the live runner meets a missing report, it writes it and then stops; running the same command again
continues.

## 13. Not done
- `MILESTONES.md` and `config/project.json` were not edited (a runner is active and reads them).
- Nothing committed. Independent verification of these changes is outstanding.
- No new dependency.

## 14. Update 2026-12-05 12:17 IST: applied and running (supersedes "not applied" above)
- The user stopped the collectors and asked for collection to proceed. The fixes were applied with `apply_to_live.py`.
- Live tree: 87 tests in five modules ran; the only 2 errors were module teardown guards tripped because the test log
  itself had been written under `data/`. The full suite was not rerun in the live tree.
- Run 89 had no report; `data-report` wrote it in 6 s.
- Groundwater (PID 37300) and rainfall (PID 38440) restarted with the same commands, detached, logs
  `stdout_20261205T120934.log` / `stderr_...` in each log folder. State order unchanged.
- First live batch (run 90): 12:09:36 to 12:16:35 = 419 s for 200 requests, about 1,720 requests/hour, against
  1,450-1,602 s (450-500/hour) for runs 87-88. One batch only, and it excludes the periodic `verify`.
