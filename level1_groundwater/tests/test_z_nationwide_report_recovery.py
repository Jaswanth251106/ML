"""Focused offline tests for collect_nationwide post-run data-report recovery."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from level1_groundwater import collect_nationwide as cn


class NationwideReportRecoveryTests(unittest.TestCase):
    def _make_cp(self, path: Path, run_id: int, status: str, ended_utc: str | None) -> None:
        con = sqlite3.connect(str(path))
        con.execute("CREATE TABLE runs (run_id INTEGER PRIMARY KEY, status TEXT, ended_utc TEXT)")
        con.execute("CREATE TABLE attempts (attempt_id INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO runs VALUES (?, ?, ?)", (run_id, status, ended_utc))
        con.commit()
        con.close()

    def test_recovers_missing_data_report_for_closed_run_once(self):
        self._recover(83, cn.EXIT_OK)

    def test_run82_and_run83_pause_exit_code_still_recovers(self):
        # the real command exits 4 for a BUDGET_EXHAUSTED run although the report was written
        for run_id in (82, 83):
            self._recover(run_id, cn.EXIT_PAUSE)

    def test_no_written_report_stops_the_runner(self):
        self._recover(83, cn.EXIT_STOP, write_report=False, expect="STOP", expect_calls=["collect", "data-report"])

    def test_existing_valid_report_is_reused_and_invalid_is_rejected(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(cn, "DATA_REPORTS", Path(td)):
            p = Path(td) / "phase_D_A_run000007.json"
            p.write_text(json.dumps({"run_id": 7, "authorization_id": "A", "phase": "D",
                                     "outcome": {"run_status": "FINISHED"}}), encoding="utf-8")
            runner = cn.Runner.__new__(cn.Runner)
            runner.child = lambda *a: self.fail("a valid report must not be regenerated")
            self.assertTrue(runner.ensure_report("D", "A", 7))
            self.assertFalse(runner.report_valid("D", "A", 8))
            p.write_text("{truncated", encoding="utf-8")
            self.assertFalse(runner.report_valid("D", "A", 7))

    def _recover(self, run_id, data_report_rc, write_report=True, expect="NEXT",
                 expect_calls=("collect", "data-report", "collect")):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cp = root / "gw.sqlite"
            self._make_cp(cp, run_id, "BUDGET_EXHAUSTED", "2026-12-04T18:16:25Z")
            runner = cn.Runner.__new__(cn.Runner)
            runner.cp = cp
            runner.q = {"phase": "D", "bytes_per_response": 100, "sidecar_bytes": 10, "reserve_gib": 1,
                        "verify_every_invocations": 10, "per_invocation_max": 200}
            runner.progress = {"authorizations": {}}
            runner.auth_state = {}
            runner.requests_this_session = 0
            runner.invocations = 0
            runner.blocker = None
            runner.other_collectors = lambda: []
            runner.log = lambda msg: None
            runner.write_progress = lambda state="RUNNING": {}
            runner.banner = lambda doc: None
            runner.verify = lambda: True
            runner.ledger_total = lambda: 100
            runner.record = lambda aid: {"authorization_id": aid, "status": "ACTIVE", "max_requests": 21200,
                                         "per_run_limit": 200, "scope": {"manifest": {}, "scope_id": "s1"}}
            runner.usage = lambda rec: {"used": 100, "cap": 21200, "remaining": 21100}
            runner.last_report = lambda rec: {"run_id": 84, "scope_id": "s1",
                                              "outcome": {"run_status": "COMPLETE", "class": "PAUSE"},
                                              "windows": {"status_counts": {}},
                                              "observations": {"verified_in_scope": 10}}

            calls = []
            reports = root / "reports"
            reports.mkdir()

            def fake_child(args, label):
                calls.append((args, label))
                if args[0] == "collect" and len([c for c in calls if c[0][0] == "collect"]) == 1:
                    return cn.EXIT_REFUSED, f"run {run_id} of M3-D-NAT-18-MADHYA-PRADESH has no data report"
                if args[0] == "data-report":
                    rid = int(args[args.index("--run-id") + 1])
                    aid = args[args.index("--authorization-id") + 1]
                    if write_report:
                        (reports / f"phase_D_{aid}_run{rid:06d}.json").write_text(json.dumps(
                            {"run_id": rid, "authorization_id": aid, "phase": "D",
                             "outcome": {"run_status": "BUDGET_EXHAUSTED", "class": "PAUSE"}}), encoding="utf-8")
                    return data_report_rc, "report"
                return cn.EXIT_OK, "done"

            runner.child = fake_child
            entry = {"authorization_id": "M3-D-NAT-18-MADHYA-PRADESH", "state": "Madhya Pradesh",
                     "phase": "D", "preflight_approval": "PREFLIGHT-1"}
            with mock.patch.object(cn, "DATA_REPORTS", reports), \
                 mock.patch.object(cn.gate, "validate_record", return_value=[]), \
                 mock.patch.object(cn.gate, "record_sha256", return_value=None):
                res = runner.run_authorization(entry)
            self.assertEqual(res, expect, f"blocker={runner.blocker!r} calls={calls!r}")
            self.assertEqual([c[0][0] for c in calls], list(expect_calls))

    def test_refuses_auto_report_if_run_still_running(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cp = root / "gw.sqlite"
            self._make_cp(cp, 83, "RUNNING", None)
            runner = cn.Runner.__new__(cn.Runner)
            runner.cp = cp
            self.assertFalse(runner._run_closed_for_report(83))


if __name__ == "__main__":
    unittest.main()
