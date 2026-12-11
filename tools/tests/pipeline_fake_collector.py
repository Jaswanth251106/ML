"""Fake rainfall/ET collector for the orchestration tests. No network: it only writes fixture files.

Each launch pops the next scripted outcome for its dataset from <root>/fake_plan.json:
  FINISHED     complete the remaining fake windows, write progress FINISHED and the summary, exit 0
  INTERRUPT2   complete 2 windows, write progress INTERRUPTED, exit 130
  CONTRACT     write progress BLOCKED_SOURCE_CONTRACT, exit 4 (no window touched)
  HOLD         hold the collector lock until <root>/release_<dataset> exists, then exit 0 without progress
  SAFETY       write progress STOPPED_SOURCE_SAFETY, exit 8 (the parallel gate withdrew permission)
With --parallel (as the parallel controller launches it) the fake runs the REAL source-safety gate (exit 8 when it
refuses) and takes a REAL shared-pacer slot before every fake request; each granted slot is appended to
<root>/fake_shared_requests.log as "<dataset> <slot> <actual start>". Like the real collectors it refuses (exit 6)
when its lock is held by another live process.
Every fake "request" is appended to <root>/fake_<dataset>_requests.log; completed windows are kept in a fake
checkpoint, so a resumed run never requests a completed window again.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from collection_parallel import source_gate as sg  # noqa: E402
from collection_parallel.procs import pid_alive  # noqa: E402
from collection_parallel.shared_pacer import SharedPacer  # noqa: E402

WINDOWS = ["W1", "W2", "W3", "W4"]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--parallel", action="store_true")
    a = ap.parse_args()
    root, ds = Path(a.root), a.dataset
    plan_p = root / "fake_plan.json"
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    outcome = plan[ds].pop(0)
    plan_p.write_text(json.dumps(plan), encoding="utf-8")
    q = json.loads((root / "config" / f"{ds}_queue.json").read_text(encoding="utf-8"))
    ccfg = json.loads((root / "config" / f"{ds}.json").read_text(encoding="utf-8"))
    lock = root / ccfg["storage"]["log_dir"] / "collector.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists():
        try:
            other = json.loads(lock.read_text(encoding="utf-8")).get("pid")
        except ValueError:
            other = None
        if other != os.getpid() and pid_alive(other):
            plan[ds].insert(0, outcome)                     # the scripted outcome was not used
            plan_p.write_text(json.dumps(plan), encoding="utf-8")
            print(f"REFUSED: another {ds} collector (PID {other}) holds {lock}")
            sys.exit(6)
    pacer = None
    if a.parallel:
        qpath = root / "config" / f"{ds}_queue.json"
        gate = sg.evaluate(root, ds, qpath, procs=[])
        if not gate["ok"]:
            print("REFUSED: parallel source-safety gate: " + "; ".join(gate["reasons"]))
            sys.exit(8)
        pdoc = sg.load_policy(root)
        pacer = SharedPacer(root / pdoc["pacer_state_file"], root / pdoc["pacer_lock_file"], ds,
                            lambda: sg.evaluate(root, ds, qpath, procs=[]), refresh_seconds=300)
    lock.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    cp_p = root / f"fake_{ds}_checkpoint.json"
    done = json.loads(cp_p.read_text(encoding="utf-8")) if cp_p.exists() else []
    ledger = root / f"fake_{ds}_requests.log"

    def progress(status):
        doc = {"updated_utc": now(), "process_status": status, "runner_pid": os.getpid(), "dataset_code": "FAKE",
               "observations_saved": 10 * len(done), "source_districts": 2, "districts_processed": len(done) // 2,
               "windows_by_status": {"COMPLETE": len(done), "PENDING": len(WINDOWS) - len(done)},
               "pending_windows": len(WINDOWS) - len(done), "confirmed_empty_windows": 0, "unresolved_windows": 0,
               "failed_windows": 0, "discovery_tasks": {"DONE": 3}, "states_not_in_source": [],
               "api_requests_transmitted": len(ledger.read_text().splitlines()) if ledger.exists() else 0,
               "current": {"state": "Tamil Nadu", "district": "Chennai"}}
        (root / q["progress_file"]).parent.mkdir(parents=True, exist_ok=True)
        (root / q["progress_file"]).write_text(json.dumps(doc), encoding="utf-8")

    def work(n):
        for w in [x for x in WINDOWS if x not in done][:n]:
            if pacer is not None:
                slot = pacer.acquire()
                with (root / "fake_shared_requests.log").open("a", encoding="utf-8") as fh:
                    # full float precision: 6 decimals rounded each slot by up to 0.5 us, which made the 1 us spacing
                    # tolerance of test_rainfall_and_et_run_concurrently_and_share_the_pacer flaky (ADR-0018)
                    fh.write(f"{ds} {slot!r} {time.time()!r}" + "\n")
            with ledger.open("a", encoding="utf-8") as fh:
                fh.write(w + "\n")
            done.append(w)
            cp_p.write_text(json.dumps(done), encoding="utf-8")

    code = 0
    if outcome == "HOLD":
        while not (root / f"release_{ds}").exists():
            time.sleep(0.1)
    elif outcome == "SAFETY":
        progress("STOPPED_SOURCE_SAFETY")
        code = 8
    elif outcome == "CONTRACT":
        progress("BLOCKED_SOURCE_CONTRACT")
        code = 4
    elif outcome == "INTERRUPT2":
        work(2)
        progress("INTERRUPTED")
        code = 130
    elif outcome == "FINISHED":
        work(len(WINDOWS))
        progress("FINISHED")
        rows = [{"state": "Tamil Nadu", "districts_available": 2, "districts_with_rainfall_agency": 2,
                 "districts_with_et_product": 2, "districts_with_observations": 2, "stations": 3,
                 "earliest_datatime": "2020-01-01", "latest_datatime": "2026-11-30",
                 "earliest_date": "2020-01-01", "latest_date": "2026-11-30"}]
        summ = {"generated_utc": now(), "source": {"dataset_code": "FAKE", "window_policy": "calendar_year"},
                "period": {"start": "2020-01-01", "end": "2026-11-30"}, "states": rows,
                "counters": {"observations_saved": 10 * len(done), "discovery_tasks": {"DONE": 3},
                             "last_successful_request_utc": now()},
                "products": [], "unattempted_or_retryable_windows": 0, "complete": True, "unresolved_items": 0,
                "coverage_files": [], "partitions": {"rows_written": 10 * len(done)}}
        (root / q["summary_file"]).write_text(json.dumps(summ), encoding="utf-8")
    lock.unlink(missing_ok=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
