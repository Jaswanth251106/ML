# Groundwater continuation authorizations, 2026-12-05

Implementation session. Independent review pending.

**Approval:** the user chose "Approve with margin" for extra requests at the same speed, states and dates, added while
collection keeps running.

| Record | Added cap | Parent cap | Estimated shortfall at approval |
|---|---:|---:|---:|
| M3-D-NAT-23-ODISHA-C1 | 5,000 | 13,000 | ~2,200 |
| M3-D-NAT-26-RAJASTHAN-C1 | 3,000 | 20,100 | ~300 |
| M3-D-NAT-27-TAMIL-NADU-C1 | 5,000 | 13,800 | ~2,700 |

Shortfalls are estimates from requests per resolved window so far.

- Each record copies its parent's scope, scope ID (recomputed and matched), per-run limit 200, checkpoint and endpoint.
- Each is queued directly after its parent in the three-state and four-state queues.
- Applied with `data/interim/gw_speed/add_continuations_20261205.py` while the runner was active (atomic replace).
  Previous register and queues: `logs/groundwater_nationwide/*_before_continuation_*.json.log`.
- All three records pass `m3_gate.validate_record`. No continuation batch has run yet.
- The runner's state table shows the `-C1` record's usage for a state, not the sum of parent and continuation.
- Madhya Pradesh has no continuation record.
- `MILESTONES.md` and `config/project.json` were not edited. Nothing committed.

## Madhya Pradesh, 2026-12-07
- User message: "approve 2000 for MP". Added `M3-D-NAT-18-MADHYA-PRADESH-C1`, cap 2,000, parent cap 21,200, same scope,
  per-run limit 200 and rate. Estimated shortfall at approval: about 800.
- Queued directly after the parent. Madhya Pradesh was also moved into the three-state queue after Rajasthan the same day.
- Script: `data/interim/gw_speed/add_continuation_mp_20261207.py`. Independent review pending. Nothing committed.
