"""Offline tests for parallel collection: the source-safety gate, the shared India-WRIS pacer, the collector hooks
and the parallel controller. No network: fake collectors, fake transports and fixture files in temporary roots.
The only real-project contact is two refusal checks of the real rainfall/ET CLIs, which must exit before any
request (and the tests assert that no checkpoint, lock or groundwater file changes)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import collection_pipeline as cpl
from collection_parallel import source_gate as sg
from collection_parallel.shared_pacer import PacerStopRequested, SharedPacer, SourceSafetyStop
from tools.tests.test_collection_pipeline import FAKE, Sandbox, ts

ROOT = Path(__file__).resolve().parents[2]
REAL_POLICY = json.loads((ROOT / sg.POLICY_FILE).read_text(encoding="utf-8"))
FAST_RATE = 20.0                       # sandbox shared rate (fast tests); the real policy is 0.5


def utc(offset_s: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_s)).isoformat(timespec="seconds")


class ParallelSandbox(Sandbox):
    """Pipeline sandbox plus a parallel policy, a groundwater config fixture and acceptance helpers."""

    def __init__(self, real_rates: bool = False) -> None:
        super().__init__()
        pol = json.loads(json.dumps(REAL_POLICY))
        if not real_rates:
            pol["traffic_policy"].update(combined_ceiling_rps=FAST_RATE + 0.5, new_traffic_max_rps=FAST_RATE)
        pol["resources"] = {"min_free_disk_gib": {"rainfall": 0, "et": 0}, "min_free_ram_mib": 0}
        pol["controller"] = {"state_file": "data/audit/parallel_state.json", "delay_seconds_after_source_safety": 0}
        self.policy = pol
        self.write(sg.POLICY_FILE, pol)
        self.write("config/groundwater.json", {"network": {"requests_per_second": 0.5}})
        self.cfg.setdefault("parallel", {"config_file": sg.POLICY_FILE})

    def sha(self) -> str:
        return sg.policy_sha256(sg.load_policy(self.root))

    def accept(self, ds: str, *, approved: bool = True, accepted: bool = True, sha: str | None = None,
               approved_by: str | None = "Test Operator", approved_on: str | None = "2026-12-03T00:00:00+00:00") -> None:
        a = {"approved": approved, "approved_by": approved_by if approved else None,
             "approved_on": approved_on if approved else None}
        if accepted:
            a["parallel_execution"] = {"accepted": True, "accepted_by": "Test Operator", "accepted_on": utc(-60),
                                       "policy_sha256": sha or self.sha()}
        self.write(f"config/{ds}_queue.json", {
            "states": ["Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu"],
            "progress_file": f"data/audit/{ds}_progress.json", "summary_file": f"data/audit/{ds}_summary.json",
            "live_collection_approval": a})

    def ppl(self, events: list | None = None) -> cpl.ParallelPipeline:
        return cpl.ParallelPipeline(self.root, json.loads(json.dumps(self.cfg)), pcfg=self.policy, scan=lambda: [],
                                    sleeper=lambda s: None,
                                    out=(events.append if events is not None else (lambda *_: None)))

    def gate(self, ds: str = "rainfall", **kw) -> dict:
        return sg.evaluate(self.root, ds, self.root / f"config/{ds}_queue.json", procs=[], **kw)

    def gw_running(self) -> subprocess.Popen:
        live = self.holder()
        self.gw(state="RUNNING", pid=live.pid, pending=500, summary=False)
        return live

    def shared_log(self) -> list[tuple[str, float, float]]:
        p = self.root / "fake_shared_requests.log"
        if not p.exists():
            return []
        return [(a, float(b), float(c)) for a, b, c in (ln.split() for ln in p.read_text().splitlines())]


def drive(pl: cpl.ParallelPipeline, until, timeout: float = 60.0) -> None:
    """Run controller cycles (without its lock or sleeps) until ``until()`` holds."""
    t0 = time.time()
    while True:
        pl.step()
        pl.save_state()
        if until():
            return
        if time.time() - t0 > timeout:
            raise AssertionError(f"timeout; state: {json.dumps(pl.state.get('datasets'), default=str)[:1500]}")
        time.sleep(0.05)


def wait_children(pl: cpl.ParallelPipeline) -> None:
    for ch, _m in list(pl.children.values()):
        ch.wait(60)


# ====================================================================== gate
class GateTests(unittest.TestCase):
    def setUp(self):
        self.sb = ParallelSandbox(real_rates=True)

    def tearDown(self):
        self.sb.cleanup()

    def test_ok_rate_is_policy_minus_groundwater_ceiling(self):
        self.sb.accept("rainfall")
        g = self.sb.gate()
        self.assertTrue(g["ok"], g["reasons"])
        self.assertEqual(g["rate_rps"], 0.5)                      # min(0.5, 1.0 - 0.5)
        self.assertEqual(g["facts"]["combined_bound_rps"], 1.0)
        self.assertEqual(g["facts"]["groundwater"]["reserved_rps"], 0.5)

    def test_missing_approval_refuses(self):
        self.sb.accept("rainfall", approved=False)
        g = self.sb.gate()
        self.assertFalse(g["ok"])
        self.assertTrue(any("not approved" in r for r in g["reasons"]))

    def test_invalid_approval_refuses(self):
        for kw, word in (({"approved_by": " "}, "approved_by"), ({"approved_on": "yesterday"}, "approved_on"),
                         ({"approved_on": utc(86400)}, "future")):
            self.sb.accept("rainfall", **kw)
            g = self.sb.gate()
            self.assertFalse(g["ok"], kw)
            self.assertTrue(any(word in r for r in g["reasons"]), (kw, g["reasons"]))

    def test_parallel_acceptance_required_and_bound_to_policy_hash(self):
        self.sb.accept("rainfall", accepted=False)
        self.assertTrue(any("not accepted" in r for r in self.sb.gate()["reasons"]))
        self.sb.accept("rainfall", sha="0" * 64)
        self.assertTrue(any("another traffic policy" in r for r in self.sb.gate()["reasons"]))
        self.sb.accept("rainfall")
        self.assertTrue(self.sb.gate()["ok"])
        self.sb.policy["traffic_policy"]["new_traffic_max_rps"] = 0.4      # any edit voids the acceptance
        self.sb.write(sg.POLICY_FILE, self.sb.policy)
        self.assertTrue(any("another traffic policy" in r for r in self.sb.gate()["reasons"]))

    def test_unverified_groundwater_ceiling_refuses(self):
        self.sb.accept("rainfall")
        (self.sb.root / "config/groundwater.json").unlink()
        g = self.sb.gate()
        self.assertFalse(g["ok"])
        self.assertTrue(any("ceiling unreadable" in r for r in g["reasons"]))

    def test_groundwater_observed_above_its_ceiling_refuses(self):
        self.sb.accept("rainfall")
        now = datetime.now().replace(microsecond=0)
        log = [f"{(now - timedelta(seconds=200)):%Y-%m-%d %H:%M:%S} M3-X: collect --max-requests 200 (used 0/9)",
               f"{(now - timedelta(seconds=100)):%Y-%m-%d %H:%M:%S} M3-X: exit 4, run 9 BUDGET_EXHAUSTED, sent 200"]
        self.sb.write("logs/groundwater_nationwide/runner_20261204T000000.log", "x")
        (self.sb.root / "logs/groundwater_nationwide/runner_20261204T000000.log").write_text("\n".join(log) + "\n")
        g = self.sb.gate()
        self.assertEqual(g["facts"]["groundwater"]["observed"]["rps_while_sending"], 2.0)
        self.assertFalse(g["ok"])
        self.assertTrue(any("above its configured ceiling" in r for r in g["reasons"]))

    def test_observed_rate_within_ceiling_passes(self):
        self.sb.accept("rainfall")
        now = datetime.now().replace(microsecond=0)
        log = [f"{(now - timedelta(seconds=500)):%Y-%m-%d %H:%M:%S} M3-X: collect --max-requests 200 (used 0/9)",
               f"{(now - timedelta(seconds=100)):%Y-%m-%d %H:%M:%S} M3-X: exit 4, run 9 BUDGET_EXHAUSTED, sent 200"]
        (self.sb.root / "logs/groundwater_nationwide").mkdir(parents=True, exist_ok=True)
        (self.sb.root / "logs/groundwater_nationwide/runner_20261204T000000.log").write_text("\n".join(log) + "\n")
        g = self.sb.gate()
        self.assertEqual(g["facts"]["groundwater"]["observed"]["rps_while_sending"], 0.5)
        self.assertTrue(g["ok"], g["reasons"])

    def test_insufficient_remaining_capacity_refuses(self):
        self.sb.policy["traffic_policy"]["combined_ceiling_rps"] = 0.55
        self.sb.write(sg.POLICY_FILE, self.sb.policy)
        self.sb.accept("rainfall")
        g = self.sb.gate()
        self.assertFalse(g["ok"])
        self.assertTrue(any("below the useful minimum" in r for r in g["reasons"]))

    def test_groundwater_overload_signal_pauses_new_traffic(self):
        self.sb.accept("rainfall")
        self.sb.write(self.sb.cfg["groundwater"]["progress_file"], {
            "updated_utc": utc(-30), "runner_state": "RUNNING", "runner_pid": 999_999_99,
            "authorizations": {"M3-X": {"last_run_status": "CIRCUIT_OPEN"}}})
        g = self.sb.gate()
        self.assertFalse(g["ok"])
        self.assertEqual(g["pause_seconds"], REAL_POLICY["traffic_policy"]["overload_pause_sec"])

    def test_disk_and_ram_reserves_refuse(self):
        self.sb.accept("rainfall")
        self.sb.policy["resources"] = {"min_free_disk_gib": {"rainfall": 10 ** 9}, "min_free_ram_mib": 10 ** 12}
        self.sb.write(sg.POLICY_FILE, self.sb.policy)
        self.sb.accept("rainfall")                 # resources are not part of the accepted traffic policy
        r = self.sb.gate()["reasons"]
        self.assertTrue(any(x.startswith("disk") for x in r), r)
        self.assertTrue(any(x.startswith("RAM") for x in r), r)


# ====================================================================== shared pacer
class FakeClock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


class PacerTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="pacer_test_"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.d, ignore_errors=True)

    def pacer(self, holder, clock, provider=None, **kw):
        return SharedPacer(self.d / "state.json", self.d / "pacer.lock", holder,
                           provider or (lambda: {"ok": True, "rate_rps": 2.0}), clock=clock, sleeper=clock.sleep, **kw)

    def test_slots_of_all_processes_are_spaced(self):
        rate, n = 40.0, 12
        script = textwrap.dedent(f"""
            import sys, time
            sys.path.insert(0, {str(ROOT)!r})
            from collection_parallel.shared_pacer import SharedPacer
            p = SharedPacer({str(self.d / 'state.json')!r}, {str(self.d / 'pacer.lock')!r}, sys.argv[1],
                            lambda: {{"ok": True, "rate_rps": {rate}}})
            for _ in range({n}):
                slot = p.acquire()
                print(sys.argv[1], repr(slot), repr(time.time()), flush=True)
        """)
        procs = [subprocess.Popen([sys.executable, "-c", script, name], stdout=subprocess.PIPE, text=True)
                 for name in ("rainfall", "et", "third")]
        rows = []
        for p in procs:
            out, _ = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0)
            rows += [(a, float(b), float(c)) for a, b, c in (ln.split() for ln in out.splitlines())]
        self.assertEqual(len(rows), 3 * n)
        slots = sorted(r[1] for r in rows)
        gaps = [b - a for a, b in zip(slots, slots[1:])]
        self.assertGreaterEqual(min(gaps), 1 / rate - 1e-6)        # combined: never two starts closer than 1/rate
        self.assertTrue(all(actual >= slot - 0.002 for _h, slot, actual in rows))   # no start before its slot
        st = json.loads((self.d / "state.json").read_text())
        self.assertEqual(sorted(k for k, v in st["holders"].items() if v["grants"] == n), ["et", "rainfall", "third"])

    def test_overload_cools_down_both_holders(self):
        clk = FakeClock()
        a, b = self.pacer("rainfall", clk), self.pacer("et", clk)
        a.acquire()
        cool = a.report_overload("HTTP 429")
        self.assertEqual(cool, 60)
        t0 = clk.t
        slot = b.acquire()
        self.assertGreaterEqual(slot, t0 + 60)                      # the OTHER collector waited too
        self.assertEqual(a.report_overload("HTTP 503"), 120)        # repeated overload doubles
        self.assertEqual(a.report_overload("x", retry_after=1000), 1000)   # never shorter than Retry-After
        a.report_ok()
        self.assertEqual(json.loads((self.d / "state.json").read_text())["overload_streak"], 0)

    def test_gate_refusal_stops_and_gate_pause_waits(self):
        clk = FakeClock()
        p = self.pacer("rainfall", clk, provider=lambda: {"ok": False, "reasons": ["approval withdrawn"]})
        with self.assertRaises(SourceSafetyStop):
            p.acquire()
        answers = [{"ok": False, "pause_seconds": 600, "reasons": ["groundwater CIRCUIT_OPEN"]},
                   {"ok": True, "rate_rps": 1.0}]
        p2 = self.pacer("et", clk, provider=lambda: answers.pop(0))
        t0 = clk.t
        slot = p2.acquire()
        self.assertGreaterEqual(slot, t0 + 600)

    def test_rate_is_refreshed_from_the_gate(self):
        clk = FakeClock()
        rates = [{"ok": True, "rate_rps": 1.0}, {"ok": True, "rate_rps": 0.25}]
        p = self.pacer("rainfall", clk, provider=lambda: rates.pop(0) if len(rates) > 1 else rates[0],
                       refresh_seconds=10)
        p.acquire()
        self.assertEqual(p.rate, 1.0)
        clk.t += 11
        p.acquire()
        self.assertEqual(p.rate, 0.25)
        s1 = p.acquire()
        s2 = p.acquire()
        self.assertAlmostEqual(s2 - s1, 4.0)

    def test_stop_requested_while_waiting(self):
        clk = FakeClock()
        p = self.pacer("rainfall", clk, stop_check=lambda: True)
        p.report_overload("503")
        with self.assertRaises(PacerStopRequested):
            p.acquire()

    def test_dead_lock_holder_does_not_wedge_the_pacer(self):
        script = textwrap.dedent(f"""
            import sys, time
            sys.path.insert(0, {str(ROOT)!r})
            from collection_parallel.shared_pacer import SharedPacer
            p = SharedPacer({str(self.d / 'state.json')!r}, {str(self.d / 'pacer.lock')!r}, "dying",
                            lambda: {{"ok": True, "rate_rps": 1}})
            with p._locked():
                print("locked", flush=True)
                time.sleep(120)
        """)
        proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
        self.assertEqual(proc.stdout.readline().strip(), "locked")
        proc.kill()                                                 # our own helper: simulates a crashed collector
        proc.wait(30)
        proc.stdout.close()
        t0 = time.time()
        SharedPacer(self.d / "state.json", self.d / "pacer.lock", "rainfall",
                    lambda: {"ok": True, "rate_rps": 50}).acquire()
        self.assertLess(time.time() - t0, 10)


# ====================================================================== client hooks (real rainfall / ET clients)
class RecordingPacer:
    def __init__(self) -> None:
        self.acquired, self.overloads, self.oks = 0, [], 0

    def acquire(self):
        self.acquired += 1

    def report_overload(self, reason, retry_after=None):
        self.overloads.append((reason, retry_after))

    def report_ok(self):
        self.oks += 1


class ClientHookTests(unittest.TestCase):
    def run_client(self, level: str):
        if level == "rainfall":
            from level2_rainfall.src import rainfall_checkpoint as ck
            from level2_rainfall.src.rainfall_client import RainfallClient as Client, RawResponse
            from level2_rainfall.tests.fake_wris import Sandbox as LSandbox
            nodata = {"statusCode": 500, "message": "No data found for the given criteria.", "data": []}
        else:
            from level3_evapotranspiration.src import et_checkpoint as ck
            from level3_evapotranspiration.src.et_client import EtClient as Client, RawResponse
            from level3_evapotranspiration.tests.fake_et import Sandbox as LSandbox
            nodata = {"statusCode": 500, "message": "Data NOT Fetch", "data": []}
        sb = LSandbox()
        try:
            answers = [RawResponse(429, [("Retry-After", "7")], b"{}", 3),
                       RawResponse(200, [], json.dumps(nodata).encode(), 3),
                       RawResponse(200, [], json.dumps(nodata).encode(), 3)]
            calls = []

            def transport(method, url, body, headers):
                calls.append(url)
                return answers.pop(0)
            cp = ck.Checkpoint(sb.cfg.path("checkpoint_path"))
            pacer = RecordingPacer()
            client = Client(sb.cfg, cp, transport, sb.cfg.path("raw_dir"), run_id=cp.start_run(os.getpid(), "t"),
                            sleeper=lambda s: None, shared_pacer=pacer)
            r1 = client.call(kind="data", path="/x", rel_dir="t", query={"a": "1"})      # 429 then no-data
            r2 = client.call(kind="data", path="/x", rel_dir="t", query={"a": "2"})      # no-data envelope
            cp.close()
            return pacer, calls, r1, r2
        finally:
            sb.cleanup()

    def test_rainfall_and_et_take_a_shared_slot_per_attempt_and_report_overload(self):
        for level in ("rainfall", "et"):
            pacer, calls, r1, r2 = self.run_client(level)
            self.assertEqual(pacer.acquired, len(calls), level)                 # every attempt, retries included
            self.assertEqual(len(calls), 3, level)
            self.assertEqual(len(pacer.overloads), 1, level)                    # only the 429
            self.assertEqual(pacer.overloads[0][1], 7.0, level)                 # Retry-After forwarded
            self.assertEqual(pacer.oks, 2, level)                               # no-data envelopes are not overload
            self.assertNotEqual(r2.cls.kind, "TRANSIENT", level)


# ====================================================================== real CLIs refuse before any request
class CliRefusalTests(unittest.TestCase):
    def snapshot(self):
        gw = ROOT / "data/checkpoints/groundwater.sqlite"
        src = {p: p.stat().st_mtime_ns for p in (ROOT / "level1_groundwater").rglob("*.py")}
        return {"gw": (gw.stat().st_size, gw.stat().st_mtime_ns) if gw.exists() else None, "src": src,
                "rf_cp": (ROOT / "data/checkpoints/rainfall.sqlite").exists(),
                "et_cp": (ROOT / "data/checkpoints/evapotranspiration.sqlite").exists(),
                "rf_lock": (ROOT / "logs/rainfall_collection/collector.lock").exists(),
                "et_lock": (ROOT / "logs/et_collection/collector.lock").exists()}

    def run_cli(self, script: str, queue: Path) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-B", str(ROOT / script), "--queue", str(queue), "--parallel"],
                              cwd=str(ROOT), capture_output=True, text=True, timeout=180)

    def test_parallel_cli_refuses_without_approval_or_acceptance(self):
        before = self.snapshot()
        with tempfile.TemporaryDirectory() as d:
            for script, real_q in (("level2_rainfall/collect_rainfall.py", "config/rainfall_four_state_queue.json"),
                                   ("level3_evapotranspiration/collect_et.py", "config/et_four_state_queue.json")):
                q = json.loads((ROOT / real_q).read_text(encoding="utf-8"))
                q["live_collection_approval"] = {"approved": False}
                qp = Path(d) / Path(real_q).name
                qp.write_text(json.dumps(q), encoding="utf-8")
                r = self.run_cli(script, qp)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)          # not approved: no request
                self.assertIn("no request sent", r.stdout)
                q["live_collection_approval"] = {"approved": True, "approved_by": "Test", "approved_on": utc(-60)}
                qp.write_text(json.dumps(q), encoding="utf-8")
                r = self.run_cli(script, qp)
                self.assertEqual(r.returncode, 8, r.stdout + r.stderr)          # approved, parallel not accepted
                self.assertIn("parallel source-safety gate", r.stdout)
                self.assertIn("not accepted", r.stdout)
        self.assertEqual(self.snapshot(), before)          # nothing created; groundwater files untouched


# ====================================================================== parallel controller
class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.sb = ParallelSandbox()

    def tearDown(self):
        for ds in ("rainfall", "et"):
            (self.sb.root / f"release_{ds}").write_text("x")
        self.sb.cleanup()

    def st(self, pl, ds):
        return pl.state["datasets"][ds]

    def test_rainfall_starts_while_groundwater_runs_and_groundwater_is_untouched(self):
        sb = self.sb
        live = sb.gw_running()
        gw_before = (sb.root / sb.cfg["groundwater"]["progress_file"]).read_bytes()
        sb.accept("rainfall")
        sb.plan(rainfall=["FINISHED"])
        pl = sb.ppl()
        drive(pl, lambda: self.st(pl, "rainfall").get("status") == "FINISHED")
        self.assertEqual(self.st(pl, "et")["launches"], 0)
        self.assertIn("not approved", self.st(pl, "et")["waiting_on"])
        self.assertEqual(pl.state["pipeline_status"], "WAITING_FOR_APPROVAL")
        self.assertEqual((sb.root / sb.cfg["groundwater"]["progress_file"]).read_bytes(), gw_before)
        self.assertIsNone(live.poll())                              # groundwater stand-in still running
        self.assertIn("--parallel", json.dumps(pl.state["events"]))   # launched in parallel-safe mode

    def test_et_starts_independently_of_rainfall(self):
        sb = self.sb
        sb.gw_running()
        sb.accept("et")
        sb.plan(et=["FINISHED"])
        pl = sb.ppl()
        drive(pl, lambda: self.st(pl, "et").get("status") == "FINISHED")
        self.assertEqual(self.st(pl, "rainfall")["launches"], 0)
        self.assertEqual(sb.ledger("et"), ["W1", "W2", "W3", "W4"])

    def test_rainfall_and_et_run_concurrently_and_share_the_pacer(self):
        sb = self.sb
        sb.gw()                                                     # groundwater FINISHED fixture
        sb.accept("rainfall")
        sb.accept("et")
        sb.plan(rainfall=["HOLD", "FINISHED"], et=["HOLD", "FINISHED"])
        pl = sb.ppl()

        def both_live():
            pids = [cpl.lock_pid(sb.root / f"logs/{ds}_collection/collector.lock") for ds in ("rainfall", "et")]
            return all(cpl.pid_alive(p) for p in pids)
        drive(pl, both_live)                                        # both collectors alive at the same moment
        self.assertEqual(sorted(pl.children), ["et", "rainfall"])
        for ds in ("rainfall", "et"):
            (sb.root / f"release_{ds}").write_text("x")
        drive(pl, lambda: pl.state.get("pipeline_status") == "FINISHED")
        self.assertTrue((sb.root / sb.cfg["final_summary_file"]).exists())
        rows = sb.shared_log()
        self.assertEqual(sorted({r[0] for r in rows}), ["et", "rainfall"])
        slots = sorted(r[1] for r in rows)
        self.assertGreaterEqual(min(b - a for a, b in zip(slots, slots[1:])), 1 / FAST_RATE - 1e-6)
        self.assertEqual(sb.ledger("rainfall"), ["W1", "W2", "W3", "W4"])
        self.assertEqual(sb.ledger("et"), ["W1", "W2", "W3", "W4"])

    def test_missing_or_invalid_approval_prevents_startup(self):
        sb = self.sb
        sb.gw_running()
        sb.accept("rainfall", accepted=False)                       # approved, parallel not accepted
        sb.accept("et", approved_by="")                             # approval record invalid
        sb.plan(rainfall=["FINISHED"], et=["FINISHED"])
        pl = sb.ppl()
        for _ in range(3):
            pl.step()
        self.assertEqual((self.st(pl, "rainfall")["launches"], self.st(pl, "et")["launches"]), (0, 0))
        self.assertIn("not accepted", self.st(pl, "rainfall")["waiting_on"])
        self.assertIn("approval", self.st(pl, "et")["waiting_on"])
        self.assertEqual(pl.state["pipeline_status"], "WAITING_FOR_APPROVAL")
        self.assertEqual(sb.ledger("rainfall") + sb.ledger("et"), [])

    def test_unverified_pacing_prevents_startup(self):
        sb = self.sb
        sb.gw_running()
        sb.accept("rainfall")
        (sb.root / "config/groundwater.json").unlink()
        sb.plan(rainfall=["FINISHED"])
        pl = sb.ppl()
        pl.step()
        self.assertEqual(self.st(pl, "rainfall")["launches"], 0)
        self.assertEqual(pl.state["pipeline_status"], "WAITING_FOR_SOURCE_SAFETY")
        self.assertIn("ceiling unreadable", self.st(pl, "rainfall")["waiting_on"])

    def test_running_collector_is_adopted_and_a_second_copy_refused(self):
        sb = self.sb
        sb.gw()
        sb.accept("rainfall")
        sb.plan(rainfall=["HOLD", "FINISHED"])
        pl = sb.ppl()
        drive(pl, lambda: cpl.pid_alive(cpl.lock_pid(sb.root / "logs/rainfall_collection/collector.lock")))
        # a manual terminal command while the controller's child runs: refused by the lock (exit 6)
        r = subprocess.run([sys.executable, "-B", str(FAKE), "--dataset", "rainfall", "--root", str(sb.root),
                            "--parallel"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
        # a restarted controller adopts the running child instead of launching another one
        pl2 = sb.ppl()
        pl2.step()
        self.assertEqual(pl2.state["datasets"]["rainfall"]["launches"], 1)
        self.assertEqual(pl2.collector_status("rainfall")["status"], "RUNNING")
        self.assertEqual(pl2.children, {})
        (sb.root / "release_rainfall").write_text("x")
        wait_children(pl)
        drive(pl2, lambda: pl2.state["datasets"]["rainfall"].get("status") == "FINISHED")
        self.assertEqual(pl2.state["datasets"]["rainfall"]["launches"], 2)      # HOLD run + one resume, never two at once
        self.assertEqual(sb.ledger("rainfall"), ["W1", "W2", "W3", "W4"])

    def test_one_controller_of_either_mode(self):
        sb = self.sb
        live = sb.holder()
        sb.write(sb.cfg["lock_file"], {"pid": live.pid, "mode": "sequential"})
        self.assertEqual(sb.ppl().run(max_cycles=1), cpl.EXIT_REFUSED)
        sb.write(sb.cfg["lock_file"], {"pid": live.pid, "mode": "parallel"})
        self.assertEqual(sb.pipeline().run(max_cycles=1), cpl.EXIT_REFUSED)

    def test_one_failed_collector_does_not_affect_the_other(self):
        sb = self.sb
        sb.gw_running()
        sb.accept("rainfall")
        sb.accept("et")
        sb.plan(rainfall=["CONTRACT"], et=["FINISHED"])
        pl = sb.ppl()
        drive(pl, lambda: self.st(pl, "et").get("status") == "FINISHED" and not pl.children)
        self.assertEqual(self.st(pl, "rainfall")["status"], "BLOCKED")
        self.assertIn("BLOCKED_SOURCE_CONTRACT", self.st(pl, "rainfall")["blocker"])
        self.assertEqual(sb.ledger("et"), ["W1", "W2", "W3", "W4"])
        self.assertEqual(pl.step(), "BLOCKED")                      # nothing left that can run: stop, visibly
        text = cpl.render_parallel_status(pl.state, pl.evaluate_snapshot(), pl.safety_snapshot())
        self.assertIn("BLOCKED_SOURCE_CONTRACT", text)
        self.assertNotEqual(pl.state["pipeline_status"], "FINISHED")

    def test_interrupted_collection_resumes_from_its_own_checkpoint(self):
        sb = self.sb
        sb.gw()
        sb.accept("rainfall")
        sb.finished_fixture("et")
        sb.plan(rainfall=["INTERRUPT2", "FINISHED"])
        pl = sb.ppl()
        drive(pl, lambda: pl.state.get("pipeline_status") == "FINISHED")
        self.assertEqual(sb.ledger("rainfall"), ["W1", "W2", "W3", "W4"])       # no window requested twice
        self.assertEqual(self.st(pl, "rainfall")["launches"], 2)

    def test_source_safety_stop_is_resumable_not_a_failure(self):
        sb = self.sb
        sb.gw()
        sb.accept("rainfall")
        sb.finished_fixture("et")
        sb.plan(rainfall=["SAFETY", "SAFETY", "SAFETY", "SAFETY", "FINISHED"])
        pl = sb.ppl()
        drive(pl, lambda: pl.state.get("pipeline_status") == "FINISHED")
        self.assertIsNone(self.st(pl, "rainfall").get("blocker"))
        self.assertEqual(self.st(pl, "rainfall")["runs_without_progress"], 0)

    def test_finished_only_when_all_three_finish(self):
        sb = self.sb
        sb.gw_running()
        sb.finished_fixture("rainfall")
        sb.finished_fixture("et")
        pl = sb.ppl()
        self.assertEqual(pl.step(), "WAIT")
        self.assertEqual(pl.state["pipeline_status"], "WAITING_FOR_GROUNDWATER")
        self.assertFalse((sb.root / sb.cfg["final_summary_file"]).exists())
        sb.gw()                                                     # groundwater now finished, with evidence
        self.assertEqual(pl.step(), "FINISHED")

    def test_sequential_mode_keeps_its_order_and_commands(self):
        sb = self.sb
        live = sb.gw_running()
        sb.accept("rainfall")                                       # even with parallel acceptance recorded
        sb.plan(rainfall=["FINISHED"])
        seq = sb.pipeline()
        self.assertEqual(seq.run(max_cycles=2), cpl.EXIT_OK)
        self.assertEqual(seq.state["datasets"]["rainfall"]["launches"], 0)
        self.assertEqual(seq.state["pipeline_status"], "WAITING_FOR_GROUNDWATER")
        self.assertNotIn("--parallel", seq.command("rainfall"))
        live.terminate()
        live.wait(10)

    def test_operator_approval_command_records_parallel_acceptance(self):
        sb = self.sb
        sb.set_queue("rainfall", approved=False)
        self.assertEqual(cpl.record_approval(sb.root, sb.cfg, ["rainfall"], "", parallel=True), 2)
        self.assertFalse(sb.gate()["ok"])
        self.assertEqual(cpl.record_approval(sb.root, sb.cfg, ["rainfall"], "Op Name", parallel=True), 0)
        a = sb.read("config/rainfall_queue.json")["live_collection_approval"]
        self.assertEqual((a["approved"], a["parallel_execution"]["policy_sha256"]), (True, sb.sha()))
        self.assertTrue(sb.gate()["ok"])
        sb.set_queue("et", approved=True)                           # sequential approval only
        self.assertEqual(cpl.record_approval(sb.root, sb.cfg, ["et"], "Op Name"), 0)
        self.assertNotIn("parallel_execution", sb.read("config/et_queue.json")["live_collection_approval"])

    def test_status_reports_actual_values_only(self):
        sb = self.sb
        sb.gw_running()
        pl = sb.ppl()
        text = cpl.render_parallel_status(pl.state, pl.evaluate_snapshot(), pl.safety_snapshot())
        for needle in ("MODE: PARALLEL", "GROUNDWATER", "RAINFALL", "EVAPOTRANSPIRATION", "REQUEST SAFETY",
                       "none yet - collector has not run (not evidence of missing source data)",
                       "Rainfall + ET shared limit: 20.0 req/s"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
