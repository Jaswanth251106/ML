"""Sequential, resumable runner for phase D groundwater collection over a queue of ACTIVE authorizations.

    .venv\\Scripts\\python.exe -B level1_groundwater\\collect_nationwide.py            # run / resume
    .venv\\Scripts\\python.exe -B level1_groundwater\\collect_nationwide.py --status   # progress only, no request
    .venv\\Scripts\\python.exe -B level1_groundwater\\collect_nationwide.py --finalize # coverage CSVs + summary
    ... --queue config\\groundwater_four_state_queue.json                         # selected-state mode

Selected-state mode: a queue file may name ``states`` (and ``end``, ``progress_file``, ``report_prefix``); the
progress file then carries a per-state table (source districts, districts processed, windows, verified
readings, empty, unresolved, requests used / remaining) and ``--finalize --queue ...`` writes the state report.
The queue only narrows execution to authorizations that are already ACTIVE; it grants nothing.

Stopping safely: create the file ``logs/groundwater_nationwide/STOP``. The runner finishes the batch in
flight, does not start another, verifies, records ``STOPPED_BY_OPERATOR`` and exits (the file is renamed so
the next run resumes). ``--wait-for-handover`` starts a runner that waits for a running one to stop: the
running runner sees it at its next batch boundary (single-writer guard) and stops cleanly first.

It orchestrates the existing operator command ``m3_collect.py`` (plan / collect / verify) as child processes,
one at a time. It never sends a request itself, never edits the authorization register, the ledger or any
evidence, and never bypasses ``m3_gate``: every bounded invocation is still allowed or refused by the gate
(ACTIVE unedited record, scope hash, cumulative cap, per-run limit, disk preflight).

Queue: ``config/groundwater_nationwide_queue.json`` (ordered authorization IDs + preflight references).
Progress: ``data/audit/groundwater_nationwide_progress.json`` (rewritten after every invocation).
Logs: ``logs/groundwater_nationwide/`` (runner log + every child's full output).

Per authorization: register its windows once (``plan``) if needed, then repeat ``collect`` with
min(per-run limit, remaining budget) while the outcome is a normal pause. A completed scope or an exhausted
budget moves on to the next authorization; integrity, authorization, disk or source-wide failures stop
the runner (exit 5). Recovery after any interruption is simply running the same command again: completed
windows are never re-requested (the checkpoint decides what is pending).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level1_groundwater.src import m3_gate as gate  # noqa: E402
from level1_groundwater.src import m3_phase_report as rep  # noqa: E402
from level1_groundwater.src.config import load_config  # noqa: E402

QUEUE_FILE = ROOT / "config" / "groundwater_nationwide_queue.json"
REGISTER = ROOT / "config" / "m3_authorizations.json"
M3_COLLECT = ROOT / "level1_groundwater" / "m3_collect.py"
LOG_DIR = ROOT / "logs" / "groundwater_nationwide"
LOCK = LOG_DIR / "runner.lock"
STOP_FILE = LOG_DIR / "STOP"
HANDOVER_POLL_S, HANDOVER_MAX_S = 15, 6 * 3600
PROGRESS = ROOT / "data" / "audit" / "groundwater_nationwide_progress.json"
SUMMARY = ROOT / "data" / "audit" / "groundwater_nationwide_summary.json"
COVERAGE_DIR = ROOT / "data" / "coverage"
DATA_REPORTS = ROOT / "data" / "audit" / "m3" / "collection"

EXIT_OK, EXIT_PAUSE, EXIT_REFUSED, EXIT_STOP = 0, 4, 3, 5
# Legacy (read-only, NOT M3, never added to M3 counts): M1 audit inventory, docs/handoffs/M3_implementation_report.md §26.B
LEGACY_INVENTORY = {
    "note": "Read-only legacy holdings from the verified M1 audit; not M3 evidence, not counted below, overlaps not removed",
    "GW01_TN_SW_GW_manual_1991_2019": 917463, "GW02_TN_SW_GW_telemetric_2000_2020": 327633,
    "GW03_TN_SW_GW_telemetric_NWDP_2021_2025": 3329036, "GW12_GW15_CGWB_TN_indiawris_distinct": 2861390,
    "GW09_TN_2018_2026": 318527, "GW05_indiawris_4_districts_recycle_bin": 769928, "M2_sample_coimbatore": 13444}
CIRCUIT_WAIT_S, RATE_LIMIT_WAIT_S, DEFER_WAIT_S = 600, 1800, 900
MAX_CIRCUIT, MAX_RATE_LIMIT, MAX_IDLE = 3, 2, 3


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Runner:
    def __init__(self, queue_file: Path = QUEUE_FILE):
        self.queue_file = Path(queue_file)
        self.q = json.loads(self.queue_file.read_text(encoding="utf-8"))
        self.progress_path = ROOT / self.q["progress_file"] if self.q.get("progress_file") else PROGRESS
        self.states: list[str] = list(self.q.get("states") or [])
        cfg = load_config()
        self.prof = cfg.profile("collection")
        self.cp = Path(self.prof.checkpoint_path)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.log_path = LOG_DIR / f"runner_{datetime.now().strftime('%Y%m%dT%H%M%S')}.log"
        self.session_start = utcnow()
        self.start_verified = self.verified_total()
        self.invocations = 0
        self.requests_this_session = 0
        self.auth_state: dict[str, dict] = {}
        self.current: dict = {}
        self.blocker: str | None = None
        self.last_verify: dict | None = None

    # ------------------------------------------------------------------ logging / children
    def log(self, msg: str) -> None:
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def child(self, args: list[str], tag: str) -> tuple[int, str]:
        cmd = [sys.executable, "-B", str(M3_COLLECT), *args]
        out_file = LOG_DIR / "invocations" / f"{datetime.now().strftime('%Y%m%dT%H%M%S')}_{tag}.log"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        with out_file.open("w", encoding="utf-8") as f:
            f.write(" ".join(cmd) + "\n\n")
            f.flush()
            p = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
        return p.returncode, out_file.read_text(encoding="utf-8", errors="replace")

    # ------------------------------------------------------------------ single-writer guard
    @staticmethod
    def other_collectors() -> list[str]:
        """Command lines of other python processes running m3_collect / collect_groundwater / this runner."""
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
              "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return [f"process scan failed: {exc}"]
        me = {os.getpid(), os.getppid()}
        out = []
        for line in r.stdout.splitlines():
            pid, _, cmdline = line.partition("\t")
            if not pid.strip().isdigit() or int(pid) in me:
                continue
            if re.search(r"m3_collect\.py\"?\s+(collect|plan|discover|export)|collect_groundwater\.py|collect_nationwide\.py",
                         cmdline):
                out.append(line.strip())
        return out

    def acquire_lock(self, wait_for_handover: bool = False) -> None:
        others = self.other_collectors()
        if others and wait_for_handover:
            # The running runner checks for other collector/runner processes before every batch; seeing this
            # process, it finishes its batch in flight, verifies and exits. Nothing is killed or interrupted.
            self.log(f"waiting for handover: {len(others)} collector/runner process(es) active; they stop at their "
                     "next batch boundary")
            t0 = time.time()
            while others and time.time() - t0 < HANDOVER_MAX_S:
                time.sleep(HANDOVER_POLL_S)
                others = self.other_collectors()
            if not others:
                self.log(f"handover: previous runner stopped after {round(time.time() - t0)} s")
        if others:
            raise SystemExit(f"REFUSED: another collector or runner is active: {others}")
        if LOCK.exists():
            self.log(f"stale lock found ({LOCK.read_text(encoding='utf-8').strip()}); no live collector, taking over")
        LOCK.write_text(json.dumps({"pid": os.getpid(), "started_utc": self.session_start}), encoding="utf-8")

    @staticmethod
    def release_lock() -> None:
        try:
            LOCK.unlink()
        except FileNotFoundError:
            pass

    # ------------------------------------------------------------------ checkpoint reads (between invocations only)
    def ro(self) -> sqlite3.Connection:
        con = sqlite3.connect(f"file:{self.cp.as_posix()}?mode=ro", uri=True, timeout=60)
        con.row_factory = sqlite3.Row
        return con

    def verified_total(self) -> int:
        with self.ro() as con:
            return con.execute("SELECT COALESCE(SUM(record_count),0) FROM windows "
                               "WHERE status='VERIFIED_COMPLETE'").fetchone()[0]

    def ledger_total(self) -> int:
        return gate.ledger_usage(self.cp, [])["total"]

    def _run_closed_for_report(self, run_id: int) -> bool:
        if not self.cp.exists():
            return False
        con = self.ro()
        try:
            row = con.execute("SELECT status, ended_utc FROM runs WHERE run_id=?", (run_id,)).fetchone()
            return bool(row and row[1] is not None and str(row[0] or "").upper() != "RUNNING")
        finally:
            con.close()

    def _latest_run_id(self, rec: dict) -> int | None:
        runs = rep.tagged_runs(self.cp, gate.run_tag(rec["phase"], rec["authorization_id"]))
        return runs[-1]["run_id"] if runs else None

    @staticmethod
    def report_valid(phase: str, aid: str, run_id: int) -> bool:
        """The data report of this run exists, parses and names this phase, authorization and run."""
        p = DATA_REPORTS / f"phase_{phase}_{aid}_run{run_id:06d}.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return (d["run_id"], d["authorization_id"], d["phase"]) == (run_id, aid, phase) and \
                bool(d["outcome"]["run_status"])
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def ensure_report(self, phase: str, aid: str, run_id: int) -> bool:
        """Idempotent: reuse a valid report, else generate it once for a closed run. Success is judged by the
        written file: ``data-report`` exits with the run's outcome class (4 = pause, 5 = stop), not 0."""
        if self.report_valid(phase, aid, run_id):
            return True
        if not self._run_closed_for_report(run_id):
            return False
        self.log(f"{aid}: recovering missing post-run data report for closed run {run_id}")
        rc, _out = self.child(["data-report", "--phase", phase, "--authorization-id", aid, "--run-id", str(run_id)],
                              f"data_report_{aid}_run{run_id}")
        ok = self.report_valid(phase, aid, run_id)
        self.log(f"{aid}: data-report run {run_id} exit {rc}, valid report: {ok}")
        return ok

    @staticmethod
    def record(aid: str) -> dict | None:
        recs, _ = gate.load_register(REGISTER)
        same = [r for r in recs if r.get("authorization_id") == aid]
        return same[0] if len(same) == 1 else None

    def usage(self, rec: dict) -> dict:
        return rep.authorization_usage(self.cp, rec)

    def last_report(self, rec: dict) -> dict | None:
        runs = rep.tagged_runs(self.cp, gate.run_tag(rec["phase"], rec["authorization_id"]))
        if not runs:
            return None
        rid = runs[-1]["run_id"]
        p = DATA_REPORTS / f"phase_{rec['phase']}_{rec['authorization_id']}_run{rid:06d}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    # ------------------------------------------------------------------ progress
    def write_progress(self, state: str) -> dict:
        with self.ro() as con:
            rows = con.execute("SELECT state_name, district_name, agency_name, status, COUNT(*) n, "
                               "COALESCE(SUM(record_count),0) r FROM windows WHERE status!='SPLIT' "
                               "GROUP BY state_name, district_name, agency_name, status").fetchall()
            stations = con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            last = con.execute("SELECT w.state_name, w.district_name, w.agency_name, w.start_date FROM attempts a "
                               "JOIN windows w ON w.window_id=a.window_id WHERE a.kind='data' "
                               "ORDER BY a.attempt_id DESC LIMIT 1").fetchone()
        by_status, by_state = Counter(), defaultdict(Counter)
        triples = defaultdict(Counter)
        verified = 0
        for r in rows:
            by_status[r["status"]] += r["n"]
            by_state[r["state_name"]][r["status"]] += r["n"]
            triples[(r["state_name"], r["district_name"], r["agency_name"])][r["status"]] += r["n"]
            if r["status"] == "VERIFIED_COMPLETE":
                verified += r["r"]
                by_state[r["state_name"]]["_verified_records"] += r["r"]
        pend = ("PENDING", "RETRY_PENDING", "PARTIAL", "IN_PROGRESS")
        done = lambda c: not any(c.get(s) for s in pend)  # noqa: E731
        dist = defaultdict(list)
        for (s, d, _a), c in triples.items():
            dist[(s, d)].append(done(c))
        auths = {}
        for e in self.q["queue"]:
            rec = self.record(e["authorization_id"])
            if rec:
                u = self.usage(rec)
                auths[e["authorization_id"]] = {"status": rec.get("status"), "cap": u["cap"], "used": u["used"],
                                                "remaining": u["remaining"],
                                                **self.auth_state.get(e["authorization_id"], {})}
        doc = {
            "title": "AQUAVIZ - NATIONWIDE GROUNDWATER COLLECTION (India-WRIS, Ground Water Level)",
            "updated_utc": utcnow(), "runner_state": state, "runner_pid": os.getpid(),
            "session_started_utc": self.session_start, "period": "2020-01-01 onward (per authorization scope)",
            "current": {**self.current, **({"last_requested_window": dict(last)} if last else {})},
            "m3_checkpoint": {
                "verified_observations": verified,
                "new_verified_this_session": verified - self.start_verified,
                "windows_by_status": dict(sorted(by_status.items())),
                "completed_windows": by_status["VERIFIED_COMPLETE"] + by_status["VERIFIED_EMPTY"],
                "confirmed_empty_windows": by_status["VERIFIED_EMPTY"],
                "unresolved_windows": by_status["REVIEW_REQUIRED"] + by_status["FAILED"] + by_status["BLOCKED"],
                "pending_windows": sum(by_status[s] for s in pend),
                "states_touched": len(by_state),
                "states_with_no_pending_window": sorted(s for s, c in by_state.items() if done(c)),
                "districts_touched": len(dist),
                "districts_with_no_pending_window": sum(all(v) for v in dist.values()),
                "requests_in_ledger": stations,
                "requests_this_session": self.requests_this_session,
                "invocations_this_session": self.invocations,
                "by_state": {s: {k: v for k, v in sorted(c.items())} for s, c in sorted(by_state.items())},
            },
            **({"selected_states": self.selected_states()} if self.states else {}),
            "authorizations": auths, "last_verify": self.last_verify, "blocker": self.blocker,
            "legacy_not_counted": LEGACY_INVENTORY,
            "checkpoint": "SAVED (durable SQLite; every attempt committed before the next)",
            "nationwide_claim": "NONE: counts cover only what the checkpoint holds; source geography gaps are listed "
                                "in data/coverage/groundwater_unresolved.csv after --finalize",
        }
        if self.states:
            doc["title"] = "AQUAVIZ - GROUNDWATER COLLECTION, SELECTED STATES: " + ", ".join(self.states)
        self.progress_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.progress_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, indent=1, default=str) + "\n", encoding="utf-8")
        os.replace(tmp, self.progress_path)
        return doc

    def selected_states(self) -> dict:
        con = self.ro()
        try:
            return state_table(con, self.q, self.cp)
        finally:
            con.close()

    def banner(self, doc: dict) -> None:
        m = doc["m3_checkpoint"]
        cur = doc["current"].get("last_requested_window") or {}
        a = doc["authorizations"].get(self.current.get("authorization_id"), {})
        self.log(("AQUAVIZ groundwater (" + "/".join(self.states) + ") | " if self.states else "AQUAVIZ nationwide groundwater | ")
                 + 
                 f"auth {self.current.get('authorization_id')} | at {cur.get('state_name')} / "
                 f"{cur.get('district_name')} / {cur.get('agency_name')} {cur.get('start_date')} | "
                 f"verified {m['verified_observations']:,} (+{m['new_verified_this_session']:,} this session) | "
                 f"windows done {m['completed_windows']:,} (empty {m['confirmed_empty_windows']:,}), "
                 f"unresolved {m['unresolved_windows']:,}, pending {m['pending_windows']:,} | "
                 f"requests this session {self.requests_this_session:,}; auth remaining {a.get('remaining')}")

    # ------------------------------------------------------------------ verification (periodic, essential only)
    def verify(self) -> bool:
        t = time.time()
        code, out = self.child(["verify"], "verify")
        self.last_verify = {"utc": utcnow(), "exit": code, "pass": code == 0, "seconds": round(time.time() - t)}
        self.log(f"verify exit {code} ({self.last_verify['seconds']} s)")
        return code == 0

    # ------------------------------------------------------------------ one authorization
    def run_authorization(self, entry: dict) -> str:
        aid = entry["authorization_id"]
        st = self.auth_state.setdefault(aid, {})
        rec = self.record(aid)
        if rec is None or rec.get("status") != "ACTIVE":
            st["result"] = f"SKIPPED: record {'missing' if rec is None else rec.get('status')}"
            self.log(f"{aid}: {st['result']}")
            return "NEXT"
        if gate.validate_record(rec) or rec.get("record_sha256") != gate.record_sha256(rec):
            self.blocker = f"{aid}: authorization record invalid or edited after hashing"
            return "STOP"
        self.current = {"authorization_id": aid, "scope": rec["scope"].get("manifest")}
        rep_last = self.last_report(rec)
        if rep_last and rep_last["outcome"]["class"] == rep.DONE and rep_last["scope_id"] == rec["scope"]["scope_id"]:
            st["result"] = "COMPLETE (earlier run)"
            self.log(f"{aid}: scope already complete")
            return "NEXT"
        circuit = rate = idle = 0
        planned = False
        recovered_reports: set[int] = set()
        while True:
            rec = self.record(aid)
            if rec is None or rec.get("status") != "ACTIVE":
                st["result"] = "STOPPED: record no longer ACTIVE"
                return "NEXT"
            u = self.usage(rec)
            remaining = u["remaining"] or 0
            if remaining <= 0:
                st["result"] = "BUDGET_EXHAUSTED"
                self.log(f"{aid}: cumulative budget exhausted ({u['used']}/{u['cap']}); pending work stays for a "
                         "continuation authorization")
                return "NEXT"
            n = min(int(self.q["per_invocation_max"]), int(rec["per_run_limit"]), remaining)
            if STOP_FILE.exists():
                os.replace(STOP_FILE, STOP_FILE.with_name(f"STOP.honoured_{datetime.now().strftime('%Y%m%dT%H%M%S')}"))
                st["result"] = "HALTED by operator STOP file (resumable)"
                self.log(f"{aid}: STOP file found; no further batch scheduled")
                return "HALT"
            others = self.other_collectors()
            if others:
                self.blocker = f"another collector became active: {others}"
                return "STOP"
            before = self.ledger_total()
            self.log(f"{aid}: collect --max-requests {n} (used {u['used']}/{u['cap']})")
            code, out = self.child(["collect", "--phase", entry.get("phase", self.q["phase"]), "--authorization-id", aid,
                                    "--max-requests", str(n), "--bytes-per-response", str(self.q["bytes_per_response"]),
                                    "--sidecar-bytes", str(self.q["sidecar_bytes"]), "--reserve-gib",
                                    str(self.q["reserve_gib"]), "--preflight-approval", entry["preflight_approval"]],
                                   f"collect_{aid}")
            sent = self.ledger_total() - before
            self.requests_this_session += sent
            self.invocations += 1
            last = self.last_report(rec) or {}
            if not last and code != EXIT_REFUSED:
                # the batch ended without its report: write it now, before anything else is scheduled
                rid = self._latest_run_id(rec)
                if rid is not None and self.ensure_report(entry.get("phase", self.q["phase"]), aid, rid):
                    last = self.last_report(rec) or {}
                else:
                    self.blocker = f"{aid}: run {rid} has no valid data report; operator review needed"
                    return "STOP"
            status = (last.get("outcome") or {}).get("run_status")
            st.update(last_exit=code, last_run_status=status, last_run_id=last.get("run_id"),
                      windows=(last.get("windows") or {}).get("status_counts"),
                      verified_in_scope=(last.get("observations") or {}).get("verified_in_scope"))
            self.log(f"{aid}: exit {code}, run {last.get('run_id')} {status}, sent {sent}")
            if code == EXIT_REFUSED:
                if not planned and "are not registered" in out:
                    self.log(f"{aid}: registering scope windows (plan, local write, no request)")
                    pc, pout = self.child(["plan", "--authorization-id", aid], f"plan_{aid}")
                    if pc != 0:
                        self.blocker = f"{aid}: plan failed (exit {pc}); see logs"
                        return "STOP"
                    planned = True
                    continue
                if "budget insufficient" in out:
                    st["result"] = "BUDGET_EXHAUSTED"
                    return "NEXT"
                m_rep = re.search(r"run (\d+) of (\S+) has no data report", out)
                if m_rep and m_rep.group(2) == aid:
                    rid = int(m_rep.group(1))
                    if rid not in recovered_reports:
                        recovered_reports.add(rid)
                        if self.ensure_report(entry.get("phase", self.q["phase"]), aid, rid):
                            continue
                self.blocker = f"{aid}: collect REFUSED (exit 3); reasons in {LOG_DIR / 'invocations'}"
                return "STOP"
            self.banner(self.write_progress("RUNNING"))
            if self.invocations % int(self.q.get("verify_every_invocations", 10)) == 0 and not self.verify():
                self.blocker = "verify FAILED: evidence/checkpoint validation; stopped before more requests"
                return "STOP"
            if code == EXIT_OK:
                st["result"] = "COMPLETE"
                return "NEXT"
            if code == EXIT_PAUSE:
                if status == "CIRCUIT_OPEN":
                    circuit += 1
                    if circuit >= MAX_CIRCUIT:
                        self.blocker = f"{aid}: circuit breaker opened {circuit} times in a row (source-wide failure?)"
                        return "STOP"
                    self.log(f"circuit open; waiting {CIRCUIT_WAIT_S} s")
                    time.sleep(CIRCUIT_WAIT_S)
                    continue
                circuit = 0
                if sent == 0:
                    idle += 1
                    if idle >= MAX_IDLE:
                        st["result"] = f"STALLED: {idle} invocations sent nothing ({status}); remaining windows deferred"
                        self.log(f"{aid}: {st['result']}")
                        return "NEXT"
                    self.log(f"nothing sent ({status}); waiting {DEFER_WAIT_S} s")
                    time.sleep(DEFER_WAIT_S)
                    continue
                idle = 0
                continue
            note = str((last.get("stop_reason") or {}).get("note") or "")
            if code == EXIT_STOP and status == "FAILED_WORK_REMAINS" and "still pending: none" in note:
                # Every window is finished except isolated windows needing review (source errors, inconsistent
                # empties). They are recorded (REVIEW_REQUIRED, evidence archived) and the queue continues.
                st["result"] = f"COMPLETE_WITH_UNRESOLVED ({note})"
                self.log(f"{aid}: {st['result']}")
                return "NEXT"
            if code == EXIT_STOP and status == "STOPPED_RATE_LIMITED" and rate < MAX_RATE_LIMIT:
                rate += 1
                self.log(f"rate limited; waiting {RATE_LIMIT_WAIT_S} s before resuming ({rate}/{MAX_RATE_LIMIT})")
                time.sleep(RATE_LIMIT_WAIT_S)
                continue
            self.blocker = f"{aid}: exit {code}, run status {status}; operator review needed (see run report)"
            return "STOP"

    # ------------------------------------------------------------------ main loop
    def run(self, wait_for_handover: bool = False) -> int:
        self.acquire_lock(wait_for_handover)
        try:
            self.log(f"runner start pid {os.getpid()}; queue {[e['authorization_id'] for e in self.q['queue']]}; "
                     f"verified at start {self.start_verified:,}; ledger {self.ledger_total():,}")
            self.write_progress("STARTING")
            done: set[str] = set()
            while True:
                # Re-read the queue after every authorization: entries appended meanwhile (newly activated
                # authorizations) are picked up without restarting. Settings of the session stay as started.
                self.q["queue"] = json.loads(self.queue_file.read_text(encoding="utf-8"))["queue"]
                todo = [e for e in self.q["queue"] if e["authorization_id"] not in done]
                if not todo:
                    break
                entry = todo[0]
                done.add(entry["authorization_id"])
                res = self.run_authorization(entry)
                if res == "HALT":
                    self.verify()
                    self.banner(self.write_progress("STOPPED_BY_OPERATOR"))
                    self.log("stopped at a batch boundary on operator request; rerun the same command to resume")
                    return EXIT_PAUSE
                if res == "STOP":
                    self.log(f"STOPPED: {self.blocker}")
                    self.verify()
                    self.write_progress("STOPPED_BLOCKER")
                    return EXIT_STOP
            ok = self.verify()
            if not ok:
                self.blocker = "final verify FAILED"
            doc = self.write_progress("QUEUE_FINISHED" if ok else "STOPPED_BLOCKER")
            self.banner(doc)
            self.log("queue finished: every queued authorization is complete, exhausted or skipped "
                     f"({ {k: v.get('result') for k, v in self.auth_state.items()} })")
            if ok:
                self.release_lock()
                self.log("finalizing: coverage CSVs, summary and state/year export (no request)")
                finalize(with_export=True, queue=self.q)
                self.log(f"final outputs: {COVERAGE_DIR}, {SUMMARY}")
            return EXIT_OK if ok else EXIT_STOP
        except KeyboardInterrupt:
            self.log("interrupted by operator; checkpoint is durable, rerun the same command to resume")
            self.write_progress("INTERRUPTED")
            return 130
        finally:
            self.release_lock()


# ---------------------------------------------------------------------- streaming state/year export
def export_partitions(prof) -> dict:
    """Verified observations as state/year CSV partitions, streamed window by window (never all in RAM).

    Only VERIFIED_COMPLETE windows, only VALID OK pages whose archived body still matches its sha256. Each
    record goes through the existing ``observations.normalise`` (value text kept verbatim, unit as received,
    full provenance); exact duplicate records (same fingerprint) inside a partition are dropped and counted.
    Output is rebuilt from scratch into a temporary folder and swapped in at the end.
    """
    import hashlib
    from level1_groundwater.src import api_contract as ac
    from level1_groundwater.src.observations import normalise
    base = Path(prof.processed_dir) / "partitions"
    tmp = Path(prof.processed_dir) / "partitions_building"
    if tmp.exists():
        import shutil
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    con = sqlite3.connect(f"file:{Path(prof.checkpoint_path).as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    wins = con.execute("SELECT window_id, state_name, district_name, agency_name, start_date, api_startdate, "
                       "api_enddate FROM windows WHERE status='VERIFIED_COMPLETE' ORDER BY state_name, "
                       "substr(start_date,1,4), district_name, agency_name, start_date").fetchall()
    stats = {"rows_written": 0, "exact_duplicates_dropped": 0, "bad_bodies": 0, "partitions": 0}
    stations, modes, units = set(), Counter(), Counter()
    first = last = None
    per_state: dict[str, dict] = defaultdict(lambda: {"rows": 0, "stations": set(), "modes": Counter(),
                                                      "first": None, "last": None})
    cur_key, writer, fh, seen, cols = None, None, None, set(), None
    for w in wins:
        key = (w["state_name"], w["start_date"][:4])
        if key != cur_key:
            if fh:
                fh.close()
            d = tmp / f"state={slug_path(key[0])}" / f"year={key[1]}"
            d.mkdir(parents=True, exist_ok=True)
            fh = (d / "observations.csv").open("w", newline="", encoding="utf-8")
            writer, seen, cur_key = None, set(), key
            stats["partitions"] += 1
        for p in con.execute("SELECT page, attempt_uid, body_rel, body_sha256, http_status FROM pages WHERE window_id=? "
                             "AND validation_status='VALID' AND outcome=? ORDER BY page", (w["window_id"], ac.OK)):
            data = (Path(prof.raw_dir) / p["body_rel"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != p["body_sha256"]:
                stats["bad_bodies"] += 1
                continue
            for i, rec in enumerate(ac.classify(p["http_status"], data).records or []):
                row = normalise(rec, window_id=w["window_id"], page=p["page"], attempt_uid=p["attempt_uid"],
                                body_sha256=p["body_sha256"], index=i, window_start=w["api_startdate"],
                                window_end_inclusive=w["api_enddate"])
                if row["record_fingerprint"] in seen:
                    stats["exact_duplicates_dropped"] += 1
                    continue
                seen.add(row["record_fingerprint"])
                row = {"request_state": w["state_name"], "request_district": w["district_name"],
                       "request_agency": w["agency_name"], **row}
                if writer is None:
                    cols = list(row)
                    writer = csv.DictWriter(fh, fieldnames=cols)
                    writer.writeheader()
                writer.writerow(row)
                stats["rows_written"] += 1
                if row["source_station_code"]:
                    stations.add((row["agency"], row["source_station_code"]))
                modes[row["acquisition_mode"] or "NOT_SUPPLIED"] += 1
                units[row["unit"] or "NOT_SUPPLIED"] += 1
                t = row["data_time_original"]
                ps = per_state[w["state_name"]]
                ps["rows"] += 1
                ps["modes"][row["acquisition_mode"] or "NOT_SUPPLIED"] += 1
                if row["source_station_code"]:
                    ps["stations"].add((row["agency"], row["source_station_code"]))
                if t:
                    first = t if first is None or t < first else first
                    last = t if last is None or t > last else last
                    ps["first"] = t if ps["first"] is None or t < ps["first"] else ps["first"]
                    ps["last"] = t if ps["last"] is None or t > ps["last"] else ps["last"]
    if fh:
        fh.close()
    import shutil
    if base.exists():
        shutil.rmtree(base)
    os.replace(tmp, base)
    return {**stats, "path": str(base), "stations_distinct_agency_code": len(stations),
            "earliest_observation": first, "latest_observation": last, "acquisition_modes": dict(modes),
            "units": dict(units),
            "by_state": {k: {"rows_written": v["rows"], "stations_distinct_agency_code": len(v["stations"]),
                             "acquisition_modes": dict(v["modes"]), "earliest_observation": v["first"],
                             "latest_observation": v["last"]} for k, v in sorted(per_state.items())}}


def slug_path(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")


# ---------------------------------------------------------------------- finalize: coverage tables + summary
def finalize(with_export: bool = True, queue: dict | None = None) -> int:
    """Coverage CSVs and the summary from the checkpoint (read-only on it). No request, no evidence change."""
    cfg = load_config()
    prof = cfg.profile("collection")
    con = sqlite3.connect(f"file:{Path(prof.checkpoint_path).as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    leaves = con.execute("SELECT window_id, state_name, district_name, agency_name, start_date, end_exclusive, status, "
                         "record_count, last_error_category, last_error_detail, status_reason FROM windows "
                         "WHERE status!='SPLIT'").fetchall()
    pend = ("PENDING", "RETRY_PENDING", "PARTIAL", "IN_PROGRESS")
    bad = ("REVIEW_REQUIRED", "FAILED", "BLOCKED")
    COVERAGE_DIR.mkdir(parents=True, exist_ok=True)

    def agg(keyf):
        d = defaultdict(Counter)
        for w in leaves:
            c = d[keyf(w)]
            c["windows"] += 1
            c[w["status"]] += 1
            c["verified_records"] += w["record_count"] if w["status"] == "VERIFIED_COMPLETE" else 0
        return d

    cols = ["windows", "VERIFIED_COMPLETE", "VERIFIED_EMPTY", "REVIEW_REQUIRED", "FAILED", "BLOCKED", "PENDING",
            "RETRY_PENDING", "PARTIAL", "verified_records"]
    for name, keyf, head in (
            ("groundwater_state_coverage.csv", lambda w: (w["state_name"],), ["state"]),
            ("groundwater_district_coverage.csv", lambda w: (w["state_name"], w["district_name"], w["agency_name"]),
             ["state", "district", "agency"]),
            ("groundwater_monthly_coverage.csv", lambda w: (w["state_name"], w["start_date"][:7]), ["state", "month"])):
        d = agg(keyf)
        with (COVERAGE_DIR / name).open("w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(head + cols)
            for k in sorted(d):
                wr.writerow(list(k) + [d[k].get(c, 0) for c in cols])
    with (COVERAGE_DIR / "groundwater_unresolved.csv").open("w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["kind", "state", "district", "agency", "start_date", "end_exclusive", "status", "category", "detail"])
        for w in leaves:
            if w["status"] in bad or w["status"] in pend:
                wr.writerow(["WINDOW", w["state_name"], w["district_name"], w["agency_name"], w["start_date"],
                             w["end_exclusive"], w["status"], w["last_error_category"],
                             (w["last_error_detail"] or w["status_reason"] or "")[:300]])
        for g in json.loads((ROOT / "config" / "groundwater_geography_gaps.json").read_text(encoding="utf-8"))["gaps"] \
                if (ROOT / "config" / "groundwater_geography_gaps.json").is_file() else []:
            wr.writerow(["GEOGRAPHY", g.get("state"), g.get("district", ""), g.get("agency", ""), "", "", "UNRESOLVED",
                         g.get("category"), g.get("detail")])
    st = Counter(w["status"] for w in leaves)
    times = con.execute("SELECT MIN(start_date), MAX(end_exclusive) FROM windows WHERE status='VERIFIED_COMPLETE'").fetchone()
    raw = Path(prof.raw_dir)
    size = sum(p.stat().st_size for p in raw.rglob("*") if p.is_file())
    summary = {
        "generated_utc": utcnow(), "source": "India-WRIS Ground Water Level (phase D, checkpoint " + str(prof.checkpoint_path) + ")",
        "verified_observations": sum(w["record_count"] for w in leaves if w["status"] == "VERIFIED_COMPLETE"),
        "records_in_unresolved_windows_not_certified": sum(w["record_count"] for w in leaves if w["status"] in bad),
        "states_with_windows": len({w["state_name"] for w in leaves}),
        "district_agency_combinations": len({(w["state_name"], w["district_name"], w["agency_name"]) for w in leaves}),
        "districts": len({(w["state_name"], w["district_name"]) for w in leaves}),
        "agencies": len({w["agency_name"] for w in leaves}),
        "verified_window_date_span": list(times),
        "windows_by_status": dict(st), "completed_windows": st["VERIFIED_COMPLETE"] + st["VERIFIED_EMPTY"],
        "confirmed_empty_windows": st["VERIFIED_EMPTY"], "unresolved_windows": sum(st[s] for s in bad),
        "pending_windows": sum(st[s] for s in pend),
        "requests_in_ledger": con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0],
        "raw_archive_bytes": size, "checkpoint_bytes": Path(prof.checkpoint_path).stat().st_size,
        "legacy_not_counted": LEGACY_INVENTORY,
        "notes": ["No nationwide coverage claim: India-WRIS geography gaps are listed in groundwater_unresolved.csv.",
                  "Legacy Tamil Nadu holdings are not merged or deduplicated against M3 here (different provenance)."],
    }
    if with_export:
        others = Runner.other_collectors()
        summary["export"] = (export_partitions(prof) if not others
                             else {"skipped": f"a collector is running ({len(others)} process(es)); rerun --finalize later"})
    SUMMARY.write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
    if queue and queue.get("states"):
        con.row_factory = sqlite3.Row
        write_state_report(state_table(con, queue, Path(prof.checkpoint_path)), queue, summary.get("export"))
    print(json.dumps(summary, indent=1, default=str))
    return 0


# ---------------------------------------------------------------------- selected-state table (checkpoint values)
def state_table(con: sqlite3.Connection, q: dict, cp: Path) -> dict:
    """Per selected state, from the checkpoint only: source registry size, windows of the queue's period
    (2020-01-01 .. q['end']) by outcome, and the usage of the state's authorization in the queue."""
    end = q.get("end", "9999-12-31")
    pend = ("PENDING", "RETRY_PENDING", "PARTIAL", "IN_PROGRESS")
    bad = ("REVIEW_REQUIRED", "FAILED", "BLOCKED")
    auth_by_state = {e["state"]: e["authorization_id"] for e in q.get("queue", []) if e.get("state")}
    out = {}
    for st in q.get("states", []):
        g = con.execute("SELECT COUNT(DISTINCT district_id), COUNT(DISTINCT district_name_source) FROM geo_districts d "
                        "JOIN geo_states s USING(state_code) WHERE s.state_name_source=?", (st,)).fetchone()
        a = con.execute("SELECT COUNT(DISTINCT district_id), COUNT(*), GROUP_CONCAT(DISTINCT agency_name_source) "
                        "FROM geo_agencies WHERE state_name_source=?", (st,)).fetchone()
        rows = con.execute("SELECT district_name, agency_name, status, COUNT(*), COALESCE(SUM(record_count),0) "
                           "FROM windows WHERE state_name=? AND status!='SPLIT' AND start_date>='2020-01-01' AND "
                           "start_date<=? GROUP BY district_name, agency_name, status", (st, end)).fetchall()
        c, dist, trip = Counter(), defaultdict(Counter), defaultdict(Counter)
        verified = 0
        for d, ag, s, n, r in rows:
            c[s] += n
            dist[d][s] += n
            trip[(d, ag)][s] += n
            verified += r if s == "VERIFIED_COMPLETE" else 0
        is_done = lambda x: not any(x.get(s) for s in pend)  # noqa: E731
        aid = auth_by_state.get(st)
        rec = Runner.record(aid) if aid else None
        try:
            u = rep.authorization_usage(cp, rec) if rec else {}
        except Exception as exc:  # a collector holds the writer lock (read refused): usage shown after the batch
            u = {"note": f"usage not readable now: {exc}"}
        pending, unresolved = sum(c[s] for s in pend), sum(c[s] for s in bad)
        expected = next((e.get("request_triples") for e in q.get("queue", []) if e.get("state") == st), None)
        status = ("NOT_REGISTERED" if not rows else "IN_PROGRESS" if pending or (expected and len(trip) < expected) else
                  "COMPLETE_WITH_UNRESOLVED" if unresolved else "COMPLETE")
        out[st] = {
            "source_district_ids": g[0], "source_district_names": g[1],
            "district_ids_with_agency": a[0], "district_agency_rows": a[1], "agencies": (a[2] or "").split(","),
            "request_triples_in_scope": expected,
            "request_districts_registered": len(dist), "request_triples_registered": len(trip),
            "districts_processed": sum(is_done(x) for x in dist.values()),
            "triples_processed": sum(is_done(x) for x in trip.values()),
            "windows": sum(c.values()), "windows_completed": c["VERIFIED_COMPLETE"] + c["VERIFIED_EMPTY"],
            "windows_with_data": c["VERIFIED_COMPLETE"], "confirmed_empty_windows": c["VERIFIED_EMPTY"],
            "unresolved_windows": unresolved, "pending_windows": pending, "verified_readings": verified,
            "authorization_id": aid, "authorization_status": (rec or {}).get("status"),
            "requests_cap": u.get("cap"), "requests_used": u.get("used"), "requests_remaining": u.get("remaining"),
            "status": ("BUDGET_EXHAUSTED" if pending and u.get("remaining") == 0 else status),
        }
    return out


def write_state_report(table: dict, q: dict, export: dict | None) -> None:
    """CSV + JSON of the selected-state table, plus per-state export profile when the export ran."""
    prefix = q.get("report_prefix", "groundwater_selected_states")
    by_state = (export or {}).get("by_state", {}) if isinstance(export, dict) else {}
    cols = ["state", "source_district_ids", "request_districts_registered", "districts_processed",
            "verified_readings", "windows_completed", "confirmed_empty_windows", "unresolved_windows",
            "pending_windows", "stations", "earliest_observation", "latest_observation", "acquisition_modes",
            "authorization_id", "requests_used", "requests_cap", "requests_remaining", "status"]
    with (COVERAGE_DIR / f"{prefix}_coverage.csv").open("w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(cols)
        for st, r in table.items():
            e = by_state.get(st, {})
            wr.writerow([st, r["source_district_ids"], r["request_districts_registered"], r["districts_processed"],
                         r["verified_readings"], r["windows_completed"], r["confirmed_empty_windows"],
                         r["unresolved_windows"], r["pending_windows"], e.get("stations_distinct_agency_code", ""),
                         e.get("earliest_observation", ""), e.get("latest_observation", ""),
                         json.dumps(e.get("acquisition_modes", {})), r["authorization_id"], r["requests_used"],
                         r["requests_cap"], r["requests_remaining"], r["status"]])
    (ROOT / "data" / "audit" / f"{prefix}_report.json").write_text(
        json.dumps({"generated_utc": utcnow(), "states": table, "export_by_state": by_state,
                    "period": ["2020-01-01", q.get("end")], "legacy_not_counted": LEGACY_INVENTORY},
                   indent=1, default=str) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true", help="print current progress (read-only, no request)")
    ap.add_argument("--finalize", action="store_true", help="write coverage CSVs and the summary (no request)")
    ap.add_argument("--no-export", action="store_true", help="with --finalize: coverage and summary only")
    ap.add_argument("--queue", default=str(QUEUE_FILE))
    ap.add_argument("--wait-for-handover", action="store_true",
                    help="if a runner is active, wait until it stops at its next batch boundary, then start")
    a = ap.parse_args(argv)
    if a.finalize:
        return finalize(with_export=not a.no_export, queue=json.loads(Path(a.queue).read_text(encoding="utf-8")))
    r = Runner(Path(a.queue))
    if a.status:
        if r.progress_path.is_file():
            print(r.progress_path.read_text(encoding="utf-8"))
        return 0
    return r.run(a.wait_for_handover)


if __name__ == "__main__":
    sys.exit(main())
