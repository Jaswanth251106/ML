"""AquaViz environmental collection pipeline: groundwater -> rainfall -> evapotranspiration.

Coordination only. The three collectors keep their own CLIs, checkpoints, approval flags and safeguards:

* Groundwater (Level 1) is **monitored read-only**. It is never started, stopped, signalled or queried with a
  request. It counts as FINISHED only from its recorded progress and finalize outputs (see ``groundwater_status``),
  never because a PID disappeared.
* Rainfall (Level 2) is launched with its own command once groundwater is FINISHED and the rainfall queue carries
  an explicit approval (approved=true with approved_by and approved_on).
* ET (Level 3) is launched the same way once rainfall is FINISHED and the ET queue is approved.

Commands (from E:\\classification):
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --run       start, or resume, the pipeline
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --resume    same as --run (idempotent)
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --status    read-only status of all three levels
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approval-request   print the approval request
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approve rainfall et --approved-by "NAME"
                                                    record the operator's explicit approval (operator only)

To stop safely: create logs\\collection_pipeline\\STOP (the running collector is asked to stop at its next
request boundary through its own STOP file), or press Ctrl+C once in the pipeline's window.

PARALLEL MODE (chosen explicitly; sequential stays the default, config "mode"):
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --run --mode parallel      start or resume
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --resume --mode parallel   same (idempotent)
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --status [--mode parallel]
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approval-request --mode parallel
    .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approve rainfall et --mode parallel --approved-by "NAME"
Rainfall and ET run at the same time, each as its own child (``--parallel``), alongside groundwater, which stays
monitored only. Only the predecessor ORDER is dropped. Every launch still needs the dataset's approval, the
operator's acceptance of config/collection_parallel.json (hash-checked), the read-only source-safety gate, disk and
checkpoint checks; each collector keeps its own lock, checkpoint, logs and retries, and both share one India-WRIS
request pacer. A collector already running (launched by hand or by an earlier controller) is adopted by monitoring,
never launched twice. One failed collector never stops the other.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from collection_parallel import source_gate as sg
from collection_parallel.shared_pacer import read_state as read_pacer_state

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config" / "collection_pipeline.json"
DATASETS = ("rainfall", "et")                 # launched in this order; groundwater is only monitored
PREDECESSOR = {"rainfall": "groundwater", "et": "rainfall"}
GW_DONE_STATES = {"COMPLETE", "COMPLETE_WITH_UNRESOLVED"}
GW_ACTIVE_STATES = {"RUNNING", "STARTING", "COLLECTING", "WAITING"}
COLLECTOR_ACTIVE_STATES = {"RUNNING", "COLLECTING", "STARTING", "DISCOVERING", "CALIBRATING", "EXPORTING"}
RESUMABLE_OUTCOMES = {"INTERRUPTED", "STOPPED_SOURCE_UNAVAILABLE", "STOPPED_BY_OPERATOR", "INCOMPLETE",
                      "NO_PROGRESS_REPORT", "EXITED_UNEXPECTEDLY"}
EXIT_OK, EXIT_BLOCKED, EXIT_REFUSED, EXIT_STOPPED = 0, 4, 6, 7


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_ts(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def read_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_atomic(p: Path, doc) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def pid_alive(pid) -> bool:
    """Liveness without signalling: on Windows os.kill(pid, 0) would terminate the process."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5             # access denied: the process exists
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259                        # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)                                     # POSIX: signal 0 only probes
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def python_processes() -> list[tuple[int, str]] | None:
    """(pid, command line) of running python processes, or None when the scan is unavailable. Read-only."""
    if sys.platform != "win32":
        return None
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = []
    for line in r.stdout.splitlines():
        pid, _, cmd = line.partition("\t")
        if pid.strip().isdigit():
            out.append((int(pid), cmd))
    return out


def lock_pid(p: Path):
    doc = read_json(p)
    return doc.get("pid") if isinstance(doc, dict) else None


def dir_bytes(p: Path) -> int | None:
    if not p.exists():
        return None
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


class LockBusy(RuntimeError):
    pass


class PipelineLock:
    """One orchestrator at a time. A lock whose PID is gone is stale and taken over."""

    def __init__(self, path: Path, mode: str = "sequential") -> None:
        self.path, self.held, self.mode = Path(path), False, mode

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                pid = lock_pid(self.path)
                if pid_alive(pid):
                    raise LockBusy(f"another collection pipeline (PID {pid}) holds {self.path}")
                self.path.unlink(missing_ok=True)
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(), "started_utc": utcnow(), "mode": self.mode}, fh)
            self.held = True
            return
        raise LockBusy(f"could not acquire {self.path}")

    def release(self) -> None:
        if self.held:
            self.path.unlink(missing_ok=True)
            self.held = False


class Pipeline:
    def __init__(self, root: Path = ROOT, cfg: dict | None = None, *, scan=python_processes, sleeper=time.sleep,
                 out=print) -> None:
        self.root = Path(root)
        self.cfg = cfg if cfg is not None else json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        self.scan, self.sleeper, self.out = scan, sleeper, out
        self.state_path = self.p(self.cfg["state_file"])
        self.log_dir = self.p(self.cfg["log_dir"])
        self.stop_file = self.p(self.cfg["stop_file"])
        self.lock = PipelineLock(self.p(self.cfg["lock_file"]))
        self.child: subprocess.Popen | None = None
        self.child_meta: dict = {}
        self.interrupted = False
        self._procs: list | None = None
        self.state = self.load_state()

    # ------------------------------------------------------------------ helpers
    def p(self, rel) -> Path:
        q = Path(rel)
        return q if q.is_absolute() else self.root / q

    def load_state(self) -> dict:
        st = read_json(self.state_path) if self.state_path.exists() else None
        if not isinstance(st, dict):
            st = {"schema": "aquaviz.collection_pipeline.v1", "pipeline_status": "NOT_STARTED", "created_utc": utcnow(),
                  "datasets": {}, "events": []}
        for k in ("groundwater", "rainfall", "et"):
            st["datasets"].setdefault(k, {})
        for k in DATASETS:
            st["datasets"][k].setdefault("launches", 0)
            st["datasets"][k].setdefault("runs_without_progress", 0)
        return st

    def save_state(self) -> None:
        self.state["updated_utc"] = utcnow()
        self.state["events"] = self.state.get("events", [])[-60:]
        write_atomic(self.state_path, self.state)

    def event(self, msg: str) -> None:
        line = f"{utcnow()} {msg}"
        self.state.setdefault("events", []).append(line)
        self.out(line)
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with (self.log_dir / "pipeline.log").open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def processes(self, refresh: bool = False) -> list | None:
        if refresh or self._procs is None:
            self._procs = self.scan()
        return self._procs

    def matching(self, regex: str, readonly: str | None = None) -> list[tuple[int, str]]:
        rx, ro = re.compile(regex), re.compile(readonly) if readonly else None
        return [(pid, cmd) for pid, cmd in (self.processes() or [])
                if pid != os.getpid() and rx.search(cmd or "") and not (ro and ro.search(cmd or ""))]

    def queue(self, ds: str) -> dict:
        return read_json(self.p(self.cfg[ds]["queue_file"])) or {}

    def collector_cfg(self, ds: str) -> dict:
        return read_json(self.p(self.cfg[ds]["config_file"])) or {}

    def approval(self, ds: str) -> tuple[bool, str]:
        a = (self.queue(ds).get("live_collection_approval") or {})
        if a.get("approved") is not True:
            return False, "not approved (live_collection_approval.approved is not true)"
        if not a.get("approved_by") or not a.get("approved_on"):
            return False, "approval record incomplete: approved_by and approved_on are required"
        return True, f"approved by {a['approved_by']} on {a['approved_on']}"

    # ------------------------------------------------------------------ groundwater (read-only)
    def groundwater_status(self) -> dict:
        g = self.cfg["groundwater"]
        prog_path = self.p(g["progress_file"])
        doc = read_json(prog_path) if prog_path.exists() else None
        info = {"status": "UNKNOWN", "detail": "", "progress_file": g["progress_file"]}
        if not isinstance(doc, dict):
            info["detail"] = f"{g['progress_file']} missing or unreadable: completion cannot be proven"
            return info
        sel = doc.get("selected_states") or {}
        info.update({
            "runner_state": doc.get("runner_state"), "runner_pid": doc.get("runner_pid"),
            "progress_updated_utc": doc.get("updated_utc"), "blocker": doc.get("blocker"),
            "current_authorization": (doc.get("current") or {}).get("authorization_id"),
            "current_window": (doc.get("current") or {}).get("last_requested_window"),
            "four_state_verified_readings": sum((v or {}).get("verified_readings") or 0 for v in sel.values()),
            "four_state_districts_processed": sum((v or {}).get("districts_processed") or 0 for v in sel.values()),
            "four_state_pending_windows": sum((v or {}).get("pending_windows") or 0 for v in sel.values()),
            "four_state_unresolved_windows": sum((v or {}).get("unresolved_windows") or 0 for v in sel.values()),
            "states": {s: {k: (v or {}).get(k) for k in ("status", "verified_readings", "districts_processed",
                                                       "pending_windows", "unresolved_windows", "authorization_id",
                                                       "requests_used", "requests_cap")} for s, v in sel.items()},
            "m3_checkpoint_verified_all_states": (doc.get("m3_checkpoint") or {}).get("verified_observations"),
            "legacy_holdings_not_counted": doc.get("legacy_not_counted"),
        })
        active = []
        state = str(doc.get("runner_state") or "")
        if state.upper() in GW_ACTIVE_STATES and pid_alive(doc.get("runner_pid")):
            active.append(f"runner_state {state}, PID {doc.get('runner_pid')} alive")
        for rel in g.get("lock_files", []):
            pid = lock_pid(self.p(rel)) if self.p(rel).exists() else None
            if pid_alive(pid):
                active.append(f"{rel} held by live PID {pid}")
        procs = self.matching(g["process_regex"])
        active += [f"groundwater process PID {pid}" for pid, _ in procs]
        if self.processes() is None:
            info["scan_note"] = "process scan unavailable; relied on progress and lock files"
        if active:
            info.update(status="RUNNING", detail="; ".join(active))
            return info
        if state != "QUEUE_FINISHED":
            why = {"STOPPED_BLOCKER": f"stopped on a blocker: {doc.get('blocker')}",
                   "STOPPED_BY_OPERATOR": "stopped by the operator with authorized work pending",
                   "INTERRUPTED": "interrupted with authorized work pending"}.get(
                state, f"runner_state {state or 'n/a'} but no groundwater process is running (stopped without "
                       f"recording an end state)")
            info.update(status="STOPPED_INCOMPLETE", detail=why + "; the pipeline never restarts groundwater")
            return info
        not_done = {s: v.get("status") for s, v in sel.items() if (v or {}).get("status") not in GW_DONE_STATES
                    or (v or {}).get("pending_windows")}
        if not sel:
            not_done = {"(none)": "no selected_states in progress file"}
        if not_done or doc.get("blocker"):
            info.update(status="STOPPED_INCOMPLETE",
                        detail=f"QUEUE_FINISHED but authorized work remains: {not_done}"
                               + (f"; blocker {doc.get('blocker')}" if doc.get("blocker") else "")
                               + ". A budget-exhausted or stalled authorization is not FINISHED.")
            return info
        summ = read_json(self.p(g["summary_file"])) if self.p(g["summary_file"]).exists() else None
        t_sum = parse_ts((summ or {}).get("generated_utc"))
        t_prog = parse_ts(doc.get("updated_utc"))
        if not summ or not t_sum or not t_prog or t_sum < t_prog:
            info.update(status="STOPPED_INCOMPLETE",
                        detail=f"QUEUE_FINISHED but the finalize summary {g['summary_file']} is missing or older than "
                               f"the progress file; the operator runs 'collect_nationwide.py --queue "
                               f"config\\groundwater_four_state_queue.json --finalize' (no request)")
            return info
        info.update(status="FINISHED", detail="QUEUE_FINISHED, all selected states complete, finalize summary present",
                    summary_generated_utc=summ.get("generated_utc"))
        return info

    # ------------------------------------------------------------------ rainfall / ET (read-only evaluation)
    def collector_status(self, ds: str) -> dict:
        c = self.cfg[ds]
        q = self.queue(ds)
        ccfg = self.collector_cfg(ds)
        st = ccfg.get("storage", {})
        prog_rel, summ_rel = q.get("progress_file"), q.get("summary_file")
        prog = read_json(self.p(prog_rel)) if prog_rel and self.p(prog_rel).exists() else None
        lock_rel = Path(st.get("log_dir", f"logs/{ds}_collection")) / "collector.lock"
        approved, appr_note = self.approval(ds)
        info = {"status": "UNKNOWN", "detail": "", "approved": approved, "approval": appr_note,
                "progress_file": prog_rel, "summary_file": summ_rel, "checkpoint": st.get("checkpoint_path"),
                "lock_file": lock_rel.as_posix()}
        if isinstance(prog, dict):
            info.update({k: prog.get(k) for k in ("process_status", "updated_utc", "dataset_code", "window_policy",
                                                  "observations_saved", "districts_processed", "source_districts",
                                                  "pending_windows", "unresolved_windows", "confirmed_empty_windows",
                                                  "api_requests_transmitted", "last_successful_request_utc",
                                                  "discovery_tasks", "windows_by_status", "current")})
        active = []
        lp = lock_pid(self.p(lock_rel)) if self.p(lock_rel).exists() else None
        if pid_alive(lp):
            active.append(f"{lock_rel.as_posix()} held by live PID {lp}")
        else:
            lp = None
        procs = self.matching(c["process_regex"], c.get("readonly_flags_regex"))
        active += [f"collector process PID {pid}" for pid, _ in procs if pid != lp]
        if active:
            info.update(status="RUNNING", detail="; ".join(active), pid=lp if lp else procs[0][0])
            return info
        if not isinstance(prog, dict):
            cp_exists = bool(st.get("checkpoint_path")) and self.p(st["checkpoint_path"]).exists()
            info.update(status="NOT_STARTED" if not cp_exists else "INCOMPLETE",
                        detail="no progress file yet" + ("; checkpoint exists, resumable" if cp_exists else ""))
            return info
        ps = str(prog.get("process_status") or "")
        if ps == "FINISHED":
            summ = read_json(self.p(summ_rel)) if summ_rel and self.p(summ_rel).exists() else None
            t_sum, t_prog = parse_ts((summ or {}).get("generated_utc")), parse_ts(prog.get("updated_utc"))
            if not summ or not t_sum or (t_prog and t_sum < t_prog):
                info.update(status="INCOMPLETE", detail="collector reported FINISHED but its final summary is missing "
                                                        "or older than the progress file (export not completed)")
                return info
            disc = (summ.get("counters") or {}).get("discovery_tasks") or prog.get("discovery_tasks") or {}
            left = summ.get("unattempted_or_retryable_windows")
            src_info = summ.get("source") or {}
            code = src_info.get("dataset_code")
            problems = []
            if code is None and not (src_info.get("catalogue_status") == "NOT_LISTED" and src_info.get("discovery_mode") == "VERIFIED_SOURCE_REGISTRY"):
                problems.append("no dataset code resolved")
            if left is None or left > 0:
                problems.append(f"{left} unattempted or retryable windows")
            if disc.get("PENDING") or disc.get("FAILED"):
                problems.append(f"discovery tasks open {disc}")
            if problems:
                info.update(status="INCOMPLETE", detail="; ".join(problems))
                return info
            info.update(status="FINISHED", detail=f"final summary {summ_rel} complete for the approved scope "
                                                  f"(unresolved items {summ.get('unresolved_items')}, documented)",
                        summary_generated_utc=summ.get("generated_utc"))
            return info
        blocking = set(self.cfg["restart"]["blocking_outcomes"])
        if ps in blocking:
            info.update(status="BLOCKED", detail=f"collector stopped with {ps}; see its run log")
        elif ps in COLLECTOR_ACTIVE_STATES:
            info.update(status="INCOMPLETE", detail=f"progress says {ps} but no collector process is running "
                                                    f"(stopped without recording an end state); resumable")
        else:
            info.update(status="INCOMPLETE", detail=f"last run ended {ps or 'unknown'}; resumable from its checkpoint")
        return info

    def progress_marker(self, ds: str) -> tuple:
        """What a run changes in the collector's checkpoint, as seen in its progress file."""
        q = self.queue(ds)
        prog = read_json(self.p(q.get("progress_file", ""))) if q.get("progress_file") else None
        if not isinstance(prog, dict):
            return (None,)
        w = prog.get("windows_by_status") or {}
        return (prog.get("observations_saved"), prog.get("dataset_code"), prog.get("window_policy"),
                json.dumps(prog.get("discovery_tasks") or {}, sort_keys=True),
                w.get("COMPLETE", 0), w.get("CONFIRMED_EMPTY", 0), w.get("SPLIT", 0), w.get("REVIEW_REQUIRED", 0),
                w.get("PENDING", 0), w.get("PARTIAL", 0))

    # ------------------------------------------------------------------ launch preconditions
    def checkpoint_ok(self, ds: str) -> tuple[bool, str]:
        rel = (self.collector_cfg(ds).get("storage") or {}).get("checkpoint_path")
        if not rel or not self.p(rel).exists():
            return True, "no checkpoint yet (first run creates it)"
        try:
            con = sqlite3.connect(f"file:{self.p(rel).as_posix()}?mode=ro", uri=True, timeout=30)
            try:
                r = con.execute("PRAGMA quick_check").fetchone()[0]
            finally:
                con.close()
        except sqlite3.Error as exc:
            return False, f"checkpoint {rel} cannot be read: {exc}"
        return (r == "ok"), f"checkpoint {rel} quick_check: {r}"

    def disk_ok(self, ds: str) -> tuple[bool, str]:
        need = float(self.cfg[ds].get("min_free_gib_before_launch", 5))
        free = shutil.disk_usage(self.root).free / 1024 ** 3
        return free >= need, f"free {free:.1f} GiB on the project drive (launch needs {need:g} GiB)"

    def preflight(self, ds: str, statuses: dict) -> list[str]:
        problems = []
        pred = PREDECESSOR[ds]
        if statuses[pred]["status"] != "FINISHED":
            problems.append(f"{pred} is {statuses[pred]['status']}")
        if ds == "et" and statuses["groundwater"]["status"] != "FINISHED":
            problems.append(f"groundwater is {statuses['groundwater']['status']}")
        ok, note = self.approval(ds)
        if not ok:
            problems.append(f"{ds} {note}")
        if statuses[ds]["status"] == "RUNNING":
            problems.append(f"a {ds} collector is already running ({statuses[ds]['detail']})")
        for check in (self.disk_ok, self.checkpoint_ok):
            ok, note = check(ds)
            if not ok:
                problems.append(note)
        return problems

    # ------------------------------------------------------------------ child process
    def command(self, ds: str) -> list[str]:
        cmd = list(self.cfg[ds]["command"])
        if cmd and ("/" in cmd[0] or "\\" in cmd[0]) and not Path(cmd[0]).is_absolute():
            cmd[0] = str(self.p(cmd[0]))
        return cmd

    def launch(self, ds: str) -> None:
        if self.child is not None and self.child.poll() is None:
            raise RuntimeError("refusing to launch a second child while one is running")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        out_p, err_p = self.log_dir / f"{ds}_{stamp}.stdout.log", self.log_dir / f"{ds}_{stamp}.stderr.log"
        cmd = self.command(ds)
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        with out_p.open("ab") as fo, err_p.open("ab") as fe:
            self.child = subprocess.Popen(cmd, cwd=str(self.root), stdout=fo, stderr=fe, stdin=subprocess.DEVNULL,
                                          env=env)
        d = self.state["datasets"][ds]
        d["launches"] += 1
        d.setdefault("first_started_utc", utcnow())
        self.child_meta = {"dataset": ds, "pid": self.child.pid, "started_utc": utcnow(), "marker": self.progress_marker(ds),
                           "stdout_log": out_p.relative_to(self.root).as_posix(),
                           "stderr_log": err_p.relative_to(self.root).as_posix(), "command": cmd}
        self.state.update(active_dataset=ds, active_child_pid=self.child.pid,
                          active_child_started_utc=self.child_meta["started_utc"],
                          active_child_logs=[self.child_meta["stdout_log"], self.child_meta["stderr_log"]],
                          pipeline_status="RUNNING", blocker=None)
        d.update(last_started_utc=self.child_meta["started_utc"], status="RUNNING")
        self.event(f"launched {ds} collector PID {self.child.pid} (launch {d['launches']}): {' '.join(cmd)}")
        self.save_state()

    def forward_stop(self, ds: str) -> Path | None:
        """Ask the running collector to stop through its own supported STOP file."""
        log_dir = (self.collector_cfg(ds).get("storage") or {}).get("log_dir")
        if not log_dir:
            return None
        f = self.p(log_dir) / "STOP"
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"requested by collection_pipeline PID {os.getpid()} at {utcnow()}\n", encoding="utf-8")
            self.event(f"stop requested: created {f.relative_to(self.root).as_posix()} for the {ds} collector")
            return f
        return None

    def wait_child(self) -> int:
        ds = self.child_meta["dataset"]
        poll = float(self.cfg.get("poll_seconds_child", 30))
        forwarded = None
        while True:
            code = self.child.poll()
            if code is not None:
                break
            if forwarded is None and (self.interrupted or self.stop_file.exists()):
                forwarded = self.forward_stop(ds) or Path()
            if poll > 0:
                self.nap(poll)
            else:
                time.sleep(0.05)                            # tests: poll the fake child without spinning
        if forwarded and forwarded.name == "STOP" and forwarded.exists():
            forwarded.unlink(missing_ok=True)               # the collector exited before reading it
        self.child = None
        return code

    def after_exit(self, ds: str, code: int) -> str:
        """Record the child's outcome. Returns CONTINUE, RETRY_LATER, BLOCKED or STOPPED."""
        meta = self.child_meta
        d = self.state["datasets"][ds]
        q = self.queue(ds)
        prog = read_json(self.p(q.get("progress_file", ""))) if q.get("progress_file") else None
        fresh = isinstance(prog, dict) and (parse_ts(prog.get("updated_utc")) or datetime.min.replace(tzinfo=timezone.utc)) \
            >= (parse_ts(meta["started_utc"]) or datetime.max.replace(tzinfo=timezone.utc))
        outcome = str(prog.get("process_status")) if fresh else ("NO_PROGRESS_REPORT" if code not in (2, 3, 6) else
                                                                 {2: "NOT_APPROVED", 3: "PREDECESSOR_ACTIVE",
                                                                  6: "COLLECTOR_LOCKED"}[code])
        st = self.collector_status(ds)
        progressed = self.progress_marker(ds) != meta["marker"]
        d.update(last_exit_code=code, last_outcome=outcome, last_ended_utc=utcnow(), status=st["status"],
                 last_observations_saved=st.get("observations_saved"))
        self.state.update(active_dataset=None, active_child_pid=None, active_child_started_utc=None)
        self.event(f"{ds} collector PID {meta['pid']} exited {code}: outcome {outcome}; status now {st['status']} "
                   f"({st['detail']}); checkpoint progressed: {progressed}")
        r = self.cfg["restart"]
        if st["status"] == "FINISHED":
            d.update(finished_utc=utcnow(), runs_without_progress=0)
            self.state["last_completed_collector"] = ds
            return "CONTINUE"
        if outcome in r["blocking_outcomes"] or code in r["blocking_exit_codes"] or st["status"] == "BLOCKED":
            self.block(ds, f"{ds} collector stopped with {outcome} (exit {code}); not restarted. Logs: "
                           f"{meta['stdout_log']}, {meta['stderr_log']}")
            return "BLOCKED"
        if outcome == "STOPPED_BY_OPERATOR":
            # via the pipeline (STOP file, Ctrl+C) or the collector's own STOP file: either way the operator asked
            # for a stop, so the pipeline stops too and a later --resume continues from the checkpoint
            return "STOPPED"
        if code in (3, 6):                                  # predecessor still active / another writer: wait
            return "RETRY_LATER"
        d["runs_without_progress"] = 0 if progressed else d["runs_without_progress"] + 1
        if d["runs_without_progress"] >= int(r["max_runs_without_progress"]):
            self.block(ds, f"{ds} collector made no checkpoint progress in {d['runs_without_progress']} consecutive "
                           f"runs (last outcome {outcome}, exit {code}); not restarted. Logs: {meta['stderr_log']}")
            return "BLOCKED"
        if d["launches"] >= int(r["max_launches_per_dataset"]):
            self.block(ds, f"{ds} reached max_launches_per_dataset ({d['launches']})")
            return "BLOCKED"
        return "RETRY_LATER"

    def block(self, ds: str, why: str) -> None:
        self.state["datasets"][ds]["status"] = "BLOCKED"
        self.state["datasets"][ds]["blocker"] = why
        self.state.update(pipeline_status="BLOCKED", blocker=why)
        self.event("BLOCKED: " + why)

    def nap(self, seconds: float) -> None:
        """Sleep in short slices so STOP and Ctrl+C are honoured promptly (counts slices, so a fake sleeper works)."""
        left = float(seconds)
        while left > 0 and not self.interrupted and not self.stop_file.exists():
            chunk = min(5.0, left)
            self.sleeper(chunk)
            left -= chunk

    # ------------------------------------------------------------------ evaluation and main loop
    def evaluate(self) -> dict:
        self._procs = None                              # one process scan per cycle
        s = {"groundwater": self.groundwater_status()}
        for ds in DATASETS:
            s[ds] = self.collector_status(ds)
        if self.child is not None and self.child.poll() is None:
            s[self.child_meta["dataset"]].update(status="RUNNING", pid=self.child.pid)
        for k, v in s.items():
            d = self.state["datasets"][k]
            d.update(status=v["status"], detail=v["detail"], checked_utc=utcnow())
            for f in ("observations_saved", "four_state_verified_readings", "approved", "approval",
                      "m3_checkpoint_verified_all_states", "process_status"):
                if f in v:
                    d[f] = v[f]
        return s

    def step(self, retry_blocked: bool = False) -> str:
        """One decision. Returns WAIT, LAUNCHED, FINISHED, BLOCKED."""
        s = self.evaluate()
        if all(s[k]["status"] == "FINISHED" for k in ("groundwater", "rainfall", "et")):
            self.finish(s)
            return "FINISHED"
        prev_block = self.state.get("blocker")
        for ds in DATASETS:
            if s[ds]["status"] == "FINISHED":
                continue
            if s[ds]["status"] == "RUNNING":
                self.state.update(pipeline_status="RUNNING", active_dataset=ds,
                                  active_child_pid=s[ds].get("pid"), blocker=None)
                return "WAIT"
            if s[ds]["status"] == "BLOCKED" and not retry_blocked:
                self.block(ds, f"{ds}: {s[ds]['detail']} (rerun with --retry-blocked after fixing the cause)")
                return "BLOCKED"
            if self.state["datasets"][ds].get("blocker") and not retry_blocked:
                self.state.update(pipeline_status="BLOCKED", blocker=self.state["datasets"][ds]["blocker"])
                return "BLOCKED"
            pred = PREDECESSOR[ds]
            if s[pred]["status"] != "FINISHED" or (ds == "et" and s["groundwater"]["status"] != "FINISHED"):
                waiting_on = "groundwater" if s["groundwater"]["status"] != "FINISHED" else pred
                status = "WAITING_FOR_GROUNDWATER" if waiting_on == "groundwater" else "WAITING_FOR_RAINFALL"
                gw = s["groundwater"]
                blocker = (f"groundwater {gw['status']}: {gw['detail']}" if gw["status"] in
                           ("STOPPED_INCOMPLETE", "UNKNOWN") else None)
                self.state.update(pipeline_status=status, blocker=blocker, active_dataset=None, active_child_pid=None)
                if blocker and blocker != prev_block:
                    self.event(f"waiting: {blocker}")
                return "WAIT"
            problems = self.preflight(ds, s)
            if problems:
                not_approved = not s[ds]["approved"]
                self.state.update(pipeline_status="WAITING_FOR_APPROVAL" if not_approved else "WAITING_FOR_PREFLIGHT",
                                  blocker=f"{ds} not launched: " + "; ".join(problems))
                if self.state["blocker"] != prev_block:
                    self.event(self.state["blocker"])
                return "WAIT"
            self.state["datasets"][ds].pop("blocker", None)
            self.launch(ds)
            return "LAUNCHED"
        return "WAIT"

    def finish(self, s: dict) -> None:
        summary = build_final_summary(self, s)
        write_atomic(self.p(self.cfg["final_summary_file"]), summary)
        self.state.update(pipeline_status="FINISHED", finished_utc=utcnow(), blocker=None, active_dataset=None,
                          active_child_pid=None, final_summary=self.cfg["final_summary_file"])
        self.state["last_completed_collector"] = self.state.get("last_completed_collector") or "et"
        self.event(f"all three collections FINISHED; final summary written to {self.cfg['final_summary_file']}")

    def run(self, retry_blocked: bool = False, max_cycles: int | None = None) -> int:
        try:
            self.lock.acquire()
        except LockBusy as exc:
            self.out(f"REFUSED: {exc}. Use --status to watch it.")
            return EXIT_REFUSED
        old_int = signal.getsignal(signal.SIGINT)

        def on_int(signum, frame):
            self.interrupted = True
        if threading_main():
            signal.signal(signal.SIGINT, on_int)
            if hasattr(signal, "SIGBREAK"):
                signal.signal(signal.SIGBREAK, on_int)
        try:
            self.state.update(controller_pid=os.getpid(), controller_started_utc=utcnow(),
                              pipeline_status=self.state.get("pipeline_status") or "STARTING")
            self.state.setdefault("pipeline_first_started_utc", utcnow())
            if retry_blocked:
                for ds in DATASETS:
                    self.state["datasets"][ds].pop("blocker", None)
                    self.state["datasets"][ds]["runs_without_progress"] = 0
            self.event(f"pipeline controller start PID {os.getpid()} (retry_blocked={retry_blocked})")
            cycles = 0
            while True:
                cycles += 1
                if self.interrupted or self.stop_file.exists():
                    return self.stopped()
                res = self.step(retry_blocked)
                retry_blocked = False
                self.save_state()
                if res == "FINISHED":
                    return EXIT_OK
                if res == "BLOCKED":
                    self.out(render_status(self.state, self.evaluate_snapshot()))
                    return EXIT_BLOCKED
                if res == "LAUNCHED":
                    ds = self.child_meta["dataset"]
                    code = self.wait_child()
                    verdict = self.after_exit(ds, code)
                    self.save_state()
                    if verdict == "BLOCKED":
                        return EXIT_BLOCKED
                    if verdict == "STOPPED" or self.interrupted or self.stop_file.exists():
                        return self.stopped()
                    if verdict == "RETRY_LATER":
                        out = self.state["datasets"][ds].get("last_outcome")
                        delay = (self.cfg["restart"]["delay_seconds_after_source_unavailable"]
                                 if out == "STOPPED_SOURCE_UNAVAILABLE"
                                 else self.cfg["restart"]["delay_seconds_after_interruption"])
                        self.event(f"{ds}: resuming from its checkpoint in {delay}s")
                        self.nap(float(delay))
                else:
                    self.nap(float(self.cfg.get("poll_seconds_waiting", 300)))
                if max_cycles is not None and cycles >= max_cycles:
                    self.state["controller_pid"] = None
                    self.save_state()
                    return EXIT_OK
        finally:
            if self.child is not None and self.child.poll() is None:
                # Controller exiting while its child runs (e.g. an exception): the collector keeps its own lock and
                # checkpoint; a later --resume adopts it by monitoring, never by launching a second one.
                self.event(f"controller exiting; {self.child_meta.get('dataset')} collector PID {self.child.pid} "
                           f"left running under its own lock")
            self.state["controller_pid"] = None
            try:
                self.save_state()
            finally:
                self.lock.release()
                if threading_main():
                    signal.signal(signal.SIGINT, old_int)

    def stopped(self) -> int:
        if self.stop_file.exists():
            self.stop_file.rename(self.stop_file.with_name(
                f"STOP.honoured_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"))
        self.state.update(pipeline_status="STOPPED_BY_OPERATOR", active_dataset=None, active_child_pid=None)
        self.event("pipeline stopped by the operator; rerun with --resume to continue from the checkpoints")
        self.save_state()
        return EXIT_STOPPED

    def evaluate_snapshot(self) -> dict:
        s = {"groundwater": self.groundwater_status()}
        for ds in DATASETS:
            s[ds] = self.collector_status(ds)
        return s


class ParallelPipeline(Pipeline):
    """Parallel mode: rainfall and ET as concurrent children, groundwater monitored only.

    Differences from the sequential Pipeline, and only these:
    * no predecessor order: a dataset launches when ITS OWN checks pass (approval, accepted parallel traffic policy,
      source-safety gate, disk, checkpoint health), whatever the other two are doing;
    * two children at once, each launched with ``--parallel`` (shared India-WRIS pacer inside the collectors);
    * a failure (blocker) of one dataset is recorded for that dataset only; the other keeps running.
    Same lock file as the sequential controller: only one controller of either mode at a time.
    """

    def __init__(self, root: Path = ROOT, cfg: dict | None = None, *, pcfg: dict | None = None, gate=None,
                 scan=python_processes, sleeper=time.sleep, out=print) -> None:
        cfg = cfg if cfg is not None else json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        self.pcfg = pcfg if pcfg is not None else (
            read_json(Path(root) / cfg.get("parallel", {}).get("config_file", sg.POLICY_FILE)) or {})
        cfg = dict(cfg, state_file=self.pcfg["controller"]["state_file"])
        super().__init__(root, cfg, scan=scan, sleeper=sleeper, out=out)
        self.lock.mode = "parallel"
        self.gate = gate or (lambda ds: sg.evaluate(self.root, ds, self.p(self.cfg[ds]["queue_file"]),
                                                    procs=self.processes()))
        self.children: dict[str, tuple[subprocess.Popen, dict]] = {}
        self.next_launch: dict[str, float] = {}
        self.operator_stopped: set[str] = set()
        self.state["mode"] = "parallel"

    # ------------------------------------------------------------------ evaluation
    def evaluate(self) -> dict:
        s = super().evaluate()
        for ds, (ch, _m) in self.children.items():
            if ch.poll() is None:
                s[ds].update(status="RUNNING", pid=ch.pid, detail=f"child PID {ch.pid} of this controller")
                self.state["datasets"][ds].update(status="RUNNING")
        return s

    def preflight_parallel(self, ds: str) -> list[str]:
        problems = []
        approved, note = self.approval(ds)
        if not approved:
            problems.append(f"{ds} {note}")
        for check in (self.disk_ok, self.checkpoint_ok):
            ok, note = check(ds)
            if not ok:
                problems.append(note)
        g = self.gate(ds)
        self.state.setdefault("request_safety", {})[ds] = {k: g.get(k) for k in (
            "ok", "rate_rps", "reasons", "pause_seconds", "evaluated_utc", "basis")}
        self.state["request_safety"]["facts"] = g.get("facts")
        if not g.get("ok"):
            for r in g.get("reasons") or ["source-safety gate refused"]:
                if r not in problems and not (r.startswith("live collection not approved") and not approved):
                    problems.append(r)
        return problems

    # ------------------------------------------------------------------ children
    def launch_ds(self, ds: str) -> None:
        if ds in self.children and self.children[ds][0].poll() is None:
            raise RuntimeError(f"refusing to launch a second {ds} child while one is running")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        out_p, err_p = self.log_dir / f"{ds}_parallel_{stamp}.stdout.log", self.log_dir / f"{ds}_parallel_{stamp}.stderr.log"
        cmd = self.command(ds) + ["--parallel"]
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        with out_p.open("ab") as fo, err_p.open("ab") as fe:
            ch = subprocess.Popen(cmd, cwd=str(self.root), stdout=fo, stderr=fe, stdin=subprocess.DEVNULL, env=env)
        d = self.state["datasets"][ds]
        d["launches"] += 1
        d.setdefault("first_started_utc", utcnow())
        meta = {"dataset": ds, "pid": ch.pid, "started_utc": utcnow(), "marker": self.progress_marker(ds),
                "stdout_log": out_p.relative_to(self.root).as_posix(),
                "stderr_log": err_p.relative_to(self.root).as_posix(), "command": cmd}
        self.children[ds] = (ch, meta)
        self.state.setdefault("children", {})[ds] = {k: meta[k] for k in ("pid", "started_utc", "stdout_log",
                                                                           "stderr_log")}
        d.update(last_started_utc=meta["started_utc"], status="RUNNING")
        d.pop("waiting_on", None)
        self.event(f"launched {ds} collector PID {ch.pid} in parallel mode (launch {d['launches']}): {' '.join(cmd)}")
        self.save_state()

    def _fresh_outcome(self, ds: str, meta: dict) -> str | None:
        q = self.queue(ds)
        prog = read_json(self.p(q.get("progress_file", ""))) if q.get("progress_file") else None
        if not isinstance(prog, dict):
            return None
        t = parse_ts(prog.get("updated_utc"))
        start = parse_ts(meta["started_utc"])
        return str(prog.get("process_status")) if t and start and t >= start else None

    def reap(self, ds: str) -> str:
        ch, meta = self.children.pop(ds)
        code = ch.returncode if ch.returncode is not None else ch.wait()
        self.state.get("children", {}).pop(ds, None)
        d = self.state["datasets"][ds]
        if code == 8 or self._fresh_outcome(ds, meta) == "STOPPED_SOURCE_SAFETY":
            delay = float(self.pcfg["controller"].get("delay_seconds_after_source_safety", 600))
            self.next_launch[ds] = time.time() + delay
            st = self.collector_status(ds)
            d.update(last_exit_code=code, last_outcome="STOPPED_SOURCE_SAFETY", last_ended_utc=utcnow(),
                     status=st["status"], waiting_on="source-safety gate withdrew or refused permission")
            self.event(f"{ds} collector PID {meta['pid']} exited {code}: source-safety stop (resumable, not counted "
                       f"as a failure); gate re-checked before any relaunch, earliest in {delay:.0f}s")
            return "WAIT_SAFETY"
        self.child_meta = meta
        verdict = self.after_exit(ds, code)
        self.state.update(active_dataset=None, active_child_pid=None)
        if verdict == "STOPPED":
            self.operator_stopped.add(ds)
        elif verdict == "RETRY_LATER":
            out = d.get("last_outcome")
            r = self.cfg["restart"]
            delay = r["delay_seconds_after_source_unavailable"] if out == "STOPPED_SOURCE_UNAVAILABLE" \
                else r["delay_seconds_after_interruption"]
            self.next_launch[ds] = time.time() + float(delay)
            self.event(f"{ds}: resuming from its own checkpoint in {delay}s (other collectors unaffected)")
        return verdict

    # ------------------------------------------------------------------ one decision cycle
    def step(self, retry_blocked: bool = False) -> str:
        for ds, (ch, _m) in list(self.children.items()):
            if ch.poll() is not None:
                self.reap(ds)
        s = self.evaluate()
        if all(s[k]["status"] == "FINISHED" for k in ("groundwater", "rainfall", "et")):
            self.finish(s)
            return "FINISHED"
        waiting: dict[str, str] = {}
        blocked: list[str] = []
        for ds in DATASETS:
            d = self.state["datasets"][ds]
            st = s[ds]["status"]
            if st in ("FINISHED", "RUNNING"):
                d.pop("waiting_on", None)
                continue
            if ds in self.operator_stopped:
                waiting[ds] = "stopped by the operator; --resume --mode parallel continues it"
                continue
            if retry_blocked:
                d.pop("blocker", None)
                d["runs_without_progress"] = 0
            if st == "BLOCKED" or d.get("blocker"):
                d["blocker"] = d.get("blocker") or f"{ds}: {s[ds]['detail']} (rerun with --retry-blocked after fixing the cause)"
                blocked.append(ds)
                continue
            if time.time() < self.next_launch.get(ds, 0):
                waiting[ds] = d.get("waiting_on") or "resuming after a pause"
                continue
            problems = self.preflight_parallel(ds)
            if problems:
                d["waiting_on"] = "; ".join(problems)
                waiting[ds] = d["waiting_on"]
                continue
            self.launch_ds(ds)
            s[ds].update(status="RUNNING")
        running = [ds for ds in DATASETS if s[ds]["status"] == "RUNNING"]
        blockers = [self.state["datasets"][ds]["blocker"] for ds in blocked]
        notes = blockers + [f"{ds}: {w}" for ds, w in waiting.items()]
        self.state["blocker"] = "; ".join(notes) or None
        self.state["active_datasets"] = running
        if running:
            self.state["pipeline_status"] = "RUNNING"
            return "WAIT"
        open_ds = [ds for ds in DATASETS if s[ds]["status"] != "FINISHED"]
        if open_ds and all(ds in blocked or ds in self.operator_stopped for ds in open_ds):
            if blocked:
                self.state["pipeline_status"] = "BLOCKED"
                for b in blockers:
                    self.event("BLOCKED: " + b)
                return "BLOCKED"
            self.state["pipeline_status"] = "STOPPED_BY_OPERATOR"
            return "STOPPED"
        if not open_ds:
            self.state["pipeline_status"] = "WAITING_FOR_GROUNDWATER"
            gw = s["groundwater"]
            self.state["blocker"] = f"rainfall and ET FINISHED; groundwater {gw['status']}: {gw['detail']}"[:400]
            return "WAIT"
        # a dataset that has every operator decision but is held by safety checks outranks one awaiting approval
        def needs_operator(why: str) -> bool:
            w = why.lower()
            return any(k in w for k in ("not approved", "approval", "not accepted", "acceptance"))
        safety_held = [ds for ds, why in waiting.items() if not needs_operator(why)
                       and ds not in self.operator_stopped]
        self.state["pipeline_status"] = "WAITING_FOR_SOURCE_SAFETY" if safety_held else "WAITING_FOR_APPROVAL"
        return "WAIT"

    # ------------------------------------------------------------------ main loop
    def run(self, retry_blocked: bool = False, max_cycles: int | None = None) -> int:
        try:
            self.lock.acquire()
        except LockBusy as exc:
            self.out(f"REFUSED: {exc}. Use --status to watch it.")
            return EXIT_REFUSED
        old_int = signal.getsignal(signal.SIGINT)

        def on_int(signum, frame):
            self.interrupted = True
        if threading_main():
            signal.signal(signal.SIGINT, on_int)
            if hasattr(signal, "SIGBREAK"):
                signal.signal(signal.SIGBREAK, on_int)
        try:
            self.state.update(controller_pid=os.getpid(), controller_started_utc=utcnow(), mode="parallel",
                              pipeline_status=self.state.get("pipeline_status") or "STARTING")
            self.state.setdefault("pipeline_first_started_utc", utcnow())
            self.event(f"parallel controller start PID {os.getpid()} (retry_blocked={retry_blocked})")
            cycles = 0
            while True:
                cycles += 1
                if self.interrupted or self.stop_file.exists():
                    return self.stop_all()
                res = self.step(retry_blocked)
                retry_blocked = False
                self.save_state()
                if res == "FINISHED":
                    return EXIT_OK
                if res == "BLOCKED":
                    self.out(render_parallel_status(self.state, self.evaluate_snapshot(), self.safety_snapshot()))
                    return EXIT_BLOCKED
                if res == "STOPPED":
                    return self.stopped()
                if max_cycles is not None and cycles >= max_cycles:
                    return EXIT_OK
                poll = float(self.cfg.get("poll_seconds_child", 30) if self.children
                             else self.cfg.get("poll_seconds_waiting", 300))
                if poll > 0:
                    self.nap(poll)
                else:
                    time.sleep(0.05)                    # tests: poll fake children without spinning
        finally:
            for ds, (ch, _m) in self.children.items():
                if ch.poll() is None:
                    self.event(f"controller exiting; {ds} collector PID {ch.pid} left running under its own lock "
                               f"(a later --resume --mode parallel adopts it, never launches a second one)")
            self.state["controller_pid"] = None
            try:
                self.save_state()
            finally:
                self.lock.release()
                if threading_main():
                    signal.signal(signal.SIGINT, old_int)

    def stop_all(self) -> int:
        """Operator stop: ask each running child to stop through its own STOP file, wait, record, exit."""
        for ds, (ch, _m) in self.children.items():
            if ch.poll() is None:
                self.forward_stop(ds)
        while any(ch.poll() is None for ch, _m in self.children.values()):
            time.sleep(0.2)
        for ds in list(self.children):
            self.reap(ds)
            f = self.p((self.collector_cfg(ds).get("storage") or {}).get("log_dir", f"logs/{ds}_collection")) / "STOP"
            f.unlink(missing_ok=True)                   # exited before reading it
        return self.stopped()

    def safety_snapshot(self) -> dict:
        """Read-only request-safety view for --status: gate facts and the shared pacer's state."""
        out = {"gates": {}}
        for ds in DATASETS:
            try:
                out["gates"][ds] = sg.evaluate(self.root, ds, self.p(self.cfg[ds]["queue_file"]), procs=self.processes())
            except Exception as exc:                    # status must never crash
                out["gates"][ds] = {"ok": False, "reasons": [f"gate evaluation failed: {exc}"], "facts": {}}
        pfile = self.pcfg.get("pacer_state_file")
        out["pacer"] = read_pacer_state(self.p(pfile)) if pfile and self.p(pfile).exists() else None
        return out


def threading_main() -> bool:
    import threading
    return threading.current_thread() is threading.main_thread()


# ---------------------------------------------------------------------- status display
def render_status(state: dict, s: dict) -> str:
    gw, rf, et = s["groundwater"], s["rainfall"], s["et"]

    def cur(v):
        c = v.get("current") or {}
        return c

    lines = ["AQUAVIZ - ENVIRONMENTAL DATA COLLECTION (Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu)", ""]
    lines += ["LEVEL 1 - GROUNDWATER (monitored only)",
              f"Status: {gw['status']}  ({gw.get('detail', '')[:200]})",
              f"Runner state: {gw.get('runner_state')}  PID {gw.get('runner_pid')}  updated {gw.get('progress_updated_utc')}",
              f"New M3 verified readings, four states: {fmt(gw.get('four_state_verified_readings'))}"
              f"  (whole M3 checkpoint, all states: {fmt(gw.get('m3_checkpoint_verified_all_states'))})",
              f"Districts processed (four states): {fmt(gw.get('four_state_districts_processed'))}"
              f"   pending windows: {fmt(gw.get('four_state_pending_windows'))}"
              f"   unresolved windows: {fmt(gw.get('four_state_unresolved_windows'))}"]
    for st, v in (gw.get("states") or {}).items():
        lines.append(f"  {st:<15} {str(v.get('status')):<26} verified {fmt(v.get('verified_readings')):>9}  "
                     f"pending {fmt(v.get('pending_windows')):>6}  unresolved {fmt(v.get('unresolved_windows')):>4}")
    leg = gw.get("legacy_holdings_not_counted") or {}
    if leg:
        total = sum(v for v in leg.values() if isinstance(v, int))
        lines.append(f"Legacy groundwater holdings (read-only, NOT counted above, overlaps not removed): {fmt(total)} "
                     f"rows in {sum(isinstance(v, int) for v in leg.values())} assets")
    for name, v in (("LEVEL 2 - RAINFALL", rf), ("LEVEL 3 - EVAPOTRANSPIRATION", et)):
        shown = v["status"]
        if shown == "NOT_STARTED":
            shown = "READY (approved, waiting for predecessor)" if v["approved"] else "NOT STARTED - approval required"
        lines += ["", name, f"Status: {shown}  ({v.get('detail', '')[:200]})",
                  f"Approval: {v.get('approval')}",
                  f"Observations collected: {fmt(v.get('observations_saved')) if 'observations_saved' in v else 'none (no progress file)'}"
                  f"   districts processed: {fmt(v.get('districts_processed'))} of {fmt(v.get('source_districts'))}"
                  f"   requests sent: {fmt(v.get('api_requests_transmitted'))}"]
        if v.get("dataset_code") or v.get("window_policy"):
            lines.append(f"Dataset code: {v.get('dataset_code')}   window policy: {v.get('window_policy')}")
    active = state.get("active_dataset")
    c = cur(rf if active == "rainfall" else et if active == "et" else {})
    if not active and gw["status"] == "RUNNING":
        w = gw.get("current_window") or {}
        active, c = "groundwater", {"state": w.get("state_name"), "district": w.get("district_name")}
    lines += ["", f"ACTIVE DATASET: {active or 'none'}   child PID: {state.get('active_child_pid') or '-'}",
              f"CURRENT STATE: {c.get('state') or '-'}   CURRENT DISTRICT: {c.get('district') or '-'}",
              f"PIPELINE STATUS: {state.get('pipeline_status')}   controller PID: {state.get('controller_pid') or '-'}"
              f"   updated {state.get('updated_utc')}"]
    if state.get("blocker"):
        lines.append(f"BLOCKER / WAITING ON: {state['blocker']}")
    return "\n".join(lines)


def render_parallel_status(state: dict, s: dict, safety: dict) -> str:
    """Three independent datasets plus request safety. Only recorded values; nothing estimated."""
    gw = s["groundwater"]
    L = ["AQUAVIZ - PARALLEL COLLECTION (Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu)", "",
         "MODE: PARALLEL   (sequential mode stays available: --mode sequential)", ""]
    w = gw.get("current_window") or {}
    L += ["GROUNDWATER (monitored only: never started, stopped or signalled by this controller)",
          f"  Status: {gw['status']}  ({str(gw.get('detail', ''))[:220]})",
          f"  Runner: state {gw.get('runner_state')}, PID {gw.get('runner_pid')}, progress updated "
          f"{gw.get('progress_updated_utc')}",
          f"  Verified observations (new M3 readings, four states): {fmt(gw.get('four_state_verified_readings'))}"
          f"   (whole M3 checkpoint, all states: {fmt(gw.get('m3_checkpoint_verified_all_states'))})",
          f"  Current state: {w.get('state_name') or '-'}   Current district: {w.get('district_name') or '-'}"
          f"   Agency: {w.get('agency_name') or '-'}",
          f"  Pending windows: {fmt(gw.get('four_state_pending_windows'))}   unresolved: "
          f"{fmt(gw.get('four_state_unresolved_windows'))}"]
    if gw.get("blocker"):
        L.append(f"  Blocker: {gw['blocker']}")
    leg = gw.get("legacy_holdings_not_counted") or {}
    if leg:
        L.append(f"  Legacy groundwater holdings (read-only) are NOT included above: "
                 f"{fmt(sum(v for v in leg.values() if isinstance(v, int)))} rows")
    gates = (safety or {}).get("gates") or {}
    for ds, title in (("rainfall", "RAINFALL"), ("et", "EVAPOTRANSPIRATION")):
        v, d = s[ds], state.get("datasets", {}).get(ds, {})
        g = gates.get(ds) or {}
        shown = v["status"]
        if shown == "NOT_STARTED":
            shown = "WAITING (not started)" if not v.get("approved") else "READY / WAITING (not started)"
        if d.get("blocker"):
            shown = "BLOCKED"
        c = v.get("current") or {}
        has_prog = v.get("observations_saved") is not None
        L += ["", title, f"  Status: {shown}  ({str(v.get('detail', ''))[:200]})",
              f"  Approval: {v.get('approval')}",
              f"  Parallel acceptance: " + ("accepted for the current policy" if not any(
                  "parallel" in r for r in g.get("reasons") or []) else
                  next(r for r in g["reasons"] if "parallel" in r)),
              "  Verified observations: " + (fmt(v.get("observations_saved")) if has_prog else
                                             "none yet - collector has not run (not evidence of missing source data)"),
              f"  Districts processed: {fmt(v.get('districts_processed'))} of {fmt(v.get('source_districts'))}"
              f"   requests sent: {fmt(v.get('api_requests_transmitted'))}",
              f"  Current state: {c.get('state') or '-'}   Current district: {c.get('district') or '-'}"]
        if d.get("blocker"):
            L.append(f"  Blocker: {d['blocker'][:300]}")
        elif d.get("waiting_on") or (v["status"] not in ("RUNNING", "FINISHED") and g.get("reasons")):
            L.append(f"  Waiting on: {(d.get('waiting_on') or '; '.join(g.get('reasons') or []))[:400]}")
    f = (gates.get("rainfall") or gates.get("et") or {}).get("facts") or {}
    gwf, pol = f.get("groundwater") or {}, f.get("policy") or {}
    obs = gwf.get("observed") or {}
    pacer = (safety or {}).get("pacer") or {}
    now = time.time()
    cool = pacer.get("cooldown_until") or 0
    grants = {k: (v or {}).get("grants") for k, v in (pacer.get("holders") or {}).items()}
    any_ok = any((g or {}).get("ok") for g in gates.values())
    pauses = [r for g in gates.values() for r in (g or {}).get("reasons") or [] if r.startswith("source-wide pause")]
    L += ["", "REQUEST SAFETY (all India-WRIS endpoints share one budget)",
          f"  Groundwater ceiling: {gwf.get('configured_ceiling_rps')} req/s, enforced by its own limiter, reserved "
          f"whether it runs or not (active now: {'yes' if gwf.get('active') else 'no'})",
          f"  Groundwater observed request rate: {obs.get('rps_while_sending')} req/s while sending; "
          f"{fmt(obs.get('requests_in_window'))} requests in the last {fmt(obs.get('window_seconds'))} s "
          f"({obs.get('rps_window_average')} req/s average); last batch {obs.get('last_batch_end_local')} "
          f"{obs.get('last_batch_status') or ''}",
          f"  Rainfall + ET shared limit: {f.get('shared_rate_rps')} req/s (min({pol.get('new_traffic_max_rps')}, "
          f"{pol.get('combined_ceiling_rps')} - groundwater)); shared pacer grants so far: {grants or 'none'}"
          + (f"; cool-down until {datetime.fromtimestamp(cool, timezone.utc).isoformat(timespec='seconds')}"
             if cool > now else ""),
          f"  Combined bound: <= {f.get('combined_bound_rps')} req/s (groundwater limiter + shared pacer; India-WRIS "
          f"publishes no limit, the operator accepts this policy, sha256 {str(pol.get('sha256'))[:12]})",
          "  Source-wide safety: " + ("PAUSED - " + pauses[0] if pauses else
                                      "OK - new traffic permitted" if any_ok else
                                      "NEW TRAFFIC NOT PERMITTED - see the waiting reasons above")]
    res = f.get("resources") or {}
    if res:
        L.append(f"  Resources: disk {res.get('disk_free_gib')} GiB free; RAM {fmt(res.get('ram_free_mib'))} MiB free")
    L += ["", f"PIPELINE: {state.get('pipeline_status')}   controller PID: {state.get('controller_pid') or '-'}"
              f"   updated {state.get('updated_utc')}"]
    return "\n".join(L)


def fmt(v) -> str:
    return f"{v:,}" if isinstance(v, int) else ("UNKNOWN" if v is None else str(v))


# ---------------------------------------------------------------------- final summary
def build_final_summary(pl: Pipeline, s: dict) -> dict:
    g = pl.cfg["groundwater"]
    gsum = read_json(pl.p(g["summary_file"])) or {}
    grep = read_json(pl.p(g["state_report_file"])) or {}
    gprog = read_json(pl.p(g["progress_file"])) or {}
    exp = gsum.get("export") if isinstance(gsum.get("export"), dict) else {}
    by_state_exp = exp.get("by_state", {}) if isinstance(exp, dict) else {}
    states = (pl.queue("rainfall").get("states") or [])
    gw_states = grep.get("states") or gprog.get("selected_states") or {}
    gw = {
        "status": "FINISHED", "source": gsum.get("source"), "summary_file": g["summary_file"],
        "state_report_file": g["state_report_file"],
        "verified_readings_four_states": sum((gw_states.get(st) or {}).get("verified_readings") or 0 for st in states),
        "verified_readings_whole_m3_checkpoint": gsum.get("verified_observations"),
        "per_state": {st: {**{k: (gw_states.get(st) or {}).get(k) for k in (
            "verified_readings", "districts_processed", "request_districts_registered", "source_district_ids",
            "windows_completed", "confirmed_empty_windows", "unresolved_windows", "pending_windows", "status")},
            "stations": (by_state_exp.get(st) or {}).get("stations_distinct_agency_code"),
            "acquisition_mode_counts": (by_state_exp.get(st) or {}).get("acquisition_modes"),
            "earliest_observation": (by_state_exp.get(st) or {}).get("earliest_observation"),
            "latest_observation": (by_state_exp.get(st) or {}).get("latest_observation")} for st in states},
        "export": ({"skipped": exp.get("skipped")} if exp.get("skipped") else
                   {k: exp.get(k) for k in ("path", "rows_written", "stations_distinct_agency_code", "units",
                                            "earliest_observation", "latest_observation", "acquisition_modes")})
        if exp else "UNKNOWN (finalize export not recorded)",
        "unresolved_and_missing_geography": (Path(g["coverage_dir"]) / "groundwater_unresolved.csv").as_posix(),
        "coverage_files": sorted(p.relative_to(pl.root).as_posix() for p in pl.p(g["coverage_dir"]).glob("groundwater_*.csv"))
        if pl.p(g["coverage_dir"]).exists() else [],
        "last_progress_update_utc": gprog.get("updated_utc"),
        "legacy_holdings_not_counted": gprog.get("legacy_not_counted"),
        "storage_bytes": {"checkpoint": dir_bytes(pl.p(g["checkpoint_file"])), "raw": dir_bytes(pl.p(g["raw_dir"])),
                          "processed": dir_bytes(pl.p(g["processed_dir"]))},
    }
    out = {"title": "AquaViz environmental data collection - final summary (four states)", "generated_utc": utcnow(),
           "states_targeted": states, "states_targeted_count": len(states),
           "nationwide_claim": "NONE. Coverage is limited to what each checkpoint holds for the four states; source "
                               "geography gaps are listed per dataset.",
           "combination_note": "Datasets are reported separately. Groundwater (station readings), rainfall (station "
                               "rows) and ET (district-day values) have different geographic and temporal "
                               "resolutions and are not combined here.",
           "pipeline": {k: pl.state.get(k) for k in ("pipeline_first_started_utc", "last_completed_collector")},
           "groundwater": gw}
    for ds in DATASETS:
        q = pl.queue(ds)
        summ = read_json(pl.p(q["summary_file"])) or {}
        prog = read_json(pl.p(q["progress_file"])) or {}
        st = pl.collector_cfg(ds).get("storage", {})
        table = summ.get("states") or []
        rows = table if isinstance(table, list) else list(table.values())
        with_key = "districts_with_rainfall_agency" if ds == "rainfall" else "districts_with_et_product"
        out[ds] = {
            "status": s[ds]["status"], "summary_file": q["summary_file"], "source": summ.get("source"),
            "period": summ.get("period"),
            "observations_collected": (summ.get("counters") or {}).get("observations_saved"),
            "partition_rows_written": (summ.get("partitions") or {}).get("rows_written"),
            "per_state": rows,
            "districts_with_observations": sum((r or {}).get("districts_with_observations") or 0 for r in rows),
            "products": summ.get("products"),
            "date_range": [min([r.get("earliest_datatime") or r.get("earliest_date") for r in rows
                                if r.get("earliest_datatime") or r.get("earliest_date")] or [None]),
                           max([r.get("latest_datatime") or r.get("latest_date") for r in rows
                                if r.get("latest_datatime") or r.get("latest_date")] or [None])],
            "states_not_in_source": prog.get("states_not_in_source"),
            "missing_geographic_areas": {
                "states_not_in_source": prog.get("states_not_in_source"),
                "districts_listed_without_product_or_agency": {
                    (r or {}).get("state"): ((r or {}).get("districts_available") or 0) - ((r or {}).get(with_key) or 0)
                    for r in rows},
                "districts_listed_without_observations": {
                    (r or {}).get("state"): ((r or {}).get("districts_available") or 0)
                    - ((r or {}).get("districts_with_observations") or 0) for r in rows},
                "details": "see the dataset's unresolved and missing-data CSVs in coverage_files"},
            "confirmed_empty_windows": prog.get("confirmed_empty_windows"),
            "unresolved_windows": prog.get("unresolved_windows"),
            "unresolved_items": summ.get("unresolved_items"),
            "source_errors_windows_failed": prog.get("failed_windows"),
            "unattempted_or_retryable_windows": summ.get("unattempted_or_retryable_windows"),
            "checkpoint_complete_flag": summ.get("complete"),
            "last_successful_request_utc": (summ.get("counters") or {}).get("last_successful_request_utc"),
            "coverage_files": summ.get("coverage_files"),
            "data_locations": {k: st.get(k) for k in ("checkpoint_path", "raw_dir", "partitions_dir", "coverage_dir")},
            "storage_bytes": {k: dir_bytes(pl.p(st[k])) if st.get(k) else None
                              for k in ("checkpoint_path", "raw_dir", "partitions_dir")},
        }
        if ds == "rainfall":
            out[ds]["units_and_time"] = summ.get("units_and_time")
            out[ds]["stations"] = sum((r or {}).get("stations") or 0 for r in rows)
        else:
            out[ds]["measurement"] = summ.get("measurement")
            out[ds]["unit_uncertainty"] = ("UNVERIFIED: the source sends no unit, and whether values are actual or "
                                           "reference ET is UNVERIFIED")
            out[ds]["window_policy"] = (summ.get("source") or {}).get("window_policy")
            out[ds]["other_et_catalogue_rows_not_collected"] = (summ.get("source") or {}).get(
                "other_et_catalogue_rows_not_collected")
    return out


# ---------------------------------------------------------------------- approval helpers (operator commands)
APPROVAL_REQUEST = """AQUAVIZ - OPERATOR APPROVAL REQUEST: LEVEL 2 RAINFALL AND LEVEL 3 EVAPOTRANSPIRATION

What you approve (one decision; each dataset can be approved on its own):
  States: Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu (every district and agency/product India-WRIS lists).
  Period: 2020-01-01 to 2026-11-30 (the last completed month). Rainfall's queue follows the calendar
          ('last_completed_month'), so a later run adds only the new months.
  Rainfall: POST https://indiawris.gov.in/Dataset/RainFall, plus the master lists DataSetList, StateList,
            getDistrictbyState and AgencyListInAnyCase. Station rows, kept verbatim with unit, time and coordinates.
            The dataset code is read from the catalogue; if it is ambiguous the run stops (exit 4) without guessing.
  ET:       POST 'https://indiawris.gov.in/Dataset/Evapo Transpiration', plus the same master lists. District-day
            values, kept verbatim. The unit, and whether values are actual or reference ET, stay UNVERIFIED.
            A one-time calibration (Chennai, NRSC VIC MODEL, February 2024) chooses year or month windows.
  Pacing:   sequential; at most 0.5 requests/second, bounded retries, Retry-After respected, outage cool-down.
  Order:    automatic. Groundwater finishes (it is never touched), then rainfall, then ET.

Estimates (rough; real counts are UNKNOWN until discovery runs):
  Rainfall: legacy India-WRIS evidence for Tamil Nadu alone (31 districts, 96 stations, 2019-2026) was 2,062
            full 1,000-row responses (1.55 GB uncompressed JSON). Four states: roughly 5,000-15,000 requests, about
            3-9 hours at 0.5 req/s plus retries; about 1-4 GB on disk (gzip raw plus partitions). Free: check --status.
  ET:       about 200 districts x 7 years: about 1,400 requests with year windows, or about 16,000 with month
            windows (about 1-9 hours). Under 0.5 GB on disk.
  Disk preflight: rainfall launches only with >= 10 GiB free, ET with >= 5 GiB; each collector also keeps its own reserve.

To approve, run ONE of these yourself (it records your name and the current time in the queue files):
  .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approve rainfall et --approved-by "YOUR NAME"
  .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approve rainfall --approved-by "YOUR NAME"
Then start or resume the pipeline:
  .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --run
"""


def parallel_approval_request(root: Path, cfg: dict) -> str:
    doc = sg.load_policy(root)
    pol = doc["traffic_policy"]
    sha = sg.policy_sha256(doc)
    gw = sg.groundwater_ceiling(root, doc["groundwater_monitor"])
    shared = None if gw is None else min(float(pol["new_traffic_max_rps"]), float(pol["combined_ceiling_rps"]) - gw)
    return f"""AQUAVIZ - OPERATOR APPROVAL REQUEST: PARALLEL COLLECTION (RAINFALL + ET ALONGSIDE GROUNDWATER)

This is ONE decision that covers the rainfall and ET approvals above and these changes:
  Concurrency: rainfall and ET may run at the same time as groundwater and as each other (each its own process,
               checkpoint, lock and logs). The old order (groundwater -> rainfall -> ET) no longer applies to them.
  States and dates: unchanged - Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu; 2020-01-01 to the configured end
               (rainfall: last completed month; ET: 2026-11-30). Same endpoints and master lists as above.
  Traffic (the material change):
    - India-WRIS publishes no rate limit known to this project. 0.5 requests/s per collector is our own policy.
    - Groundwater keeps its own enforced ceiling: {gw} requests/s (config/groundwater.json; not changed).
    - Rainfall and ET TOGETHER: at most {shared} requests/s, enforced across both processes by a shared pacer.
    - Combined India-WRIS traffic from this machine: at most {pol['combined_ceiling_rps']} requests/s, i.e. up to
      twice the single-collector policy. All endpoints count against this one budget.
    - On HTTP 429/5xx, application 429/503 or Retry-After, rainfall and ET pause together ({pol['overload_base_cooldown_sec']}-{pol['overload_max_cooldown_sec']} s,
      doubling on repeats, never shorter than Retry-After). If groundwater reports rate limiting or an open circuit,
      new traffic pauses {pol['overload_pause_sec']} s. Groundwater itself is never touched.
  Volume (rough; exact counts are unknown until discovery): rainfall about 5,000-15,000 requests, ET about 1,400
    (year windows) to 16,000 (month windows); at {shared} requests/s shared, about 4-17 hours of sending in total.
  Storage: rainfall about 1-4 GB, ET under 0.5 GB. New traffic needs >= 10 GiB (rainfall) / 5 GiB (ET) free and
    >= 1 GiB of free RAM; each collector also keeps its own disk reserve and stops cleanly when it is reached.
  Policy file: {sg.POLICY_FILE} (traffic_policy sha256 {sha}). Editing it voids this acceptance.

To approve, run this yourself (it records your name, the time and the policy hash in both queue files):
  .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --approve rainfall et --mode parallel --approved-by "YOUR NAME"
Then start or resume:
  .\\.venv\\Scripts\\python.exe -B collection_pipeline.py --run --mode parallel
"""


def record_approval(root: Path, cfg: dict, datasets: list[str], approved_by: str, parallel: bool = False) -> int:
    approved_by = (approved_by or "").strip()
    if not approved_by:
        print("REFUSED: --approved-by is required (the operator's own name)")
        return 2
    if parallel:
        pdoc = sg.load_policy(root)
        sha = sg.policy_sha256(pdoc)
        gw_cap = sg.groundwater_ceiling(root, pdoc["groundwater_monitor"])
    for ds in datasets:
        p = (root / cfg[ds]["queue_file"])
        doc = json.loads(p.read_text(encoding="utf-8"))
        a = doc.setdefault("live_collection_approval", {})
        changed = False
        if a.get("approved") is True and a.get("approved_by"):
            print(f"{ds}: already approved by {a['approved_by']} on {a.get('approved_on')}; unchanged")
        else:
            a.update(approved=True, approved_by=approved_by, approved_on=utcnow(),
                     recorded_via="collection_pipeline.py --approve (operator command)")
            changed = True
        if parallel:
            pe = a.get("parallel_execution") or {}
            if pe.get("accepted") is True and pe.get("policy_sha256") == sha:
                print(f"{ds}: parallel execution already accepted by {pe.get('accepted_by')} for this policy; unchanged")
            else:
                pol = pdoc["traffic_policy"]
                a["parallel_execution"] = {
                    "accepted": True, "accepted_by": approved_by, "accepted_on": utcnow(),
                    "policy_file": sg.POLICY_FILE, "policy_sha256": sha,
                    "combined_ceiling_rps": pol["combined_ceiling_rps"], "new_traffic_max_rps": pol["new_traffic_max_rps"],
                    "groundwater_reserved_rps": gw_cap,
                    "terms": "Rainfall and ET may run concurrently with groundwater and with each other under this "
                             "traffic policy. All other approval terms (states, dates, endpoints) are unchanged.",
                    "recorded_via": "collection_pipeline.py --approve --mode parallel (operator command)"}
                changed = True
        if not changed:
            continue
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, p)
        print(f"{ds}: approval recorded in {cfg[ds]['queue_file']} (approved_by={a.get('approved_by')}, "
              f"approved_on={a.get('approved_on')}" + (", parallel execution accepted for traffic policy "
                                                       f"{sha[:12]}" if parallel else "") + ")")
    return 0


def status_mode(root: Path, cfg: dict) -> str:
    """Mode shown by a bare --status: the running controller's, else the most recently updated state file's."""
    lock = root / cfg["lock_file"]
    doc = read_json(lock) if lock.exists() else None
    if isinstance(doc, dict) and pid_alive(doc.get("pid")):
        return doc.get("mode") or "sequential"
    pcfg = read_json(root / cfg.get("parallel", {}).get("config_file", sg.POLICY_FILE)) or {}
    pst = read_json(root / pcfg.get("controller", {}).get("state_file", "-")) if pcfg else None
    sst = read_json(root / cfg["state_file"])
    tp = parse_ts((pst or {}).get("updated_utc"))
    ts_ = parse_ts((sst or {}).get("updated_utc"))
    if tp and (not ts_ or tp >= ts_):
        return "parallel"
    return cfg.get("mode", "sequential")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--run", action="store_true", help="start or resume the pipeline")
    g.add_argument("--resume", action="store_true", help="same as --run (idempotent)")
    g.add_argument("--status", action="store_true", help="read-only status of all three levels")
    g.add_argument("--approval-request", action="store_true", help="print the operator approval request")
    g.add_argument("--approve", nargs="+", choices=list(DATASETS), help="operator only: record approval")
    ap.add_argument("--approved-by", help="with --approve: the approving operator's name")
    ap.add_argument("--retry-blocked", action="store_true",
                    help="with --run/--resume: retry a collector that stopped on a blocker (after fixing the cause)")
    ap.add_argument("--json", action="store_true", help="with --status: print the evaluation as JSON")
    ap.add_argument("--mode", choices=["sequential", "parallel"],
                    help="sequential (groundwater -> rainfall -> ET) or parallel (rainfall and ET alongside "
                         "groundwater); default: config 'mode' (sequential)")
    a = ap.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    mode = a.mode or (status_mode(ROOT, cfg) if a.status else cfg.get("mode", "sequential"))
    if a.approval_request:
        print(APPROVAL_REQUEST)
        if mode == "parallel":
            print(parallel_approval_request(ROOT, cfg))
        return 0
    if a.approve:
        return record_approval(ROOT, cfg, a.approve, a.approved_by, parallel=(a.mode == "parallel"))
    if mode == "parallel":
        pl = ParallelPipeline(ROOT, cfg)
        if a.status:
            s = pl.evaluate_snapshot()
            st = dict(pl.state)
            lp = lock_pid(pl.lock.path) if pl.lock.path.exists() else None
            lock_mode = (read_json(pl.lock.path) or {}).get("mode") if lp else None
            st["controller_pid"] = lp if pid_alive(lp) and lock_mode == "parallel" else None
            if st.get("pipeline_status") in ("RUNNING", "STARTING") and not st["controller_pid"]:
                st["pipeline_status"] = f"{st['pipeline_status']} (no parallel controller running now)"
            safety = pl.safety_snapshot()
            if a.json:
                print(json.dumps({"mode": "parallel", "pipeline": st, "evaluation": s, "safety": safety}, indent=1,
                                 default=str))
            else:
                print(render_parallel_status(st, s, safety))
            return 0
        return pl.run(retry_blocked=a.retry_blocked)
    pl = Pipeline(ROOT, cfg)
    if a.status:
        s = pl.evaluate_snapshot()
        st = dict(pl.state)
        if st.get("controller_pid") and not pid_alive(st.get("controller_pid")):
            st["pipeline_status"] = f"{st.get('pipeline_status')} (controller PID {st['controller_pid']} not running)"
        lp = lock_pid(pl.lock.path) if pl.lock.path.exists() else None
        st["controller_pid"] = lp if pid_alive(lp) else None
        if a.json:
            print(json.dumps({"pipeline": st, "evaluation": s}, indent=1, default=str))
        else:
            print(render_status(st, s))
        return 0
    return pl.run(retry_blocked=a.retry_blocked)


if __name__ == "__main__":
    sys.exit(main())
