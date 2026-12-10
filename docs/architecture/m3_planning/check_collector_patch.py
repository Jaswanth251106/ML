"""Apply the documented IR-1/2/3 collector patch IN MEMORY and exercise it offline (the file is never changed).

Run from E:\\classification:  .venv\\Scripts\\python.exe -B <this file>
"""
import sys

sys.dont_write_bytecode = True
import hashlib
import json
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r"E:\classification")
sys.path.insert(0, str(ROOT))
SRC = ROOT / "level1_groundwater/src/collector.py"
before = hashlib.sha256(SRC.read_bytes()).hexdigest()
text = SRC.read_text(encoding="utf-8")

REPLACEMENTS = [
    ("    monotonic: Callable[[], float] | None = None       # injectable for rate limiter / circuit breaker\n",
     "    monotonic: Callable[[], float] | None = None       # injectable for rate limiter / circuit breaker\n"
     "    m3_decision: object | None = None                  # IR-1: an allowed m3_gate.GateDecision, set only by m3_collect\n"),
    ("    if ctx.profile.request_budget is None and max_requests is None and ctx.profile.name != \"collection\":\n"
     "        raise Refused(\"a request budget is required\")\n",
     "    if ctx.profile.name == \"collection\":\n"
     "        d = ctx.m3_decision\n"
     "        if d is None or not getattr(d, \"allowed\", False) or not (getattr(d, \"max_sendable\", 0) > 0\n"
     "                                                                 and getattr(d, \"checkpoint_ceiling\", 0) > 0):\n"
     "            raise Refused(\"IR-1: 'collection' requests need an allowed M3 gate decision with a positive budget; \"\n"
     "                          \"use level1_groundwater/m3_collect.py\")\n"
     "        return WrisClient(ctx.cfg, cp, ctx.archive(), transport, d.checkpoint_ceiling, d.max_sendable, run_id, **kwargs)\n"
     "    if ctx.profile.request_budget is None and max_requests is None:\n"
     "        raise Refused(\"a request budget is required\")\n"),
    ("    _gate(ctx, authorize_m3)\n    out: dict = {\"profile\": ctx.profile.name}\n",
     "    _gate(ctx, authorize_m3)\n"
     "    if ctx.profile.name == \"collection\":\n"
     "        raise Refused(\"IR-2: 'collection' discovery runs only through `m3_collect.py discover --phase A|B`\")\n"
     "    out: dict = {\"profile\": ctx.profile.name}\n"),
    ("    s = date.fromisoformat(start) if start else ctx.cfg.start_date()\n"
     "    e = min(date.fromisoformat(end), ctx.today) if end else ctx.cfg.end_date(ctx.today)\n",
     "    if ctx.profile.name == \"collection\":\n"
     "        try:\n"
     "            seg = m3_time.collection_segments(_now(ctx), date.fromisoformat(start) if start else None,\n"
     "                                              date.fromisoformat(end) if end else None)\n"
     "        except m3_time.DatePolicyError as exc:\n"
     "            raise Refused(f\"IR-3: {exc}\") from exc\n"
     "        bulk = seg[\"segments\"][0]\n"
     "        s, e = date.fromisoformat(bulk[\"start\"]), date.fromisoformat(bulk[\"end_inclusive\"])\n"
     "    else:\n"
     "        s = date.fromisoformat(start) if start else ctx.cfg.start_date()\n"
     "        e = min(date.fromisoformat(end), ctx.today) if end else ctx.cfg.end_date(ctx.today)\n"),
]


def apply(src: str) -> str:
    src = src.replace("\r\n", "\n")
    for old, new in REPLACEMENTS:
        assert src.count(old) == 1, f"anchor not found exactly once: {old[:70]!r}"
        src = src.replace(old, new)
    # cmd_collect: refuse collection data requests without a decision (after its _gate call)
    anchor = "                revalidate: bool = False, clear_block: bool = False) -> dict:\n    _gate(ctx, authorize_m3)\n"
    assert src.count(anchor) == 1, "cmd_collect anchor"
    src = src.replace(anchor, anchor + "    if ctx.profile.name == \"collection\" and not dry_run and ctx.m3_decision is None:\n"
                      "        raise Refused(\"IR-1: 'collection' data requests need an M3 phase C/D gate decision (not yet available)\")\n")
    first_import = "from . import "
    i = src.index(first_import)
    return src[:i] + "from . import m3_time\n" + src[i:]


patched = apply(text)
mod = types.ModuleType("level1_groundwater.src.collector_patched")
mod.__package__ = "level1_groundwater.src"
mod.__file__ = str(SRC)
sys.modules[mod.__name__] = mod
exec(compile(patched, "collector_patched.py", "exec"), mod.__dict__)
col = mod

from level1_groundwater.src import m3_gate as gate  # noqa: E402
from level1_groundwater.src.checkpoint import Checkpoint  # noqa: E402
from level1_groundwater.tests.fakes import FakeWris, Workspace, no_sleep  # noqa: E402
from level1_groundwater.tests.helpers import TODAY  # noqa: E402
from level1_groundwater.tests.test_q_m3_planning import registry_masters  # noqa: E402


class PatchedCollectorTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(self, budget=30)
        self.ws.set_m3("IN PROGRESS")            # the M2 _gate passes; the patch must still refuse
        self.fake = FakeWris(masters=registry_masters())

    def ctx(self, decision=None):
        return col.Context(self.ws.cfg, self.ws.cfg.profile("collection"), transport=self.fake, today=TODAY,
                           project_config=self.ws.project_cfg, sleep=no_sleep, m3_decision=decision)

    def test_collection_without_a_decision_is_refused_before_any_request(self):
        for name, call in (("discover", lambda c: col.cmd_discover(c, [], [], 5, authorize_m3=True)),
                           ("start", lambda c: col.cmd_collect(c, "start", 5, {}, None, False, authorize_m3=True)),
                           ("resume", lambda c: col.cmd_collect(c, "resume", 5, {}, None, False, authorize_m3=True))):
            with self.subTest(name), self.assertRaises(col.Refused):
                call(self.ctx())
        self.assertEqual(self.fake.calls, [])

    def test_client_budgets_come_from_the_decision(self):
        d = gate.GateDecision(allowed=True, reasons=(), phase="C", authorization_id="T", checkpoint="x",
                              max_sendable=3, checkpoint_ceiling=7)
        self.ws.cfg.profile("collection").checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with Checkpoint(self.ws.cfg.profile("collection").checkpoint_path, profile="collection") as cp:
            run = cp.start_run("t", "collection", "", "", "", {})
            client = col._client(self.ctx(d), cp, run, None)
            self.assertEqual((client.profile_budget, client.invocation_budget), (7, 3))
            for bad in (None, gate.GateDecision(allowed=False, reasons=("x",), phase="C", authorization_id="T", checkpoint="x"),
                        gate.GateDecision(allowed=True, reasons=(), phase="C", authorization_id="T", checkpoint="x")):
                with self.assertRaises(col.Refused):
                    col._client(self.ctx(bad), cp, run, 1000)

    def test_sample_profile_still_needs_and_gets_its_own_budget(self):
        c = col.Context(self.ws.cfg, self.ws.cfg.profile("sample"), transport=self.fake, today=TODAY, sleep=no_sleep)
        self.ws.cfg.profile("sample").checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with Checkpoint(self.ws.cfg.profile("sample").checkpoint_path, profile="sample") as cp:
            client = col._client(c, cp, cp.start_run("t", "sample", "", "", "", {}), 5)
            self.assertEqual((client.profile_budget, client.invocation_budget), (30, 5))

    def test_plan_end_policy_refuses_running_month_and_uses_last_complete_month(self):
        c = self.ctx()
        c.utc_clock = lambda: datetime(2026, 12, 3, 6, tzinfo=timezone.utc)
        with self.assertRaises(col.Refused) as cm:
            col.cmd_plan(c, [], [], [], [], None, "2026-12-02", False, True)
        self.assertIn("running month", str(cm.exception))
        with self.assertRaises(col.Refused):
            col.cmd_plan(c, [], [], [], [], "2019-06-01", None, False, True)

    def test_integration_detector_recognises_the_patched_client(self):
        import inspect
        src = inspect.getsource(mod._client) if False else patched[patched.index("def _client"):patched.index("def _open")]
        self.assertIn("m3_decision", src)
        self.assertNotIn('ctx.profile.name != "collection"', src)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    after = hashlib.sha256(SRC.read_bytes()).hexdigest()
    print(json.dumps({"collector_sha256_before": before, "collector_sha256_after": after,
                      "file_unchanged": before == after, "tests_run": result.testsRun,
                      "failures": len(result.failures), "errors": len(result.errors)}))
    sys.exit(0 if result.wasSuccessful() and before == after else 1)
