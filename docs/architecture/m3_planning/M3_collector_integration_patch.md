# M3 integration patch for the M2-owned collector (IR-1, IR-2, IR-3 in `collector.py`)

- **Status:** **APPLIED 2026-12-03 (adapted, stricter)** by the M3 full-implementation session; see
  ADR-0014 for the applied form and its differences (any M3 profile, scope-bound decision, no
  per-invocation-only budgets). `check_collector_patch.py` is **historical**: it applies the
  replacements below to the pre-integration base `c4002fa0…c69c` and cannot run against the applied file.
  The text below is kept unchanged as the record of the proposal.
- **Original status:** EXACT PATCH, NOT APPLIED.
  - `level1_groundwater/src/collector.py` and `level1_groundwater/collect_groundwater.py` are M2-owned.
    M2 Revision 7 is being implemented in a separate session and is not yet verified.
  - The brief's rule applies: "If M2 is still being modified or awaiting verification, document the
    exact integration patch and tests, and leave live execution blocked."
- **Date:** 2026-12-03. **Author:** Claude Code (M3 implementation session).
  **Reviewer:** a separate Claude Code verification session (ADR-0013).
- **Base:** the patch is against `collector.py` as of 2026-12-03 11:49 IST, which Revision 7 had not
  changed. Re-check the anchors before applying.
- **Replaces:** the sketch in `M3_m2_integration_requirements.md` IR-1 to IR-3.
  - IR-4 is applied (`tools/verify_m0.py`, ADR-0012 D6).
  - IR-5 is implemented for the M3-owned path (test group W). Its collector-level part is §4 below.

## 1. Why the collector still needs this
The M3 operator command (`level1_groundwater/m3_collect.py`) already enforces the full gate. However,
the M2 CLI (`collect_groundwater.py`) can still reach India-WRIS with the `collection` profile:
- `collector._client` exempts `collection` from the budget requirement;
- `profiles.collection.request_budget` is `null`;
- `--max-requests` is optional.

Today the only barrier is `collector._gate`: `--authorize-m3` plus **M3 IN PROGRESS** in
`config/project.json`. Consequences:
- **M3 stays NOT STARTED** until this patch is applied and verified. Starting M3 earlier would open an
  unbounded route.
- **Tripwire.** Group W test
  `test_tripwire_flag_and_m3_status_stay_closed_while_the_collector_bypass_exists` fails if
  `M2_GATE_INTEGRATION` becomes True, or M3 becomes IN PROGRESS, while `_client` still has the
  exemption.
- **Status report.** `m3_collect.py status` lists it as a live blocker
  (`collector_integration_applied()`).

## 2. Patch (`level1_groundwater/src/collector.py`)
```diff
@@ imports
+from . import m3_time
@@ class Context
     utc_clock: Callable[[], datetime] | None = None    # injectable for offline tests (retry deadlines)
     monotonic: Callable[[], float] | None = None       # injectable for rate limiter / circuit breaker
+    m3_decision: object | None = None                  # IR-1: an allowed m3_gate.GateDecision, set only by m3_collect
@@ def _client(ctx: Context, cp: Checkpoint, run_id: int, max_requests: int | None) -> WrisClient:
-    if ctx.profile.request_budget is None and max_requests is None and ctx.profile.name != "collection":
-        raise Refused("a request budget is required")
-    return WrisClient(ctx.cfg, cp, ctx.archive(), transport, ctx.profile.request_budget, max_requests, run_id, **kwargs)
+    if ctx.profile.name == "collection":
+        d = ctx.m3_decision
+        if d is None or not getattr(d, "allowed", False) or not (getattr(d, "max_sendable", 0) > 0
+                                                                 and getattr(d, "checkpoint_ceiling", 0) > 0):
+            raise Refused("IR-1: 'collection' requests need an allowed M3 gate decision with a positive budget; "
+                          "use level1_groundwater/m3_collect.py")
+        return WrisClient(ctx.cfg, cp, ctx.archive(), transport, d.checkpoint_ceiling, d.max_sendable, run_id, **kwargs)
+    if ctx.profile.request_budget is None and max_requests is None:
+        raise Refused("a request budget is required")
+    return WrisClient(ctx.cfg, cp, ctx.archive(), transport, ctx.profile.request_budget, max_requests, run_id, **kwargs)
@@ def cmd_discover(ctx: Context, states, districts, max_requests, include_openapi=False, import_legacy=None, authorize_m3=False) -> dict:
     _gate(ctx, authorize_m3)
+    if ctx.profile.name == "collection":
+        # IR-2: nationwide discovery runs only through the resumable M3 driver (m3_discovery.run_phase),
+        # which m3_collect.py calls after the gate; no state list is re-requested, scope comes from the record.
+        raise Refused("IR-2: 'collection' discovery runs only through `m3_collect.py discover --phase A|B`")
@@ def cmd_plan(ctx, states, districts, agencies, explicit_pairs, start, end, include_unverified, dry_run, authorize_m3=False):
     col = ctx.cfg.collection
-    s = date.fromisoformat(start) if start else ctx.cfg.start_date()
-    e = min(date.fromisoformat(end), ctx.today) if end else ctx.cfg.end_date(ctx.today)
+    if ctx.profile.name == "collection":
+        # IR-3: historical bulk through the last complete month (IST); an explicit later end is refused,
+        # never clamped; the running month belongs to revisit rounds.
+        try:
+            seg = m3_time.collection_segments(_now(ctx), date.fromisoformat(start) if start else None,
+                                              date.fromisoformat(end) if end else None)
+        except m3_time.DatePolicyError as exc:
+            raise Refused(f"IR-3: {exc}") from exc
+        bulk = seg["segments"][0]
+        s, e = date.fromisoformat(bulk["start"]), date.fromisoformat(bulk["end_inclusive"])
+    else:
+        s = date.fromisoformat(start) if start else ctx.cfg.start_date()
+        e = min(date.fromisoformat(end), ctx.today) if end else ctx.cfg.end_date(ctx.today)
@@ def cmd_collect(ctx, command, max_requests, filters, limit_windows, dry_run, authorize_m3=False, ...):
     _gate(ctx, authorize_m3)
+    if ctx.profile.name == "collection" and not dry_run and ctx.m3_decision is None:
+        # Data phases C/D are not wired yet (manifest scope_id path); _client refuses as well (defence in depth).
+        raise Refused("IR-1: 'collection' data requests need an M3 phase C/D gate decision (not yet available)")
```

**Notes.**
- `cmd_plan` writes windows only, and sends nothing. The date policy makes its window ends match the M3
  manifest (`m3_planning.build_manifest`, `LAST_COMPLETE_MONTH`).
- `_now(ctx)` already exists (`collector.py:96`).
- `m3_time` imports nothing from the collector, so there is no import cycle.

`collect_groundwater.py` needs no change. The `collection` profile now refuses in `_client`,
`cmd_discover` and `cmd_collect`, and the help text for `--authorize-m3` stays true.

### Offline proof that the patch works (the file itself is untouched)
`docs/architecture/m3_planning/check_collector_patch.py` applies exactly these replacements **in memory**
to the current `collector.py` and loads the result as a separate module. It then runs five checks
against fake transports in a temporary workspace with M3 IN PROGRESS:
- `discover`, `start` and `resume` with `collection` and no decision are refused, with 0 requests;
- the client takes both budgets from the decision (ceiling 7, invocation 3);
- refused or zero-budget decisions build no client;
- the sample profile still gets its own budget (30/5);
- `plan` refuses a running-month end and a pre-2020 start;
- the integration detector recognises the patched client.

The script also confirms that the SHA-256 of `collector.py` is identical before and after. Result on
2026-12-03 (`logs/m3_integration/collector_patch_check.log`): 5/5 OK, file unchanged (`c4002fa0…c69c`).

```powershell
.\.venv\Scripts\python.exe -B docs\architecture\m3_planning\check_collector_patch.py
```

## 3. After applying
1. `m3_collect.collector_integration_applied()` becomes True: `_client` mentions `m3_decision` and the
   exemption is gone.
2. The tripwire in group W then allows M3 IN PROGRESS. `M2_GATE_INTEGRATION` stays False until the
   separate verification session approves this patch together with group W (ADR-0012 D8).
3. Data phases C and D stay refused until the manifest/`scope_id` path is designed. Phase A and B
   discovery need only the M3 command.

## 4. IR-5 tests for the M2 owner (add to the M2 suite with the patch)
```python
class CollectionProfileIntegrationTests(unittest.TestCase):        # e.g. tests/test_x_collector_m3_integration.py
    def setUp(self):
        self.ws = Workspace(self, budget=30)
        self.ws.set_m3("IN PROGRESS")                    # the M2 _gate passes; the new checks must still refuse
        self.fake = FakeWris(masters=registry_masters())

    def ctx(self, decision=None):
        return col.Context(self.ws.cfg, self.ws.cfg.profile("collection"), transport=self.fake, today=TODAY,
                           project_config=self.ws.project_cfg, sleep=no_sleep, m3_decision=decision)

    def test_collection_without_a_decision_is_refused_before_any_request(self):
        for call in (lambda c: col.cmd_discover(c, [], [], 5, authorize_m3=True),
                     lambda c: col.cmd_collect(c, "start", 5, {}, None, False, authorize_m3=True),
                     lambda c: col.cmd_collect(c, "resume", 5, {}, None, False, authorize_m3=True)):
            with self.assertRaises(col.Refused):
                call(self.ctx())
        self.assertEqual(self.fake.calls, [])

    def test_collection_client_takes_both_budgets_from_the_decision(self):
        d = gate.GateDecision(allowed=True, reasons=(), phase="C", authorization_id="T", checkpoint="x",
                              max_sendable=3, checkpoint_ceiling=7)
        with Checkpoint(self.ws.cfg.profile("collection").checkpoint_path, profile="collection") as cp:
            client = col._client(self.ctx(d), cp, cp.start_run("t", "collection", "", "", "", {}), None)
        self.assertEqual((client.profile_budget, client.invocation_budget), (7, 3))

    def test_refused_and_unallowed_decisions_never_build_a_client(self):
        for d in (None, gate.GateDecision(allowed=False, reasons=("x",), phase="C", authorization_id="T", checkpoint="x"),
                  gate.GateDecision(allowed=True, reasons=(), phase="C", authorization_id="T", checkpoint="x")):
            with Checkpoint(self.ws.cfg.profile("collection").checkpoint_path, profile="collection") as cp, \
                    self.assertRaises(col.Refused):
                col._client(self.ctx(d), cp, 1, 1000)

    def test_plan_end_policy_for_collection_refuses_instead_of_clamping(self):
        c = self.ctx()
        c.utc_clock = lambda: datetime(2026, 12, 3, 6, tzinfo=timezone.utc)
        with self.assertRaises(col.Refused):
            col.cmd_plan(c, ["Alpha"], [], [], [], None, "2026-12-02", False, True)
        out = col.cmd_plan(c, ["Alpha"], [], [], [], None, None, False, True)     # dry run: ends 2026-11-30

    def test_sample_profile_is_unchanged(self):
        ...  # groups A-R, U and the Revision 7 group stay green without modification
```
After applying, run the whole collector suite, the tools suite (the group W tripwire then reports IR-1
as applied), `verify_m0`, `verify_m1 --full` and the sample `verify`.
