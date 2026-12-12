"""Level 1 regression tests for the four Step 3 defects, the backup tool and the run 477 guard.

Synthetic fixtures in temporary directories only: no production database, export or network is touched.

    .venv\\Scripts\\python.exe -B -m unittest offline_followup.tests.test_level1_regressions -v
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from offline_followup import level1_gwl_robust_station_qa as rq
from offline_followup import step3_env_qa_v2 as v2
from offline_followup import step3_v3_corrections as v3
from offline_followup import step4_h12_dataset as s4
from tools import level1_abandon_run_477 as ab
from tools import level1_backup_checkpoints as bk
from tools import level1_verify_rainfall_export as vx

GWL_HEADER = ["state", "district_source", "district_canonical", "agency", "station_code", "station_name", "latitude",
              "longitude", "data_time", "data_value", "unit", "datatype_code", "description", "acquisition_mode",
              "source_dataset", "source_checkpoint", "source_window_id", "verification_status",
              "reconciliation_status", "quality_flags"]
RF_HEADER = ["state", "agency", "acquisition_mode", "station_code", "rain_day", "period_start_exclusive",
             "period_end_inclusive", "daily_mm", "aggregation_tier", "primary_eligible", "regime", "verified_zero",
             "n_readings", "reading_times", "identical_copies_total", "latitude", "longitude", "source_refs"]


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aquaviz_level1_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ------------------------------------------------------------------------------------------------- defect 1
class Defect1ElevationAndRobustStationChecks(TempDirCase):
    def test_plateau_elevation_above_500m_is_valid_not_an_outlier(self):
        for code in ("MS4", "MSL"):
            self.assertEqual(rq.physical_status(650.0, code), "OK")
            _, kept, reason = v2.validate_elevation_value(1200.0, code)
            self.assertEqual((kept, reason), (1200.0, ""))
        self.assertEqual(rq.physical_status(7000.0, "MS4"), "PHYSICALLY_INVALID_ELEVATION_EXTREME_GT_6000M")

    def test_depth_rule_never_applies_to_elevation(self):
        self.assertEqual(v3.depth_reading(650.0, "MS4"), ("NOT_A_PRIMARY_DEPTH_CODE", None))
        self.assertEqual(rq.physical_status(650.0, "GGZ"), "PHYSICALLY_INVALID_DEPTH_GT_500M")
        self.assertEqual(rq.physical_status(-12.5, "GGZ"), "OK")

    def test_robust_check_adapts_to_each_station(self):
        plateau = [640.0 + (i % 7) * 0.8 for i in range(40)] + [2100.0]          # one spike at a high station
        low = [12.0 + (i % 5) * 0.6 for i in range(40)] + [95.0]                 # one spike at a shallow station
        sp, sl = rq.robust_summary(plateau), rq.robust_summary(low)
        self.assertEqual((sp["status"], sp["flag_high"], sp["flag_low"]), ("ASSESSED", 1, 0))
        self.assertEqual((sl["status"], sl["flag_high"], sl["flag_low"]), ("ASSESSED", 1, 0))
        self.assertEqual(rq.flag_reading(643.2, sp), "OK")                         # > 500 m, normal here
        self.assertEqual(rq.flag_reading(2100.0, sp), "ROBUST_OUTLIER_HIGH")
        self.assertEqual(rq.flag_reading(-60.0, sl), "ROBUST_OUTLIER_LOW")

    def test_short_or_flat_series(self):
        self.assertEqual(rq.robust_summary([5.0] * 9)["status"], "INSUFFICIENT_HISTORY")
        flat = rq.robust_summary([5.0] * 30 + [5.4])
        self.assertEqual(flat["scale_used"], rq.FLOOR_M)                           # MAD 0 -> floor, no false flag
        self.assertEqual(flat["flag_high"] + flat["flag_low"], 0)

    def test_stream_excludes_quality_flagged_and_invalid_rows(self):
        p = self.tmp / "madhya_pradesh_2023.csv.gz"
        rows = []
        for i in range(12):
            rows.append({"state": "Madhya Pradesh", "agency": "CGWB", "acquisition_mode": "Telemetric",
                         "station_code": "S1", "datatype_code": "MS4", "data_value": str(700.0 + i * 0.1),
                         "quality_flags": ""})
        rows.append(dict(rows[0], data_value="99999", quality_flags="CONFLICT_FLAGGED"))
        rows.append(dict(rows[0], data_value="-999.0"))
        with gzip.open(p, "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=GWL_HEADER, restval="")
            w.writeheader()
            w.writerows(rows)
        series, phys = rq.stream_state([p])
        key = ("Madhya Pradesh", "CGWB", "Telemetric", "MS4", "S1")
        self.assertEqual(len(series[key]), 12)
        self.assertEqual(phys[key + ("EXCLUDED_QUALITY_FLAGGED",)], 1)
        self.assertEqual(phys[key + ("PHYSICALLY_INVALID_ELEVATION_SENTINEL_OR_NONFINITE",)], 1)


# ------------------------------------------------------------------------------------------------- defect 2
class Defect2RainfallDuplicateConflicts(TempDirCase):
    def _write(self, rows):
        rel = "rf/state=Madhya_Pradesh/year=2021/mps_daily_Madhya_Pradesh_2021.csv.gz"
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=RF_HEADER)
            w.writeheader()
            w.writerows(rows)
        return s4.Inputs(root=self.tmp, mps_v3="rf", pilot_states=("Madhya Pradesh",))

    @staticmethod
    def _row(day: str, mm: float, code="R1"):
        d = date.fromisoformat(day)
        return {"state": "Madhya Pradesh", "agency": "Madhya Pradesh SW", "acquisition_mode": "Manual",
                "station_code": code, "rain_day": day, "period_start_exclusive": f"{d - timedelta(days=1)}T08:30:00",
                "period_end_inclusive": f"{day}T08:30:00", "daily_mm": mm, "aggregation_tier": "A",
                "primary_eligible": True, "regime": "SINGLE_DAILY_REPORT", "verified_zero": mm == 0.0,
                "n_readings": 1, "reading_times": "08:30", "identical_copies_total": 1, "latitude": "23.0",
                "longitude": "76.0", "source_refs": "rainfall/x#1"}

    def test_conflicting_duplicate_keeps_both_values_and_uses_neither(self):
        inp = self._write([self._row("2021-07-01", 12.0), self._row("2021-07-02", 3.0),
                           self._row("2021-07-01", 44.6)])
        with self.assertRaises(s4.RainfallDuplicateConflict) as cm:
            s4.stream_rain(inp, collect_values=True)
        msg = str(cm.exception)
        self.assertIn("1 with conflicting values", msg)
        self.assertIn("'12.0'", msg)
        self.assertIn("'44.6'", msg)

    def test_identical_duplicate_is_also_refused_not_silently_collapsed(self):
        inp = self._write([self._row("2021-07-01", 5.0), self._row("2021-07-01", 5.0)])
        with self.assertRaises(s4.RainfallDuplicateConflict) as cm:
            s4.stream_rain(inp)
        self.assertIn("0 with conflicting values", str(cm.exception))

    def test_unique_days_pass_with_explicit_zero_kept(self):
        inp = self._write([self._row("2021-07-01", 0.0), self._row("2021-07-02", 3.0)])
        rs = s4.stream_rain(inp, collect_values=True)
        self.assertEqual(rs["checks"]["DUPLICATE_STATION_RAIN_DAY"], 0)
        self.assertEqual(rs["checks"]["explicit_verified_zero_tier_A_days"], 1)

    def test_v3_dual_morning_conflict_chooses_no_value(self):
        conflict = v3.classify_rain_day("2021-07-01", [("2021-07-01T08:00:00", 4.0), ("2021-07-01T08:30:00", 9.0)],
                                        False)
        self.assertEqual(conflict, ("EXCLUDED_CONFLICTING_DUAL_DAILY_REPORT", "DUAL_MORNING_REPORT", None))
        same = v3.classify_rain_day("2021-07-01", [("2021-07-01T08:00:00", 4.0), ("2021-07-01T08:30:00", 4.0)], False)
        self.assertEqual(same, ("ACCEPTED_TIER_A", "DUPLICATE_DAILY_REPORT_COLLAPSED", 4.0))


# ------------------------------------------------------------------------------------------------- defect 3
class Defect3LeapYearDenominator(unittest.TestCase):
    def test_h12_window_lengths(self):
        self.assertEqual(v3.h12_window(2025), (date(2023, 4, 1), date(2024, 3, 31)))
        self.assertEqual({t: s4.window_days(t) for t in (2022, 2023, 2024, 2025)},
                         {2022: 365, 2023: 365, 2024: 365, 2025: 366})

    def test_2025_thresholds_use_366_days(self):
        self.assertEqual([s4.coverage_days(366, f) for f in (0.80, 0.90, 0.95)], [293, 330, 348])
        self.assertEqual([s4.coverage_days(365, f) for f in (0.80, 0.90, 0.95)], [292, 329, 347])

    def test_rain_features_2025_completeness_denominator_is_366(self):
        start = date(2023, 4, 1)
        days330 = [(start + timedelta(days=i), 1.0) for i in range(330)]
        days329 = days330[:329]
        f = s4.rain_station_features(days330, 2025)
        self.assertIsNotNone(f)
        self.assertAlmostEqual(f["completeness"], 330 / 366)
        self.assertIsNone(s4.rain_station_features(days329, 2025))       # 329 passes for 365 days, not for 366
        self.assertIsNotNone(s4.rain_station_features(days329, 2023))

    def test_feb_29_inside_the_2025_window(self):
        s, e = v3.h12_window(2025)
        self.assertTrue(s <= date(2024, 2, 29) <= e)


# ------------------------------------------------------------------------------------------------- defect 4
class Defect4RainfallExportIntegrity(TempDirCase):
    def _export(self, rows_per_file=(3, 2)):
        exp = self.tmp / "partitions"
        files = []
        for yr, n in zip(("2021", "2022"), rows_per_file):
            rel = f"state=Rajasthan/year={yr}/rainfall_Rajasthan_{yr}.jsonl.gz"
            p = exp / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(p, "wt", encoding="utf-8") as g:
                for i in range(n):
                    g.write(json.dumps({"i": i}) + "\n")
            raw = p.read_bytes()
            files.append({"path": rel, "state": "Rajasthan", "year": yr, "rows": n, "bytes": len(raw),
                          "sha256": hashlib.sha256(raw).hexdigest(), "gzip_verified": True})
        (exp / "export_manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
        return exp, files

    def test_complete_export_passes(self):
        exp, _ = self._export()
        self.assertTrue(vx.verify_state(exp, "Rajasthan", 5)["ok"])

    def test_truncated_file_is_detected(self):
        exp, files = self._export()
        p = exp / files[0]["path"]
        p.write_bytes(p.read_bytes()[:-12])                               # cut off like the 09:52 export
        res = vx.verify_state(exp, "Rajasthan", 5)
        self.assertFalse(res["ok"])
        self.assertTrue(any("sha256" in x or "incomplete" in x for x in res["problems"]))

    def test_row_total_must_equal_checkpoint(self):
        exp, _ = self._export()
        res = vx.verify_state(exp, "Rajasthan", 6)
        self.assertFalse(res["ok"])
        self.assertTrue(any("checkpoint" in x for x in res["problems"]))

    def test_leftover_part_file_is_detected(self):
        exp, files = self._export()
        (exp / (files[0]["path"] + ".part")).write_bytes(b"")
        self.assertFalse(vx.verify_state(exp, "Rajasthan", 5)["ok"])

    def test_checkpoint_rows_by_state_reads_complete_windows_only(self):
        db = self.tmp / "rainfall.sqlite"
        con = sqlite3.connect(db)
        con.executescript("""
            CREATE TABLE units (unit_id TEXT PRIMARY KEY, state TEXT);
            CREATE TABLE windows (window_id TEXT PRIMARY KEY, unit_id TEXT, status TEXT);
            CREATE TABLE pages (window_id TEXT, page INTEGER, records INTEGER);
            INSERT INTO units VALUES ('u1','Rajasthan');
            INSERT INTO windows VALUES ('w1','u1','COMPLETE'), ('w2','u1','REVIEW_REQUIRED');
            INSERT INTO pages VALUES ('w1',0,1000), ('w1',1,7), ('w2',0,50);""")
        con.commit()
        con.close()
        self.assertEqual(vx.checkpoint_rows_by_state(db), {"Rajasthan": 1007})


# ------------------------------------------------------------------------------------------------- Level 1 tools
class BackupToolTests(TempDirCase):
    def test_wal_only_rows_are_backed_up_and_source_is_untouched(self):
        ck = self.tmp / "ck"
        ck.mkdir()
        live = sqlite3.connect(ck / "a.sqlite")
        live.execute("PRAGMA journal_mode=WAL")
        live.execute("PRAGMA wal_autocheckpoint=0")
        live.execute("CREATE TABLE t (x)")
        live.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(300)])
        live.commit()
        snap = self.tmp / "snap"
        snap.mkdir()
        for p in ck.iterdir():                     # as left by a dead writer: main + WAL holding the rows
            shutil.copy(p, snap / p.name)
        live.close()
        clean = sqlite3.connect(snap / "b.sqlite")  # WAL-mode database closed cleanly: no -wal file
        clean.execute("PRAGMA journal_mode=WAL")
        clean.execute("CREATE TABLE u (y)")
        clean.execute("INSERT INTO u VALUES (1)")
        clean.commit()
        clean.close()
        for method in ("backup", "vacuum"):                               # online-backup API and VACUUM INTO
            with self.subTest(method=method):
                before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in snap.iterdir()
                          if not p.name.endswith("-shm")}
                out = bk.run_backup(out_root=self.tmp / f"backup_{method}", checkpoints=snap, method=method)
                after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in snap.iterdir()
                         if not p.name.endswith("-shm")}
                self.assertEqual(before, after)                           # no checkpoint, no new -wal file
                m = json.loads((out / "backup_manifest.json").read_text(encoding="utf-8"))
                self.assertTrue(m["all_integrity_ok"] and m["all_row_counts_match"] and m["all_sources_unchanged"])
                counts = {d["backup_file"]: d["table_row_counts_backup"] for d in m["databases"]}
                self.assertEqual(counts, {"a.sqlite": {"t": 300}, "b.sqlite": {"u": 1}})
                self.assertEqual(bk.verify_backup(out), [])
                (out / "checkpoints" / "a.sqlite").write_bytes(b"corrupt")
                self.assertTrue(bk.verify_backup(out))


class Run477GuardTests(unittest.TestCase):
    def test_reused_pid_is_not_treated_as_the_lock_owner(self):
        import os
        lock_time = datetime.now(timezone.utc) - timedelta(days=3650)     # this process started after the lock
        alive, why = ab.lock_owner_alive(os.getpid(), lock_time)
        self.assertFalse(alive)
        self.assertIn("reused", why)

    def test_live_owner_started_before_the_lock_blocks(self):
        import os
        alive, _ = ab.lock_owner_alive(os.getpid(), datetime.now(timezone.utc) + timedelta(days=1))
        self.assertTrue(alive)

    def test_dead_pid_is_not_an_owner(self):
        self.assertEqual(ab.lock_owner_alive(None, None), (False, "no lock file"))


if __name__ == "__main__":
    unittest.main()
