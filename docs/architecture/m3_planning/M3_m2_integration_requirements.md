# M3 ⇄ M2 integration requirements (proposed interface; M2-owned code is not changed)

- **Status:** PROPOSAL. Live M3 execution stays **BLOCKED** until every item below is applied by the
  M2 owner, M2 is COMPLETED, and Codex has verified the change.
- **Date:** 2026-12-02. **Author:** Claude Code (M3 owner). **Reviewer:** OpenAI Codex.
- **Enforcement today:** `level1_groundwater/src/m3_gate.py` keeps `M2_GATE_INTEGRATION = False`. Every
  gate decision therefore ends with `BLOCKED_BY_M2_INTEGRATION`, whatever else is true. The M3
  discovery driver (`m3_discovery.run_phase`) refuses to run without an allowed decision and an
  injected transport.
- **Brief constraint:** "If a necessary correction affects M2-owned code, document the required
  interface and proposed patch instead of modifying it." This document is that interface.

## Why the M3 gate alone is not enough
The M3 modules enforce budgets for **their own** requests. However, the M2 CLI
(`collect_groundwater.py`) can still reach India-WRIS with the `collection` profile, which bypasses
the gate:

| ID | Gap in M2-owned code | Effect |
|---|---|---|
| PL-2 | `collector._client` exempts the `collection` profile from the "budget required" check. `profiles.collection.request_budget` is `null` and `--max-requests` is optional. | A `collection` run with `--authorize-m3` and M3 IN PROGRESS would have **no ledger limit**. |
| PL-3 | `collector.cmd_discover` re-requests the state list on every invocation. It fetches agency lists only for named districts and stops at the first failure. | Repeated requests, districts skipped, failures end the phase. |
| PL-7 | `collection.end_date` is `"today"` (`config.end_date`, `collector.cmd_plan`). | Bulk windows can be open-ended in the running month. |

## Required interface
### IR-1 — budget-gated client for the `collection` profile (PL-2)
In `collector._client` (or a wrapper used by every command that sends requests with the
`collection` profile):
1. Remove the `ctx.profile.name != "collection"` exemption. A missing budget is refused for every
   profile.
2. For `collection`, require `--authorization-id ID` and a positive `--max-requests N`.
   Call `m3_gate.evaluate(...)` with:
   - the phase;
   - the planned tasks (discovery) or the manifest `scope_id` (data);
   - `config/project.json`;
   - a `m3_preflight.preflight(...)` result.

   Refuse unless `decision.allowed`.
3. Build `WrisClient(..., profile_budget=decision.checkpoint_ceiling, invocation_budget=decision.max_sendable, ...)`
   and start the run with `command=decision.run_tag` (`m3-<phase>:<authorization ID>`). The gate
   attributes spending by this tag.
4. `profiles.collection.request_budget` may stay `null` in `config/groundwater.json`: the cumulative
   ceiling comes from the durable register `config/m3_authorizations.json`, never from a default.
   `null` must never mean unlimited.

Proposed patch (sketch for the M2 owner):
```diff
 def _client(ctx: Context, cp: Checkpoint, run_id: int, max_requests: int | None) -> WrisClient:
     transport = ctx.transport or urllib_transport(ctx.cfg.source["allowed_hosts"])
@@
-    if ctx.profile.request_budget is None and max_requests is None and ctx.profile.name != "collection":
-        raise Refused("a request budget is required")
-    return WrisClient(ctx.cfg, cp, ctx.archive(), transport, ctx.profile.request_budget, max_requests, run_id, **kwargs)
+    if ctx.profile.name == "collection":
+        decision = getattr(ctx, "m3_decision", None)          # set by the CLI from m3_gate.evaluate(...)
+        if decision is None or not decision.allowed:
+            raise Refused("collection requests need an allowed M3 gate decision (authorization ID, positive "
+                          "--max-requests, durable register, scope, budget, milestones, disk preflight)")
+        return WrisClient(ctx.cfg, cp, ctx.archive(), transport, decision.checkpoint_ceiling,
+                          decision.max_sendable, run_id, **kwargs)
+    if ctx.profile.request_budget is None and max_requests is None:
+        raise Refused("a request budget is required")
+    return WrisClient(ctx.cfg, cp, ctx.archive(), transport, ctx.profile.request_budget, max_requests, run_id, **kwargs)
```
The `start_run` calls of `cmd_collect` and `cmd_discover` would use `decision.run_tag` as `command`
for the `collection` profile.

### IR-2 — discovery through the resumable driver (PL-3)
`cmd_discover` with the `collection` profile delegates to `m3_discovery.run_phase(ctx, decision,
phase, project_cfg)`. The driver provides:
- one request per task per invocation;
- no state-list repeat once it is verified;
- agency lists per district ID, including padded or duplicate names;
- failures recorded, with the phase continuing;
- stops on rate limit, unknown response or authentication errors;
- out-of-scope work deferred.

The `sample` profile keeps today's behaviour.

### IR-3 — date policy (PL-7)
For the `collection` profile, the plan end is `m3_time.collection_end(now)`: the last day of the last
complete month in IST. An explicit `--end` after that day is refused, not clamped. The `"today"`
policy stays available for the `sample` profile only. This needs no change to `config/groundwater.json`.

### IR-4 — verify_m0 allowance (PL-5)
See `M3_verify_m0_path_allowance_proposal.md`. It is a shared verifier and its owner applies the
change.

### IR-5 — tests the M2 owner adds
- `collection` without a decision is refused before any request, for:
  - `discover`;
  - `start`;
  - `resume`.
- `collection` with a decision sends at most `decision.max_sendable` requests, and its runs carry the
  tag.
- The `sample` profile is unaffected. M2 tests A–R stay green.

## When live execution may be unblocked
1. M2 is COMPLETED after Codex verification.
2. IR-1 to IR-5 are applied by the M2 owner and verified by Codex.
3. The user starts M3, and verify_m0's allowance is applied and reviewed.
4. Only then does the M3 owner set `M2_GATE_INTEGRATION = True`. That is a reviewed one-line change
   with its own decision-record entry.
5. A Phase A record is made ACTIVE by the user, as described in `M3_phase_A_authorization_request.md`.
