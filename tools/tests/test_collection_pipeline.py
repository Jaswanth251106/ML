"""Offline tests for collection_pipeline.py. They use fake collectors and fixture files in a temporary root:
no network, no real collector, and nothing under the project's data/ or logs/ is touched."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import collection_pipeline as cpl

FAKE = Path(__file__).resolve().parent / "pipeline_fake_collector.py"
DEAD_PID = 999_999_99


def ts(offset_s: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_s)).isoformat(timespec="seconds")


class Sandbox:
    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pipeline_test_"))
        cfg = json.loads(cpl.CONFIG_FILE.read_text(encoding="utf-8"))
        cfg.update(poll_seconds_waiting=0, poll_seconds_child=0)
        cfg["restart"].update(delay_seconds_after_interruption=0, delay_seconds_after_source_unavailable=0)
        for ds in cpl.DATASETS:
            cfg[ds].update(command=[sys.executable, "-B", str(FAKE), "--dataset", ds, "--root", str(self.root)],
                           queue_file=f"config/{ds}_queue.json", config_file=f"config/{ds}.json",
                           min_free_gib_before_launch=0)
            self.write(f"config/{ds}.json", {"storage": {"checkpoint_path": f"data/{ds}.sqlite",
                                                         "log_dir": f"logs/{ds}_collection",
                                                         "raw_dir": f"data/raw/{ds}"}})
            self.set_queue(ds, approved=False)
        self.cfg = cfg
        self.write("fake_plan.json", {"rainfall": [], "et": []})
        self.helpers: list[subprocess.Popen] = []

    def write(self, rel: str, doc) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc), encoding="utf-8")
        return p

    def read(self, rel: str):
        return json.loads((self.root / rel).read_text(encoding="utf-8"))

    def set_queue(self, ds: str, approved: bool) -> None:
        self.write(f"config/{ds}_queue.json", {
            "states": ["Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu"],
            "progress_file": f"data/audit/{ds}_progress.json", "summary_file": f"data/audit/{ds}_summary.json",
            "live_collection_approval": {"approved": approved, "approved_by": "Test Operator" if approved else None,
                                         "approved_on": "2026-12-03T00:00:00+00:00" if approved else None}})

    def plan(self, **outcomes) -> None:
        self.write("fake_plan.json", {"rainfall": outcomes.get("rainfall", []), "et": outcomes.get("et", [])})

    def gw(self, state: str = "QUEUE_FINISHED", pid=DEAD_PID, pending: int = 0, summary: bool = True) -> None:
        sel = {s: {"status": "COMPLETE_WITH_UNRESOLVED" if s == "Odisha" else "COMPLETE", "verified_readings": 100,
                   "districts_processed": 5, "pending_windows": pending if s == "Madhya Pradesh" else 0,
                   "unresolved_windows": 2 if s == "Odisha" else 0} for s in
               ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")}
        if pending:
            sel["Madhya Pradesh"]["status"] = "IN_PROGRESS"
        self.write(self.cfg["groundwater"]["progress_file"], {
            "updated_utc": ts(-60), "runner_state": state, "runner_pid": pid, "selected_states": sel,
            "blocker": None, "m3_checkpoint": {"verified_observations": 400}, "legacy_not_counted": {"A": 5}})
        if summary:
            self.write(self.cfg["groundwater"]["summary_file"], {"generated_utc": ts(-30), "verified_observations": 400,
                                                                 "export": {"by_state": {}}})
        else:
            (self.root / self.cfg["groundwater"]["summary_file"]).unlink(missing_ok=True)

    def finished_fixture(self, ds: str) -> None:
        self.write(f"data/audit/{ds}_progress.json", {"updated_utc": ts(-20), "process_status": "FINISHED",
                                                      "observations_saved": 40, "discovery_tasks": {"DONE": 3}})
        self.write(f"data/audit/{ds}_summary.json", {
            "generated_utc": ts(-10), "source": {"dataset_code": "FAKE"}, "counters": {"discovery_tasks": {"DONE": 3},
                                                                                      "observations_saved": 40},
            "unattempted_or_retryable_windows": 0, "complete": True, "unresolved_items": 0,
            "states": [{"state": "Tamil Nadu", "districts_available": 2, "districts_with_observations": 2,
                        "stations": 3, "earliest_date": "2020-01-01", "latest_date": "2026-11-30"}]})

    def holder(self) -> subprocess.Popen:
        """A live helper process whose PID stands in for another collector or controller."""
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.helpers.append(p)
        return p

    def pipeline(self, events: list | None = None) -> cpl.Pipeline:
        return cpl.Pipeline(self.root, json.loads(json.dumps(self.cfg)), scan=lambda: [], sleeper=lambda s: None,
                            out=(events.append if events is not None else (lambda *_: None)))

    def ledger(self, ds: str) -> list[str]:
        p = self.root / f"fake_{ds}_requests.log"
        return p.read_text(encoding="utf-8").split() if p.exists() else []

    def cleanup(self) -> None:
        for p in self.helpers:
            if p.poll() is None:
                p.terminate()
                p.wait(10)
        shutil.rmtree(self.root, ignore_errors=True)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def launches(self, pl: cpl.Pipeline, ds: str) -> int:
        return pl.state["datasets"][ds]["launches"]

    # 1
    def test_groundwater_running_blocks_rainfall(self):
        sb = self.sb
        live = sb.holder()
        sb.gw(state="RUNNING", pid=live.pid, pending=500, summary=False)
        sb.set_queue("rainfall", approved=True)
        sb.plan(rainfall=["FINISHED"])
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=2), cpl.EXIT_OK)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["datasets"]["groundwater"]["status"], "RUNNING")
        self.assertEqual(st["pipeline_status"], "WAITING_FOR_GROUNDWATER")
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 0)
        self.assertEqual(sb.ledger("rainfall"), [])

    def test_groundwater_not_finished_without_completion_evidence(self):
        sb = self.sb
        sb.set_queue("rainfall", approved=True)
        pl = sb.pipeline()
        sb.gw(state="RUNNING", pid=DEAD_PID, summary=False)          # PID gone, no end state recorded
        self.assertEqual(pl.groundwater_status()["status"], "STOPPED_INCOMPLETE")
        sb.gw(state="QUEUE_FINISHED", pending=7582)                  # budget exhausted with pending windows
        self.assertEqual(pl.groundwater_status()["status"], "STOPPED_INCOMPLETE")
        sb.gw(state="QUEUE_FINISHED", summary=False)                 # finalize outputs missing
        self.assertEqual(pl.groundwater_status()["status"], "STOPPED_INCOMPLETE")
        sb.gw(state="STOPPED_BY_OPERATOR")
        self.assertEqual(pl.groundwater_status()["status"], "STOPPED_INCOMPLETE")
        self.assertEqual(pl.step(), "WAIT")
        self.assertEqual(self.launches(pl, "rainfall"), 0)
        self.assertIn("never restarts groundwater", pl.state["blocker"])
        sb.gw()                                                      # documented unresolved windows are fine
        self.assertEqual(pl.groundwater_status()["status"], "FINISHED")

    # 2
    def test_rainfall_not_approved_does_not_start(self):
        sb = self.sb
        sb.gw()
        sb.plan(rainfall=["FINISHED"])
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=2), cpl.EXIT_OK)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["pipeline_status"], "WAITING_FOR_APPROVAL")
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 0)
        self.assertEqual(sb.ledger("rainfall"), [])
        # approved=true without approved_by/approved_on is not a valid approval record
        q = sb.read("config/rainfall_queue.json")
        q["live_collection_approval"]["approved"] = True
        sb.write("config/rainfall_queue.json", q)
        self.assertFalse(pl.approval("rainfall")[0])

    # 3
    def test_rainfall_approved_starts_once(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.plan(rainfall=["FINISHED"], et=["FINISHED"])
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=4), cpl.EXIT_OK)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 1)
        self.assertEqual(st["datasets"]["rainfall"]["status"], "FINISHED")
        self.assertEqual(st["last_completed_collector"], "rainfall")
        self.assertEqual(sb.ledger("rainfall"), ["W1", "W2", "W3", "W4"])
        self.assertEqual(st["datasets"]["et"]["launches"], 0)            # ET not approved
        self.assertEqual(st["pipeline_status"], "WAITING_FOR_APPROVAL")
        self.assertTrue(list((sb.root / sb.cfg["log_dir"]).glob("rainfall_*.stdout.log")))
        self.assertFalse((sb.root / sb.cfg["final_summary_file"]).exists())

    # 4
    def test_rainfall_running_blocks_et(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.set_queue("et", approved=True)
        sb.plan(et=["FINISHED"])
        other = sb.holder()
        sb.write("logs/rainfall_collection/collector.lock", {"pid": other.pid})
        pl = sb.pipeline()
        self.assertEqual(pl.step(), "WAIT")
        self.assertEqual(pl.state["pipeline_status"], "RUNNING")
        self.assertEqual(pl.state["active_dataset"], "rainfall")
        self.assertEqual(self.launches(pl, "rainfall"), 0)               # no duplicate rainfall either
        self.assertEqual(self.launches(pl, "et"), 0)
        self.assertEqual(sb.ledger("et"), [])

    # 5
    def test_rainfall_finished_et_approved_starts_once(self):
        sb = self.sb
        sb.gw()
        sb.finished_fixture("rainfall")
        sb.set_queue("rainfall", approved=True)
        sb.set_queue("et", approved=True)
        sb.plan(et=["FINISHED", "FINISHED"])
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=5), cpl.EXIT_OK)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 0)
        self.assertEqual(st["datasets"]["et"]["launches"], 1)
        self.assertEqual(sb.ledger("et"), ["W1", "W2", "W3", "W4"])
        self.assertEqual(st["pipeline_status"], "FINISHED")
        self.assertEqual(len(sb.read("fake_plan.json")["et"]), 1)        # the second scripted launch never ran

    # 6
    def test_duplicate_orchestrator_refused(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.plan(rainfall=["FINISHED"])
        other = sb.holder()
        sb.write(sb.cfg["lock_file"], {"pid": other.pid})
        out: list = []
        pl = sb.pipeline(out)
        self.assertEqual(pl.run(max_cycles=3), cpl.EXIT_REFUSED)
        self.assertTrue(any("REFUSED" in str(x) for x in out))
        self.assertEqual(self.launches(pl, "rainfall"), 0)
        self.assertEqual(sb.ledger("rainfall"), [])
        self.assertEqual(sb.read(sb.cfg["lock_file"])["pid"], other.pid)  # the live lock is left alone
        # within one process: the second controller is refused while the first holds the lock
        (sb.root / sb.cfg["lock_file"]).unlink()
        first = sb.pipeline()
        first.lock.acquire()
        try:
            self.assertEqual(sb.pipeline().run(max_cycles=1), cpl.EXIT_REFUSED)
        finally:
            first.lock.release()

    # 7
    def test_restart_resumes_without_duplicate_requests(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.plan(rainfall=["INTERRUPT2", "FINISHED"])
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=3), cpl.EXIT_OK)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 2)
        self.assertEqual(st["datasets"]["rainfall"]["status"], "FINISHED")
        led = sb.ledger("rainfall")
        self.assertEqual(sorted(led), ["W1", "W2", "W3", "W4"])
        self.assertEqual(len(led), len(set(led)))                         # no window requested twice

    def test_restarted_controller_adopts_running_collector(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.plan(rainfall=["HOLD", "FINISHED"])
        pl = sb.pipeline()
        pl.launch("rainfall")                                              # controller 1 starts a collector ...
        child = pl.child
        deadline = time.time() + 20
        while not (sb.root / "logs/rainfall_collection/collector.lock").exists() and time.time() < deadline:
            time.sleep(0.05)
        pl.child = None                                                    # ... and dies without waiting
        pl.save_state()
        pl2 = sb.pipeline()                                                # controller 2 (--resume)
        self.assertEqual(pl2.step(), "WAIT")
        self.assertEqual(pl2.state["active_dataset"], "rainfall")
        self.assertEqual(self.launches(pl2, "rainfall"), 1)               # no second collector launched
        (sb.root / "release_rainfall").write_text("x")
        child.wait(20)
        self.assertEqual(pl2.run(max_cycles=3), cpl.EXIT_OK)
        self.assertEqual(sb.read(sb.cfg["state_file"])["datasets"]["rainfall"]["status"], "FINISHED")
        self.assertEqual(sb.read(sb.cfg["state_file"])["datasets"]["rainfall"]["launches"], 2)
        self.assertEqual(len(sb.ledger("rainfall")), 4)

    # 8
    def test_source_contract_failure_blocks_and_is_not_restarted(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.set_queue("et", approved=True)
        sb.plan(rainfall=["CONTRACT", "CONTRACT", "FINISHED"], et=["FINISHED"])
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=5), cpl.EXIT_BLOCKED)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["pipeline_status"], "BLOCKED")
        self.assertIn("BLOCKED_SOURCE_CONTRACT", st["blocker"])
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 1)
        self.assertEqual(st["datasets"]["et"]["launches"], 0)
        # resuming without --retry-blocked does not relaunch it
        self.assertEqual(sb.pipeline().run(max_cycles=3), cpl.EXIT_BLOCKED)
        self.assertEqual(sb.read(sb.cfg["state_file"])["datasets"]["rainfall"]["launches"], 1)
        self.assertFalse((sb.root / sb.cfg["final_summary_file"]).exists())

    def test_no_progress_runs_stop_with_blocker(self):
        sb = self.sb
        sb.gw()
        sb.set_queue("rainfall", approved=True)
        sb.plan(rainfall=["HOLD"] * 5)
        (sb.root / "release_rainfall").write_text("x")                     # each run exits at once, no progress
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=10), cpl.EXIT_BLOCKED)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["datasets"]["rainfall"]["launches"], 3)
        self.assertIn("no checkpoint progress", st["blocker"])

    # 9
    def test_all_finished_writes_final_summary(self):
        sb = self.sb
        sb.gw()
        for ds in cpl.DATASETS:
            sb.finished_fixture(ds)
            sb.set_queue(ds, approved=True)
        pl = sb.pipeline()
        self.assertEqual(pl.run(max_cycles=2), cpl.EXIT_OK)
        st = sb.read(sb.cfg["state_file"])
        self.assertEqual(st["pipeline_status"], "FINISHED")
        self.assertTrue(st["finished_utc"])
        summ = sb.read(sb.cfg["final_summary_file"])
        self.assertEqual(summ["states_targeted_count"], 4)
        self.assertEqual(summ["groundwater"]["verified_readings_four_states"], 400)
        self.assertEqual(summ["rainfall"]["observations_collected"], 40)
        self.assertIn("UNVERIFIED", summ["et"]["unit_uncertainty"])
        self.assertTrue(summ["nationwide_claim"].startswith("NONE"))
        self.assertEqual(self.launches(pl, "rainfall") + self.launches(pl, "et"), 0)

    def test_incomplete_finish_is_not_finished(self):
        sb = self.sb
        sb.gw()
        sb.finished_fixture("rainfall")
        s = sb.read("data/audit/rainfall_summary.json")
        s["unattempted_or_retryable_windows"] = 3
        sb.write("data/audit/rainfall_summary.json", s)
        self.assertEqual(sb.pipeline().collector_status("rainfall")["status"], "INCOMPLETE")

    def test_status_is_read_only(self):
        sb = self.sb
        sb.gw()
        before = sorted(p.relative_to(sb.root).as_posix() for p in sb.root.rglob("*"))
        pl = sb.pipeline()
        cpl.render_status(pl.state, pl.evaluate_snapshot())
        after = sorted(p.relative_to(sb.root).as_posix() for p in sb.root.rglob("*"))
        self.assertEqual(before, after)

    def test_controller_command_line_is_not_a_collector(self):
        import re
        cfg = json.loads(cpl.CONFIG_FILE.read_text(encoding="utf-8"))
        cmd = r'"E:\classification\.venv\Scripts\python.exe" -B collection_pipeline.py --run'
        self.assertFalse(re.search(cfg["groundwater"]["process_regex"], cmd))
        self.assertFalse(re.search(cfg["rainfall"]["process_regex"], cmd))
        self.assertFalse(re.search(cfg["et"]["process_regex"], cmd))
        # the groundwater runner's own handover pattern must not see the controller or its children either
        gw_runner = re.compile(r"m3_collect\.py\"?\s+(collect|plan|discover|export)|collect_groundwater\.py|"
                               r"collect_nationwide\.py")
        for c in [cmd] + [" ".join(cfg[ds]["command"]) for ds in cpl.DATASETS]:
            self.assertFalse(gw_runner.search(c), c)


if __name__ == "__main__":
    unittest.main()
