"""Focused offline tests for the Level 2 rainfall collector (no network: an in-process fake source)."""
from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

from level2_rainfall.src import rainfall_checkpoint as ck
from level2_rainfall.src import rainfall_collector as rcol
from level2_rainfall.src import rainfall_contract as rc
from level2_rainfall.src import rainfall_coverage as cov
from level2_rainfall.src.rainfall_client import HttpsTransport, LiveNotPermitted, RainfallClient, retry_after_seconds
from level2_rainfall.src.rainfall_config import ROOT, last_completed_month_end, resolve_end
from level2_rainfall.src.rainfall_guard import GROUNDWATER_CMD_RE, RainfallLock, LockBusy, groundwater_activity
from level2_rainfall.tests.fake_wris import NO_DATA, FakeWris, Sandbox


def run(sb: Sandbox, fake: FakeWris, stop=lambda: False):
    cp = ck.Checkpoint(sb.cfg.path("checkpoint_path"))
    client = RainfallClient(sb.cfg, cp, fake, sb.cfg.path("raw_dir"), run_id=cp.start_run(os.getpid(), "test"),
                            sleeper=lambda s: None)
    col = rcol.Collector(sb.cfg, sb.queue, cp, client, sleeper=lambda s: None, stop_requested=stop)
    try:
        return col.run(), cp
    except BaseException:
        cp.close()
        raise


class ContractTests(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(rc.classify(200, json.dumps(NO_DATA).encode()).kind, rc.EMPTY)
        self.assertEqual(rc.classify(200, b'{"statusCode":200,"message":"x","data":[]}').kind, rc.UNKNOWN)
        self.assertEqual(rc.classify(200, b'{"statusCode":429,"message":"slow down","data":[]}').kind, rc.TRANSIENT)
        self.assertEqual(rc.classify(503, b"").kind, rc.TRANSIENT)
        self.assertEqual(rc.classify(None, None, "TIMEOUT").kind, rc.TRANSIENT)
        self.assertEqual(rc.classify(403, b"").kind, rc.AUTH)
        self.assertEqual(rc.classify(302, b"").kind, rc.REDIRECT)
        self.assertEqual(rc.classify(200, b'{"statusCode":200,"message":"x","data":[{"a":1}],"extra":1}').kind,
                         rc.UNKNOWN)
        self.assertEqual(rc.classify(200, b'{"statusCode":200,"statusCode":200,"message":"x","data":[]}').kind,
                         rc.SCHEMA_ERROR)

    def test_dataset_code_selection_never_guesses(self):
        rows = [{"datasetcode": "GWATERLVL", "datasetdescription": "Ground Water Level"},
                {"datasetcode": "RFX", "datasetdescription": "Rain Fall"},
                {"datasetcode": "SNW", "datasetdescription": "SnowFall"}]
        self.assertEqual(rc.select_dataset_code(rows, ["rainfall"], None)[0], "RFX")
        with self.assertRaises(rc.ContractBlocked):
            rc.select_dataset_code(rows + [{"datasetcode": "RF2", "datasetdescription": "RAINFALL"}], ["rainfall"], None)
        with self.assertRaises(rc.ContractBlocked):
            rc.select_dataset_code(rows[:1], ["rainfall"], None)
        with self.assertRaises(rc.ContractBlocked):
            rc.select_dataset_code(rows, ["rainfall"], "NOT_LISTED")

    def test_request_parameters(self):
        q = rc.data_params("Tamil Nadu", "Karur", "CWC", "2020-01-01", "2020-12-31", 0, 1000)
        self.assertEqual(q["download"], "false")
        with self.assertRaises(ValueError):
            rc.data_params("Tamil Nadu", " Karur", "CWC", "2020-01-01", "2020-12-31", 0, 1000)
        with self.assertRaises(ValueError):
            rc.data_params("Tamil Nadu", "Karur", "CWC", "2020-01-01", "2020-12-31", 0, 1001)

    def test_retry_after(self):
        self.assertEqual(retry_after_seconds([("Retry-After", "30")]), 30.0)
        self.assertIsNone(retry_after_seconds([]))


class WindowTests(unittest.TestCase):
    def test_windows_and_end_cap(self):
        self.assertEqual(rcol.year_windows(date(2020, 1, 1), date(2021, 3, 31)),
                         [("2020-01-01", "2020-12-31"), ("2021-01-01", "2021-03-31")])
        self.assertEqual(rcol.month_windows(date(2020, 1, 1), date(2020, 3, 15), 1)[-1], ("2020-03-01", "2020-03-15"))
        self.assertEqual(rcol.split_halves("2020-01-01", "2020-01-04"),
                         [("2020-01-01", "2020-01-02"), ("2020-01-03", "2020-01-04")])
        self.assertIsNone(rcol.split_halves("2020-01-01", "2020-01-01"))
        self.assertEqual(last_completed_month_end(date(2026, 12, 3)), date(2026, 11, 30))
        self.assertEqual(resolve_end("2027-05-01", date(2026, 12, 3)), date(2026, 11, 30))


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def test_end_to_end_discovery_collection_export(self):
        fake = FakeWris(2500)
        outcome, cp = run(self.sb, fake)
        try:
            self.assertEqual(outcome, rcol.QUEUE_FINISHED)
            self.assertEqual(cp.get_meta("dataset_code"), "RF_TEST")
            # Karur (1) and KARUR (3) are one request identity; Emptyville has no agency
            units = cp.conn.execute("SELECT * FROM units").fetchall()
            self.assertEqual(len(units), 1)
            self.assertEqual(json.loads(units[0]["alias_ids"]), ["1", "3"])
            w = {r["start_date"]: r for r in cp.conn.execute("SELECT * FROM windows")}
            self.assertEqual(w["2021-01-01"]["status"], ck.COMPLETE)
            self.assertEqual(w["2021-01-01"]["records_saved"], 2500)
            self.assertEqual(w["2020-01-01"]["status"], ck.CONFIRMED_EMPTY)
            self.assertEqual(w["2020-01-01"]["empty_confirmations"], 2)
            # pages 0,1,2 for 2021 (short last page) + 2 empty confirmations for 2020
            self.assertEqual(len(fake.data_requests()), 5)
            self.assertEqual(json.loads(cp.get_meta("states_not_in_source"))[0]["state"], "Odisha")
            summary = cov.export(cp, self.sb.cfg, self.sb.queue, 4)
        finally:
            cp.close()
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["partitions"]["rows_written"], 2500)
        tn = summary["states"][0]
        self.assertEqual((tn["districts_available"], tn["rainfall_observations"]), (3, 2500))
        self.assertEqual(tn["earliest_datatime"], "2021-01-01T00:00:00")
        part = next((self.sb.cfg.path("partitions_dir")).rglob("*.jsonl.gz"))
        lines = gzip.decompress(part.read_bytes()).decode("utf-8").splitlines()
        self.assertEqual(len(lines), 2500)
        first = json.loads(lines[0])
        self.assertEqual(first["record"], fake.records[0])        # verbatim, including null dataValue
        self.assertIsNone(first["record"]["dataValue"])
        self.assertEqual(first["record"]["unit"], "mm")
        cov_dir = self.sb.cfg.path("coverage_dir")
        dist = (cov_dir / "rainfall_district_coverage.csv").read_text(encoding="utf-8")
        self.assertIn("NO_RAINFALL_AGENCY_IN_SOURCE", dist)
        self.assertIn("NOT_IN_SOURCE", (cov_dir / "rainfall_unresolved.csv").read_text(encoding="utf-8"))
        self.assertTrue((cov_dir / "rainfall_monthly_coverage.csv").exists())

    def test_source_failure_is_never_confirmed_empty(self):
        fake = FakeWris(10)
        fake.fail_windows = {("2020-01-01", "2020-12-31")}
        outcome, cp = run(self.sb, fake)
        try:
            row = cp.conn.execute("SELECT * FROM windows WHERE start_date='2020-01-01'").fetchone()
            self.assertEqual(row["status"], ck.FAILED)
            self.assertEqual(row["empty_confirmations"], 0)
            self.assertEqual(row["attempts"], 2)                  # two passes, never back-to-back
            failed = cp.scalar("SELECT COUNT(*) FROM requests WHERE outcome='TRANSIENT'")
            self.assertEqual(failed, 2 * 4)                        # 4 bounded attempts per pass
        finally:
            cp.close()

    def test_interrupted_window_resumes_without_duplicate_pages(self):
        fake = FakeWris(2500)
        # discovery: 1 catalogue + 1 states + 1 districts + 3 agencies (+1 empty confirmation) = 7;
        # then 2020 (2 empty) and 2021 page 0, page 1 -> interrupt while sending page 2 (request 12)
        fake.raise_after = 12
        with self.assertRaises(KeyboardInterrupt):
            run(self.sb, fake)
        cp = ck.Checkpoint(self.sb.cfg.path("checkpoint_path"))
        w = cp.conn.execute("SELECT * FROM windows WHERE start_date='2021-01-01'").fetchone()
        self.assertEqual((w["status"], w["pages_done"]), (ck.PARTIAL, 2))
        cp.close()
        fake.raise_after = None
        n_before = len(fake.data_requests())
        outcome, cp = run(self.sb, fake)
        try:
            self.assertEqual(outcome, rcol.QUEUE_FINISHED)
            resumed = fake.data_requests()[n_before:]
            self.assertEqual([r["query"]["page"] for r in resumed], ["2"])   # only the missing page
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM pages"), 3)
            self.assertEqual(cp.scalar("SELECT records_saved FROM windows WHERE start_date='2021-01-01'"), 2500)
        finally:
            cp.close()

    def test_unstable_pagination_splits_and_exports_leaves_only(self):
        fake = FakeWris(2500)
        fake.unstable_if_span_over_days = 200
        outcome, cp = run(self.sb, fake)
        try:
            self.assertEqual(outcome, rcol.QUEUE_FINISHED)
            parent = cp.conn.execute("SELECT * FROM windows WHERE start_date='2021-01-01' AND parent_id IS NULL").fetchone()
            self.assertEqual(parent["status"], ck.SPLIT)
            kids = cp.conn.execute("SELECT * FROM windows WHERE parent_id=?", (parent["window_id"],)).fetchall()
            self.assertEqual(sorted(k["status"] for k in kids), [ck.COMPLETE, ck.CONFIRMED_EMPTY])  # 2nd half: no rows
            summary = cov.export(cp, self.sb.cfg, self.sb.queue, 4)
            self.assertEqual(summary["partitions"]["rows_written"], 2500)    # parent's page 0 not double-counted
            self.assertGreater(summary["counters"]["observations_downloaded"], 2500)
        finally:
            cp.close()

    def test_page_cap_splits_window(self):
        self.sb.cfg.collection["max_pages_per_window"] = 2
        outcome, cp = run(self.sb, FakeWris(2500))
        try:
            self.assertEqual(outcome, rcol.QUEUE_FINISHED)
            self.assertEqual(cp.scalar("SELECT SUM(records_saved) FROM windows WHERE status='COMPLETE'"), 2500)
            self.assertGreaterEqual(cp.scalar("SELECT COUNT(*) FROM windows WHERE status='SPLIT'"), 1)
        finally:
            cp.close()

    def test_later_end_adds_only_new_months(self):
        self.sb.write_queue("2021-06-30")
        _, cp = run(self.sb, FakeWris(100))
        cp.close()
        self.sb.write_queue("2021-12-31")
        fake = FakeWris(100)
        _, cp = run(self.sb, fake)
        try:
            starts = sorted(r[0] for r in cp.conn.execute("SELECT start_date FROM windows"))
            self.assertEqual(starts, ["2020-01-01", "2021-01-01", "2021-07-01"])
            self.assertEqual([(r["query"]["startdate"], r["query"]["enddate"]) for r in fake.data_requests()],
                             [("2021-07-01", "2021-12-31")] * 2)   # only the new window (2 empty confirmations)
            self.assertEqual(sum(1 for x in fake.log if x["path"] != "/Dataset/RainFall"), 0)  # discovery reused
        finally:
            cp.close()

    def test_progress_counts_requests_and_observations_separately(self):
        _, cp = run(self.sb, FakeWris(2500))
        try:
            doc = cov.write_progress(self.sb.queue.progress_file, cp, self.sb.queue, 4, process_status="FINISHED",
                                     current=None, run_id=1, requests_this_run=None)
        finally:
            cp.close()
        self.assertEqual(doc["observations_saved"], 2500)
        self.assertEqual(doc["api_requests_transmitted"], 12)   # 7 discovery + 5 data
        self.assertEqual(doc["pending_windows"], 0)
        self.assertIn("Tamil Nadu", cov.format_status(doc))


class SafetyTests(unittest.TestCase):
    def test_transport_closed_until_gate_opens(self):
        t = HttpsTransport(["indiawris.gov.in"], 5)
        with self.assertRaises(LiveNotPermitted):
            t("POST", "https://indiawris.gov.in/Dataset/RainFall", None, {})

    def test_rainfall_command_never_matches_groundwater_handover_pattern(self):
        cmd = r'"E:\classification\.venv\Scripts\python.exe" -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json'
        self.assertIsNone(GROUNDWATER_CMD_RE.search(cmd))
        # read-only: the groundwater runner's own pattern must be the one mirrored here
        gw = (ROOT / "level1_groundwater" / "collect_nationwide.py").read_text(encoding="utf-8")
        self.assertIn(GROUNDWATER_CMD_RE.pattern, gw)
        self.assertIsNotNone(GROUNDWATER_CMD_RE.search(r"python.exe -B level1_groundwater\collect_nationwide.py"))

    def test_groundwater_guard_reads_progress_and_pid(self):
        sb = Sandbox()
        try:
            p = sb.root / "gw_progress.json"
            p.write_text(json.dumps({"runner_state": "RUNNING", "runner_pid": os.getpid()}), encoding="utf-8")
            active, _ = groundwater_activity(sb.root, sb.cfg.guard, scan_processes=False)
            self.assertTrue(active)
            dead = subprocess.Popen([sys.executable, "-c", "pass"])
            dead.wait()
            p.write_text(json.dumps({"runner_state": "RUNNING", "runner_pid": dead.pid}), encoding="utf-8")
            active, notes = groundwater_activity(sb.root, sb.cfg.guard, scan_processes=False)
            self.assertEqual(active, [])
            self.assertTrue(any("not running" in n for n in notes))
            p.write_text(json.dumps({"runner_state": "QUEUE_FINISHED", "runner_pid": os.getpid()}), encoding="utf-8")
            self.assertEqual(groundwater_activity(sb.root, sb.cfg.guard, scan_processes=False)[0], [])
        finally:
            sb.cleanup()

    def test_single_rainfall_writer_lock(self):
        sb = Sandbox()
        try:
            lock_path = sb.root / "collector.lock"
            lock_path.write_text(json.dumps({"pid": os.getppid()}), encoding="utf-8")   # a live foreign PID
            with self.assertRaises(LockBusy):
                RainfallLock(lock_path).acquire()
            dead = subprocess.Popen([sys.executable, "-c", "pass"])
            dead.wait()
            lock_path.write_text(json.dumps({"pid": dead.pid}), encoding="utf-8")       # stale
            lk = RainfallLock(lock_path)
            lk.acquire()
            self.assertEqual(json.loads(lock_path.read_text())["pid"], os.getpid())
            lk.release()
            self.assertFalse(lock_path.exists())
        finally:
            sb.cleanup()

    def test_recorded_live_approval_is_preserved(self):
        # Step 3 v3 (H5): live collection was approved by the operator on 2026-12-04. The historical record is
        # read, never written, by tests.
        q = json.loads((ROOT / "config" / "rainfall_four_state_queue.json").read_text(encoding="utf-8"))
        appr = q["live_collection_approval"]
        self.assertIs(appr["approved"], True)
        self.assertEqual(appr["approved_on"], "2026-12-04T05:38:42+00:00")
        self.assertTrue(appr.get("approved_by"))

    # Step 4 (F4, docs/milestone_reports/AQUAVIZ_STEP3_V3_INDEPENDENT_VERIFICATION.md §B.4): the v3 version of this
    # test passed only --queue, so the CLI resolved the LIVE config/rainfall.json, whose checkpoint_path and log_dir
    # point at the live data/checkpoints/rainfall.sqlite and logs/rainfall_collection. Passing a sandbox --config is
    # not enough either: load_config()/load_queue() bind root=ROOT at definition time and inside_root() refuses any
    # path outside the real project. The tests below therefore inject a config and queue rooted in a temporary
    # directory, built from literals (no live file is read), block the network at the transport AND socket level,
    # and record every file open / sqlite3.connect / socket event through an audit hook while the CLI runs.
    def test_cli_refuses_without_approval_and_sends_nothing(self):
        sb = IsolatedRainfallSandbox(approved=False)
        try:
            code, out, events, cp_paths = _run_isolated_cli(sb, ["--queue", "sandbox-queue.json"])
            self.assertEqual(code, 2)
            self.assertIn("REFUSED (no request sent)", out)          # exit 2 is shared with CONFIG ERROR
            self.assertNotIn("CONFIG ERROR", out)
            self.assertEqual(cp_paths, [])                           # the refusal comes before any checkpoint
            self.assertEqual([e for e in events if e[0] in ("sqlite3.connect", "socket.connect",
                                                            "socket.getaddrinfo")], [])
            self.assertEqual(_production_references(events), [])
            self.assertEqual(sorted(p.name for p in sb.root.iterdir()), ["sandbox-queue.json"])   # nothing written
        finally:
            sb.cleanup()

    def test_isolated_sandbox_never_resolves_production_paths_even_if_the_guard_regressed(self):
        # Simulates a regressed approval guard: the sandbox queue IS approved, so cmd_run proceeds to the lock, the
        # log file and the checkpoint. The checkpoint constructor is replaced by a recorder that stops the run, the
        # network is blocked, and every touched path must lie in the sandbox, never in the production project.
        sb = IsolatedRainfallSandbox(approved=True)
        try:
            code, out, events, cp_paths = _run_isolated_cli(
                sb, ["--queue", "sandbox-queue.json", "--allow-concurrent-groundwater"])
            self.assertEqual(code, "CHECKPOINT_RECORDER_STOP")
            self.assertEqual(len(cp_paths), 1)
            self.assertTrue(cp_paths[0].is_relative_to(sb.root), cp_paths[0])
            self.assertNotEqual(cp_paths[0], PRODUCTION_RAINFALL_DB)
            self.assertEqual([e for e in events if e[0] in ("sqlite3.connect", "socket.connect",
                                                            "socket.getaddrinfo")], [])
            self.assertEqual(_production_references(events), [])
            opened = [Path(e[1]).resolve() for e in events if e[0] == "open"]
            self.assertTrue(any(p.parent == sb.root / "logs" for p in opened))   # the log went to the sandbox
        finally:
            sb.cleanup()

    def test_isolated_sandbox_config_contains_no_production_path(self):
        sb = IsolatedRainfallSandbox(approved=False)
        try:
            for key in ("checkpoint_path", "raw_dir", "partitions_dir", "coverage_dir", "log_dir"):
                p = sb.cfg.path(key)
                self.assertTrue(p.is_relative_to(sb.root), (key, p))
                self.assertFalse(p.is_relative_to(ROOT), (key, p))
            for p in (sb.queue.path, sb.queue.progress_file, sb.queue.summary_file):
                self.assertTrue(p.is_relative_to(sb.root), p)
            self.assertFalse(sb.root.is_relative_to(ROOT))
            # the detector itself flags production paths (synthetic events; nothing is opened here)
            self.assertTrue(_production_references([("open", str(PRODUCTION_RAINFALL_DB))]))
            self.assertTrue(_production_references([("open", str(PRODUCTION_RAINFALL_DB) + "-wal")]))
            self.assertTrue(_production_references([("open", str(ROOT / "logs" / "rainfall_collection" / "x.log"))]))
            self.assertTrue(_production_references([("sqlite3.connect", str(sb.root / "any.sqlite"))]))
            self.assertEqual(_production_references([("open", str(sb.root / "logs" / "run.log"))]), [])
        finally:
            sb.cleanup()


# ---------------------------------------------------------------- isolated CLI sandbox (Step 4, F4)
PRODUCTION_RAINFALL_DB = (ROOT / "data" / "checkpoints" / "rainfall.sqlite").resolve()
PRODUCTION_PREFIXES = tuple(p.resolve() for p in (ROOT / "data" / "checkpoints", ROOT / "logs" / "rainfall_collection",
                                                  ROOT / "config", ROOT / "data" / "raw" / "rainfall",
                                                  ROOT / "data" / "audit"))
_AUDIT = {"active": False, "events": []}


def _audit_hook(event, args):
    if _AUDIT["active"] and event in ("open", "sqlite3.connect", "socket.connect", "socket.getaddrinfo"):
        first = args[0] if args else None
        _AUDIT["events"].append((event, first if isinstance(first, (str, bytes, os.PathLike)) else repr(first)))


sys.addaudithook(_audit_hook)        # audit hooks cannot be removed; it records only while _AUDIT["active"]


def _production_references(events) -> list:
    bad = []
    for ev, arg in events:
        if ev in ("sqlite3.connect",):
            bad.append((ev, arg))
            continue
        if ev != "open" or not isinstance(arg, (str, os.PathLike)):
            continue
        try:
            p = Path(arg).resolve()
        except (OSError, ValueError):
            continue
        if p == PRODUCTION_RAINFALL_DB or any(p.is_relative_to(pre) for pre in PRODUCTION_PREFIXES) \
                or Path(str(p)).name.startswith("rainfall.sqlite"):
            bad.append((ev, str(p)))
    return bad


class IsolatedRainfallSandbox:
    """A temporary project root whose config and queue are built from literals: no live config, queue, checkpoint,
    WAL, raw folder or log folder is read, resolved or written."""

    def __init__(self, approved: bool) -> None:
        import tempfile
        from level2_rainfall.src.rainfall_config import RainfallConfig, load_queue
        self.root = Path(tempfile.mkdtemp(prefix="rf_isolated_")).resolve()
        raw = {
            "source": {"name": "isolated-test", "base_url": "https://indiawris.gov.in",
                       "allowed_hosts": ["indiawris.gov.in"], "data_endpoint": "/Dataset/RainFall",
                       "data_method": "POST", "dataset_code": None, "dataset_description_match": ["rainfall"]},
            "collection": {"initial_window_months": 12, "min_window_days": 1, "page_size": 1000,
                           "max_page_size": 1000, "max_pages_per_window": 20, "download_flag": False,
                           "empty_confirm_attempts": 2, "max_window_attempts": 4, "casefold_request_dedup": True},
            "network": {"request_timeout_sec": 5, "max_attempts_per_request": 1, "backoff_base_sec": 0.0,
                        "backoff_max_sec": 0.0, "max_retry_after_sec": 0.0, "jitter_ratio": 0.0,
                        "requests_per_second": 0.5, "outage_consecutive_failures": 1,
                        "outage_cooldown_sec": 0.0, "outage_max_cooldowns": 0, "user_agent": "isolated-test"},
            "storage": {"checkpoint_path": "checkpoints/rainfall.sqlite", "raw_dir": "raw",
                        "partitions_dir": "partitions", "coverage_dir": "coverage", "log_dir": "logs",
                        "min_free_gib": 0.001},
            "groundwater_guard": {"progress_files": ["gw_progress.json"], "lock_files": []},
        }
        self.cfg = RainfallConfig(root=self.root, raw=raw)
        qp = self.root / "sandbox-queue.json"
        qp.write_text(json.dumps({"states": ["Odisha"], "start": "2020-01-01", "end": "2020-12-31",
                                  "progress_file": "progress.json", "summary_file": "summary.json",
                                  "live_collection_approval": {"approved": approved}}), encoding="utf-8")
        self.queue = load_queue(qp, root=self.root, today=date(2026, 12, 3))

    def cleanup(self) -> None:
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)


def _run_isolated_cli(sb: IsolatedRainfallSandbox, argv: list[str]):
    """Run collect_rainfall.main() against the sandbox with the network blocked; returns
    (exit code or 'CHECKPOINT_RECORDER_STOP', stdout, audit events, checkpoint paths requested)."""
    import contextlib
    import io
    import logging
    import signal
    import socket
    from unittest import mock
    from level2_rainfall import collect_rainfall as cli

    class _Stop(Exception):
        pass
    cp_paths = []

    def _checkpoint_recorder(path, *a, **k):
        cp_paths.append(Path(path).resolve())
        raise _Stop()

    def _no_network(*_a, **_k):
        raise AssertionError("network access attempted in an isolated test")

    out = io.StringIO()
    old_sigint = signal.getsignal(signal.SIGINT)
    logger = logging.getLogger("rainfall")
    old_handlers = list(logger.handlers)
    _AUDIT["events"] = []
    try:
        with mock.patch.object(cli, "load_config", lambda *a, **k: sb.cfg), \
             mock.patch.object(cli, "load_queue", lambda *a, **k: sb.queue), \
             mock.patch.object(cli.ck, "Checkpoint", _checkpoint_recorder), \
             mock.patch.object(HttpsTransport, "__call__", _no_network), \
             mock.patch.object(socket.socket, "connect", _no_network), \
             mock.patch.object(socket, "create_connection", _no_network), \
             contextlib.redirect_stdout(out):
            _AUDIT["active"] = True
            try:
                code = cli.main(argv)
            except _Stop:
                code = "CHECKPOINT_RECORDER_STOP"
            finally:
                _AUDIT["active"] = False
    finally:
        signal.signal(signal.SIGINT, old_sigint)
        for h in list(logger.handlers):
            if h not in old_handlers:
                logger.removeHandler(h)
                h.close()
    return code, out.getvalue(), list(_AUDIT["events"]), cp_paths


if __name__ == "__main__":
    unittest.main()
