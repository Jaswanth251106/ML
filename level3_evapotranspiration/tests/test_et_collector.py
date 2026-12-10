"""Focused offline tests for the Level 3 ET collector (in-process fake source; no network)."""
from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

from level3_evapotranspiration.src import et_checkpoint as ck
from level3_evapotranspiration.src import et_collector as col
from level3_evapotranspiration.src import et_contract as ec
from level3_evapotranspiration.src import et_coverage as cov
from level3_evapotranspiration.src.et_client import EtClient, HttpsTransport, LiveNotPermitted
from level3_evapotranspiration.src.et_config import ROOT
from level3_evapotranspiration.src.et_guard import GROUNDWATER_CMD_RE, EtLock, LockBusy, rainfall_state
from level3_evapotranspiration.tests.fake_et import DNF, NO_DATA, FakeEt, Sandbox

PKG = ROOT / "level3_evapotranspiration"


def run(sb: Sandbox, fake: FakeEt):
    cp = ck.Checkpoint(sb.cfg.path("checkpoint_path"))
    client = EtClient(sb.cfg, cp, fake, sb.cfg.path("raw_dir"), run_id=cp.start_run(os.getpid(), "test"),
                      sleeper=lambda s: None)
    c = col.Collector(sb.cfg, sb.queue, cp, client, sleeper=lambda s: None, stop_requested=lambda: False)
    try:
        return c.run(), cp
    except BaseException:
        cp.close()
        raise


class ContractTests(unittest.TestCase):
    def test_parsing_and_no_data_kinds(self):
        self.assertEqual(ec.classify(200, json.dumps(DNF).encode()).kind, ec.NO_DATA_ET)
        self.assertEqual(ec.classify(200, json.dumps(NO_DATA).encode()).kind, ec.EMPTY)
        self.assertEqual(ec.classify(200, b'{"statusCode":500,"message":"Data NOT Fetch","data":[{"a":1}]}').kind,
                         ec.UNKNOWN)
        self.assertEqual(ec.classify(503, b"").kind, ec.TRANSIENT)
        rows = [{"stateName": "Tamil Nadu", "stateCode": "TN", "districtName": "Chennai", "date": "2024-02-02",
                 "dataValue": 0.13}]
        c = ec.classify(200, json.dumps({"statusCode": 200, "message": "Data fetched successfully", "data": rows}).encode())
        self.assertEqual((c.kind, c.records), (ec.OK, rows))
        self.assertEqual(ec.row_problems(rows, "Tamil Nadu"), [])
        self.assertTrue(ec.row_problems([{"date": "x", "dataValue": 1}], "Tamil Nadu"))
        self.assertTrue(ec.row_problems([dict(rows[0], stateName="Odisha")], "Tamil Nadu"))

    def test_catalogue_distinguishes_et_products(self):
        rows = [{"datasetcode": "E1", "datasetdescription": "Evapo Transpiration"},
                {"datasetcode": "P1", "datasetdescription": "Potential Evapotranspiration"}]
        code, _, others = ec.select_dataset_code(rows, ["evapotranspiration"], None)
        self.assertEqual((code, [o["datasetcode"] for o in others]), ("E1", ["P1"]))
        with self.assertRaises(ec.ContractBlocked):
            ec.select_dataset_code(rows + [{"datasetcode": "E2", "datasetdescription": "EVAPOTRANSPIRATION"}],
                                   ["evapotranspiration"], None)

    def test_date_windows_and_out_of_window_rows(self):
        from datetime import date
        self.assertEqual(col.month_windows(date(2020, 1, 1), date(2021, 2, 10), 12),
                         [("2020-01-01", "2020-12-31"), ("2021-01-01", "2021-02-10")])
        self.assertEqual(len(col.month_windows(date(2020, 1, 1), date(2020, 12, 31), 1)), 12)
        rows = [{"date": "2021-01-31"}, {"date": "2021-02-01"}, {"date": "2020-05-05"}]
        self.assertEqual(ec.window_split_rows(rows, "2021-01-01", "2021-01-31"), (1, 1, 1))


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def test_end_to_end_year_policy_export_and_values(self):
        fake = FakeEt()
        outcome, cp = run(self.sb, fake)
        try:
            self.assertEqual(outcome, col.QUEUE_FINISHED)
            self.assertEqual(cp.get_meta("dataset_code"), "ET_TEST")
            self.assertEqual(json.loads(cp.get_meta("other_et_catalogue_rows"))[0]["datasetcode"], "PET_TEST")
            self.assertEqual(cp.get_meta("window_policy"), col.POLICY_YEAR)
            counts = cp.window_counts()
            # 2020 returns only the source's end+1 row (2021-01-01): COMPLETE with 0 saved; 2021 -> 365 saved
            self.assertEqual(counts[ck.COMPLETE], 4)
            w = {(r["start_date"]): r["records_saved"] for r in cp.conn.execute("SELECT * FROM windows")}
            self.assertEqual((w["2020-01-01"], w["2021-01-01"]), (0, 365))     # end+1 rows never saved
            self.assertEqual(len(fake.log), 7 + 1 + 2 * 2)                      # discovery + calibration + data
            s = cov.export(cp, self.sb.cfg, self.sb.queue, 4)
        finally:
            cp.close()
        self.assertTrue(s["complete"] is False)                                 # Odisha not in source
        self.assertEqual(s["partitions"]["rows_written"], 730)
        self.assertEqual(s["states"][0]["earliest_date"], "2021-01-01")
        self.assertEqual(s["states"][0]["latest_date"], "2021-12-31")
        part = next(self.sb.cfg.path("partitions_dir").rglob("et_Tamil_Nadu_2021.jsonl.gz"))
        lines = [json.loads(x) for x in gzip.decompress(part.read_bytes()).decode("utf-8").splitlines()]
        self.assertEqual(len(lines), 730)
        self.assertEqual(Counter((l["district_requested"], l["record"]["date"]) for l in lines).most_common(1)[0][1], 1)
        null_row = next(l for l in lines if l["record"]["date"] == "2021-06-15")
        self.assertIsNone(null_row["record"]["dataValue"])                     # null kept, never 0
        self.assertEqual(set(lines[0]["record"]), {"stateName", "stateCode", "districtName", "date", "dataValue"})
        self.assertIsNone(lines[0]["unit_reported_by_source"])                  # no unit invented
        cdir = self.sb.cfg.path("coverage_dir")
        missing = (cdir / "et_missing_data.csv").read_text(encoding="utf-8")
        self.assertIn("2020-01-01,2020-12-31,366,SOURCE_RETURNED_NO_ROW_FOR_DATE", missing)
        self.assertIn("NO_ET_PRODUCT_IN_SOURCE", (cdir / "et_district_coverage.csv").read_text(encoding="utf-8"))
        for name in ("et_four_state_coverage.csv", "et_monthly_coverage.csv", "et_yearly_coverage.csv",
                     "et_product_coverage.csv", "et_unresolved.csv"):
            self.assertTrue((cdir / name).exists(), name)

    def test_no_data_on_long_window_is_checked_month_by_month(self):
        self.sb.write_queue("2020-06-30")          # no source data before 2021
        _, cp = run(self.sb, FakeEt())
        try:
            counts = cp.window_counts()
            self.assertEqual((counts[ck.SPLIT], counts[ck.CONFIRMED_EMPTY]), (2, 12))
            kids = cp.conn.execute("SELECT * FROM windows WHERE parent_id IS NOT NULL").fetchall()
            self.assertEqual(max(col.span_days(k["start_date"], k["end_date"]) for k in kids), 31)
            self.assertEqual({k["empty_confirmations"] for k in kids}, {2})
            s = cov.export(cp, self.sb.cfg, self.sb.queue, 4)
        finally:
            cp.close()
        self.assertEqual(s["partitions"]["rows_written"], 0)
        self.assertIn("CONFIRMED_EMPTY_WINDOW", (self.sb.cfg.path("coverage_dir") / "et_missing_data.csv").read_text())

    def test_month_policy_when_year_windows_are_refused(self):
        self.sb.write_queue("2021-03-31")
        outcome, cp = run(self.sb, FakeEt(year_ok=False))
        try:
            self.assertEqual(cp.get_meta("window_policy"), col.POLICY_MONTH)
            spans = {col.span_days(w["start_date"], w["end_date"]) for w in cp.conn.execute("SELECT * FROM windows")}
            self.assertLessEqual(max(spans), 31)
            self.assertEqual(cp.scalar("SELECT SUM(records_saved) FROM windows WHERE status='COMPLETE'"), 2 * 90)
        finally:
            cp.close()

    def test_calibration_mismatch_blocks_before_collection(self):
        with self.assertRaises(col.StopRun) as ctx:
            run(self.sb, FakeEt(calibration_values_ok=False))
        self.assertEqual(ctx.exception.outcome, col.BLOCKED_CONTRACT)
        cp = ck.Checkpoint(self.sb.cfg.path("checkpoint_path"))
        try:
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM windows"), 0)
            self.assertIsNone(cp.get_meta("window_policy"))
        finally:
            cp.close()

    def test_resume_never_repeats_completed_pages(self):
        fake = FakeEt()
        fake.raise_after = 10      # 7 discovery + 1 calibration + Chennai 2020; dies sending Chennai 2021
        with self.assertRaises(KeyboardInterrupt):
            run(self.sb, fake)
        fake.raise_after = None
        outcome, cp = run(self.sb, fake)
        try:
            self.assertEqual(outcome, col.QUEUE_FINISHED)
            ok_pages = Counter((r["window_id"], r["page"]) for r in cp.conn.execute(
                "SELECT window_id, page FROM requests WHERE kind='data' AND outcome='OK'"))
            self.assertTrue(ok_pages and max(ok_pages.values()) == 1)
            self.assertEqual(cp.scalar("SELECT SUM(records_saved) FROM windows WHERE status='COMPLETE'"), 730)
            # discovery and calibration were not repeated by the second run
            self.assertEqual(sum(1 for x in fake.log if x["path"] == "/DataSet/DataSetList"), 1)
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM requests WHERE kind='calibration'"), 1)
        finally:
            cp.close()

    def test_source_failure_is_never_confirmed_empty(self):
        fake = FakeEt()
        fake.fail_windows = {("2021-01-01", "2021-12-31")}
        _, cp = run(self.sb, fake)
        try:
            rows = cp.conn.execute("SELECT * FROM windows WHERE start_date='2021-01-01'").fetchall()
            self.assertEqual({r["status"] for r in rows}, {ck.FAILED})
            self.assertEqual({r["empty_confirmations"] for r in rows}, {0})
        finally:
            cp.close()

    def test_conflicting_no_data_answers_need_review(self):
        self.sb.write_queue("2020-01-31")          # one 31-day window per unit (2020 has no data)
        fake = FakeEt()
        fake.flip_empty = {("2020-01-01", "2020-01-31")}
        _, cp = run(self.sb, fake)
        try:
            statuses = sorted(r[0] for r in cp.conn.execute("SELECT status FROM windows"))
            self.assertEqual(statuses, [ck.CONFIRMED_EMPTY, ck.REVIEW_REQUIRED])
        finally:
            cp.close()


class ProtectionTests(unittest.TestCase):
    def test_independent_checkpoint_and_code(self):
        sb = Sandbox()
        try:
            self.assertTrue(str(sb.cfg.path("checkpoint_path")).endswith("evapotranspiration.sqlite"))
        finally:
            sb.cleanup()
        real = json.loads((ROOT / "config" / "et.json").read_text(encoding="utf-8"))["storage"]
        self.assertEqual(real["checkpoint_path"], "data/checkpoints/evapotranspiration.sqlite")
        for v in real.values():
            self.assertNotRegex(str(v), r"groundwater|rainfall")
        for p in PKG.rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"^\s*(from|import)\s+level(1_groundwater|2_rainfall)", text, re.M), p)

    def test_transport_closed_until_gates_pass(self):
        with self.assertRaises(LiveNotPermitted):
            HttpsTransport(["indiawris.gov.in"], 5)("POST", "https://indiawris.gov.in/Dataset/x", None, {})

    def test_et_command_never_triggers_groundwater_handover(self):
        gw = (ROOT / "level1_groundwater" / "collect_nationwide.py").read_text(encoding="utf-8")
        self.assertIn(GROUNDWATER_CMD_RE.pattern, gw)
        self.assertIsNone(GROUNDWATER_CMD_RE.search(
            r"python.exe -B level3_evapotranspiration\collect_et.py --queue config\et_four_state_queue.json"))

    def test_rainfall_state_order_gate(self):
        sb = Sandbox()
        try:
            g = sb.cfg.guard
            self.assertEqual(rainfall_state(sb.root, g, procs=[])[0], "NOT_FINISHED")
            (sb.root / "rf.json").write_text(json.dumps({"process_status": "STOPPED_SOURCE_UNAVAILABLE"}), encoding="utf-8")
            self.assertEqual(rainfall_state(sb.root, g, procs=[])[0], "NOT_FINISHED")
            (sb.root / "rf.json").write_text(json.dumps({"process_status": "FINISHED"}), encoding="utf-8")
            self.assertEqual(rainfall_state(sb.root, g, procs=[])[0], "FINISHED")
            run_cmd = [(1, r"python.exe -B level2_rainfall\collect_rainfall.py --queue q.json")]
            self.assertEqual(rainfall_state(sb.root, g, procs=run_cmd)[0], "ACTIVE")
            status_cmd = [(1, r"python.exe -B level2_rainfall\collect_rainfall.py --queue q.json --status")]
            self.assertEqual(rainfall_state(sb.root, g, procs=status_cmd)[0], "FINISHED")
            (sb.root / "rf.lock").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
            self.assertEqual(rainfall_state(sb.root, g, procs=[])[0], "ACTIVE")
        finally:
            sb.cleanup()

    def test_single_et_writer_lock(self):
        sb = Sandbox()
        try:
            p = sb.root / "collector.lock"
            p.write_text(json.dumps({"pid": os.getppid()}), encoding="utf-8")
            with self.assertRaises(LockBusy):
                EtLock(p).acquire()
            dead = subprocess.Popen([sys.executable, "-c", "pass"])
            dead.wait()
            p.write_text(json.dumps({"pid": dead.pid}), encoding="utf-8")
            lk = EtLock(p)
            lk.acquire()
            lk.release()
            self.assertFalse(p.exists())
        finally:
            sb.cleanup()

    def test_cli_refuses_without_approval_and_sends_nothing(self):
        from level3_evapotranspiration import collect_et as cli
        q = json.loads((ROOT / "config" / "et_four_state_queue.json").read_text(encoding="utf-8"))
        # The real queue was approved by the operator on 2026-12-04, so the copy is made unapproved explicitly.
        q["live_collection_approval"] = {"approved": False}
        real_cp = ROOT / "data" / "checkpoints" / "evapotranspiration.sqlite"
        before = (real_cp.stat().st_size, real_cp.stat().st_mtime_ns) if real_cp.exists() else None
        sb = Sandbox()
        try:
            (sb.root / "q.json").write_text(json.dumps(q), encoding="utf-8")
            self.assertEqual(cli.main(["--queue", str(sb.root / "q.json")]), 2)
            after = (real_cp.stat().st_size, real_cp.stat().st_mtime_ns) if real_cp.exists() else None
            self.assertEqual(after, before)                  # never created, opened for write or changed
        finally:
            sb.cleanup()


if __name__ == "__main__":
    unittest.main()
