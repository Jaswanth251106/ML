# Handoff Report — Collection pipeline (groundwater → rainfall → ET orchestration)

## 1. Summary
- **Scope:** coordination of the existing Level 1, 2 and 3 collectors for Madhya Pradesh, Odisha, Rajasthan
  and Tamil Nadu (user brief of 2026-12-03). The brief adds no new milestone.
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date:** 2026-12-03 (+05:30)
- **Resulting status:** orchestrator implemented and tested offline.
  - No live request was sent.
  - No approval was set.
  - The pipeline has not been started.
  - `MILESTONES.md` and `config/project.json` are unchanged, because the running groundwater gate reads
    `project.json`.

## 2. Files created
| Path | Purpose |
|---|---|
| `collection_pipeline.py` | The controller: `--run`/`--resume`, `--status`, `--approval-request`, `--approve`, `--retry-blocked` |
| `config/collection_pipeline.json` | Paths, real collector commands, polling, restart policy, groundwater read-only criteria |
| `tools/tests/test_collection_pipeline.py` | 15 offline tests (the 9 required scenarios plus 6 guards) |
| `tools/tests/pipeline_fake_collector.py` | Fake collector process (fixture files only, no network) |

Runtime outputs are created only by `--run`:
- `data/audit/aquaviz_collection_pipeline.json`
- `data/audit/aquaviz_collection_final_summary.json`
- `logs/collection_pipeline/`: `pipeline.lock`, `pipeline.log`, and per-launch `*.stdout.log` / `*.stderr.log`

No groundwater, rainfall or ET collector file was modified. No new dependency was added (standard library only).

## 3. Behaviour
- **Groundwater** is read-only. It is never started, stopped or signalled. It counts as FINISHED only when
  all of these hold:
  - `runner_state` is `QUEUE_FINISHED`;
  - no live writer exists: no runner PID, no `runner.lock` PID and no matching process;
  - every selected state is `COMPLETE` or `COMPLETE_WITH_UNRESOLVED` with 0 pending windows;
  - `blocker` is null;
  - `groundwater_nationwide_summary.json` is newer than the progress file.

  Anything else counts as RUNNING or STOPPED_INCOMPLETE. This covers a vanished PID with no recorded end, a
  budget-exhausted queue, STOPPED_BLOCKER and missing finalize outputs.
- **Rainfall, then ET:** each is launched with its own CLI, only when all of these hold:
  - its predecessor is FINISHED (and groundwater too, for ET);
  - the queue holds `approved: true` with `approved_by` and `approved_on`;
  - no collector of that kind is running (lock PID or process scan);
  - free disk is at least 10 GiB for rainfall or 5 GiB for ET;
  - the checkpoint passes `PRAGMA quick_check` (read-only).

  The collectors keep their own guards as well.
- **FINISHED for rainfall or ET:** the collector's progress says `FINISHED`, and its final summary is newer than
  that progress, has `unattempted_or_retryable_windows == 0`, a resolved dataset code, and no pending or failed
  discovery task. Documented unresolved windows are allowed.
- **Restart policy:**
  - Resumes after INTERRUPTED, after STOPPED_SOURCE_UNAVAILABLE (with a 30-minute delay) and after an incomplete
    finish.
  - Never resumes after BLOCKED_SOURCE_CONTRACT, STOPPED_AUTH_REQUIRED, STOPPED_DISK_SPACE, STOPPED_REQUEST_LIMIT,
    NOT_APPROVED, or exit 2 or 4.
  - Three consecutive runs with no checkpoint progress produce a blocker.
  - A recorded blocker is retried only with `--retry-blocked`.
- **Stopping:** STOP file or Ctrl+C. The stop is forwarded through the collector's own STOP file, and the
  collector stops at a request boundary.
- **Adoption:** a controller restarted while its collector still runs only monitors that collector.
- **Single controller:** a second controller is refused by `pipeline.lock`.

## 4. Commands executed
```text
collection_pipeline.py --status                     -> GW RUNNING (PID 27900); rainfall/ET NOT STARTED, approval required; nothing written
unittest tools.tests.test_collection_pipeline       -> Ran 15 tests, OK (first run: 1 fixture bug fixed in the test)
collection_pipeline.py --approve rainfall           -> REFUSED (no --approved-by), exit 2, queue unchanged
tools\verify_m0.py                                  -> only the existing groundwater-only FAIL; all sources compile
```

## 5. Blockers
None for the implementation. Before live rainfall or ET collection:
- groundwater must reach FINISHED;
- the operator must approve (`--approval-request` prints the request).

## 6. Open points for the independent review
- Whether the groundwater FINISHED criteria above match the M3 owner's definition. In particular, a
  budget-exhausted state blocks the pipeline until a user decision.
- The rainfall and ET request and storage estimates in the approval request are rough. They are scaled from the
  Tamil Nadu legacy archive in the M1 audit.

---

## 7. Parallel mode (2026-12-04): rainfall and ET alongside groundwater

**Status: REVIEW PENDING.** This was implemented and tested offline only. No live request was sent, and neither
approval flag was set.

### 7.1 What changed, and what did not
- **Dropped in parallel mode, and only there:** the predecessor ORDER (rainfall waits for groundwater; ET waits
  for both).
- **Kept for every launch:**
  - the dataset's approval;
  - the operator's acceptance of `config/collection_parallel.json`, bound to its sha256;
  - the source-safety gate;
  - disk and RAM reserves;
  - checkpoint `quick_check`;
  - each collector's own lock, checkpoint, contract checks, retries, outage cool-down and disk reserve.
- **Sequential mode:** remains the default (`"mode": "sequential"` in `config/collection_pipeline.json`). Its 15
  tests pass unchanged.
- **Groundwater:** not modified, started, stopped or signalled. Its code, queue, checkpoint, authorizations and
  lock are untouched.

### 7.2 Files
| File | Change |
|---|---|
| `collection_parallel/__init__.py`, `procs.py` | new: neutral package; Win32-safe PID checks, process scan, free RAM |
| `collection_parallel/shared_pacer.py` | new: cross-process India-WRIS pacer (byte-range file lock + slot reservation; shared overload cool-down) |
| `collection_parallel/source_gate.py` | new: read-only gate (approval, acceptance hash, groundwater ceiling and observed rate, overload signals, disk, RAM) |
| `config/collection_parallel.json` | new: traffic policy (what the operator accepts), groundwater monitor paths, reserves, pacer files |
| `config/collection_pipeline.json` | `mode` (default sequential) and a pointer to the parallel config |
| `collection_pipeline.py` | `--mode`; `ParallelPipeline` (two concurrent children, adoption, per-dataset blockers); parallel status; combined approval request; `--approve ... --mode parallel` |
| `level2_rainfall/collect_rainfall.py`, `level3_evapotranspiration/collect_et.py` | `--parallel`: the gate replaces the predecessor wait; pacer passed to the client; `STOPPED_SOURCE_SAFETY` (exit 8) |
| `level2_rainfall/src/rainfall_client.py`, `level3_evapotranspiration/src/et_client.py` | optional `shared_pacer`: one slot per attempt, overload reported on TRANSIENT 429/5xx/Retry-After; `None` = unchanged behaviour |
| `tools/tests/test_parallel_collection.py`, `tools/tests/pipeline_fake_collector.py` | 32 new offline tests; the fake accepts `--parallel`, honours its lock, uses the real gate and pacer |

### 7.3 Request pacing: what is enforced and what is not
Every India-WRIS endpoint is counted against one budget.
- **Groundwater:** at most 0.5 req/s (`config/groundwater.json`). Its own `RateLimiter.wait()` runs before every
  attempt, and there is one writer at a time. The gate reserves this always, so a groundwater restart can never
  push the total over the ceiling between gate refreshes.
- **Rainfall and ET together:** at most `min(new_traffic_max_rps, combined_ceiling_rps - groundwater)`, which is
  0.5 req/s under the proposed policy. The shared pacer enforces this across both processes.
- **Combined bound:** at most 1.0 req/s.
- **No single global limiter exists.** Groundwater does not take part in the shared pacer, and it was not modified
  to join it. The bound is the sum of two independently enforced limits.
- **The ceiling is a policy, not a source limit.** India-WRIS publishes no rate limit known to the project. The
  1.0 req/s ceiling (twice the single-collector policy) is a proposal the operator must accept explicitly.
- **Observed groundwater rate:** read from the runner's batch log lines, with no checkpoint access. If it exceeds
  its own ceiling (×1.1), new traffic is refused: there would be unexplained traffic.
- **Overload:** HTTP 429/5xx, application 429/503 or Retry-After from rainfall or ET pauses both: 60 s, doubling up
  to 1,800 s, never shorter than Retry-After. Groundwater CIRCUIT_OPEN, rate limiting or a deferred Retry-After in
  its progress file pauses new traffic for 600 s.
- **No-data envelopes never count as overload:** HTTP 200 with statusCode 500 is classified EMPTY or NO_DATA_ET.

### 7.4 Operating procedure (PowerShell, from `E:\classification`)
1. **Approve once** (operator only):
   ```powershell
   .\.venv\Scripts\python.exe -B collection_pipeline.py --approval-request --mode parallel
   .\.venv\Scripts\python.exe -B collection_pipeline.py --approve rainfall et --mode parallel --approved-by "NAME"
   ```
2. **Terminal 1, groundwater:** keep its own runner, and never start a second copy. To watch it:
   `... collect_nationwide.py --queue config\groundwater_four_state_queue.json --status`
3. **Terminal 2, rainfall:**
   `.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --parallel`
4. **Terminal 3, ET:**
   `.\.venv\Scripts\python.exe -B level3_evapotranspiration\collect_et.py --queue config\et_four_state_queue.json --parallel`
5. **Or one controller instead of terminals 2 and 3:**
   `.\.venv\Scripts\python.exe -B collection_pipeline.py --run --mode parallel` (`--resume` behaves the same).
   - A collector already running from a terminal is adopted (monitored), never duplicated.
   - The controller does not need to stay running for manually started collectors.
   - A manual command while the controller's child runs exits 6 (lock held).
6. **Status:** `.\.venv\Scripts\python.exe -B collection_pipeline.py --status --mode parallel`
7. **Stop:**
   - one collector: create `logs\rainfall_collection\STOP` or `logs\et_collection\STOP`;
   - the controller and its children: create `logs\collection_pipeline\STOP`, or press Ctrl+C once.

   Rerun the same command to resume from that collector's own checkpoint.

### 7.5 Tests (offline)
- `tools.tests.test_parallel_collection`: 32 tests, OK (about 16 s). They cover the gate, the pacer across real
  processes, the client hooks, the real CLIs refusing before any request, and controller behaviour.
- **Unchanged suites:** the sequential pipeline, rainfall and ET suites (48 tests) all pass.
- **Real-project checks:**
  - `groundwater.sqlite` was not written (last write 08:06, before this work);
  - no `level1_groundwater` file changed;
  - both approvals are still `false`;
  - no rainfall or ET checkpoint, and no pacer state, was created.

### 7.6 Blockers and open points
1. **Groundwater is not collecting.** The runner restarted at 10:32 IST (PID 24824). The gate refused its first
   batch: "run 69 of M3-D-NAT-18-MADHYA-PRADESH has no data report". Run 69 was cut off by the earlier interruption.
   The runner is in its stop sequence (`verify`). Under this brief's rule (do not restart or change groundwater),
   nothing was done. Recovery is the operator's decision: the existing `m3_collect.py data-report --phase D
   --authorization-id M3-D-NAT-18-MADHYA-PRADESH --run-id 69`, then the usual runner command.
2. **The rainfall and ET approvals and the parallel acceptance are not given.**
3. For review:
   - is a combined ceiling of 1.0 req/s acceptable without a published India-WRIS limit?
   - the observed-rate check uses batch-level log lines, which give an average per batch, not per request.
