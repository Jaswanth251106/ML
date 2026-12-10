# Groundwater run 477 — recorded ABANDONED (Level 1, 2026-12-10)

- **Decision:** V3-D7, Option C, approved by Jaswanth (operator) in the Level 1 brief:
  "Record run 477 as ABANDONED in the checkpoint. Do not resume run 477. Do not attempt new groundwater collection.
  Do not retry the 55 unresolved rainfall windows."
- **Recorded at:** 2026-12-10T16:08:41.714280Z (21:38:41 IST), by `tools/level1_abandon_run_477.py --apply`.

## What run 477 was
| Field | Value |
|---|---|
| command | `m3-D:M3-D-NAT-26-RAJASTHAN-C1` (groundwater gap retry, authorization `M3-D-NAT-26-RAJASTHAN-C1`) |
| started_utc | 2026-12-10T04:16:01.995658Z (09:46 IST) |
| status before | `RUNNING`, `ended_utc` NULL |
| owner | lock PID 16052, acquired 2026-12-10T04:16:01Z. That process ended about 09:52 IST, when its session ended. PID 16052 now belongs to an unrelated `conhost.exe` started 20:50 IST (Windows reuses PIDs). |

## What was changed
One row only: `runs.run_id = 477` in `data/checkpoints/groundwater.sqlite`.
- `status`: `RUNNING` → `ABANDONED`.
- `ended_utc`: NULL → `2026-12-10T16:08:41.714280Z`.
- `notes`: the decision text and the pointer to this note.

The change was made in one SQLite transaction (rollback-journal database) after these checks:
- the validated backup `data_backup/20261210T213657+0530/` already held the checkpoint (integrity `ok`, row counts equal);
- the lock owner was not alive (the live PID's process started after the lock was taken);
- the row was still an open `RUNNING` run.

Proof that nothing else changed: every one of the 10 tables was compared with the backup copy (`EXCEPT` in both directions). The only difference is the `runs` row 477.

| | SHA-256 of `groundwater.sqlite` |
|---|---|
| before (= backup source fingerprint) | `c78020b26a39c481…` |
| after | `a1b0286c7cf4c6e0…` |

## What was deliberately not changed
- **Window statuses stay exactly as found**, as collection evidence: IN_PROGRESS 1, PARTIAL 1, PENDING 3,598, RETRY_PENDING 556, REVIEW_REQUIRED 4, SPLIT 5,219, VERIFIED_COMPLETE 24,311, VERIFIED_EMPTY 10,454. Nothing was re-queued, cleared or reclassified.
- Not touched: attempts, pages, errors, status history, the raw archive and the stale `groundwater.sqlite.lock` file.
- The run was not resumed, and no request was sent. The 55 unresolved rainfall windows were not retried.
- The 7 Rajasthan windows that run 477 recovered before it stopped remain in the checkpoint. They are **not** in the pinned export `reconciled_five_state_v1_20261209_v1`, which Step 4 uses unchanged (V3-D7).

## Consequences
- The checkpoint no longer reports an open run. The M3 audit check "run(s) still RUNNING" clears.
- If a groundwater collector is ever started again, it will not resume or close run 477. Any new collection needs a new, explicit operator authorization.
- The pinned export is unaffected. Recovering the remaining gap windows would need a new export version, never an overwrite.
