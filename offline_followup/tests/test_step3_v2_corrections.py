"""Focused Step 3 v2 corrective tests covering all 4 defect fixes, leap years, and exporter safety."""
from __future__ import annotations

import gzip
import math
import tempfile
import unittest
from pathlib import Path

from level2_rainfall.src.rainfall_coverage import _Partitions, verify_gzip_file
from offline_followup.step3_env_qa_v2 import (
    expected_h12_days,
    validate_depth_value,
    validate_elevation_value,
)


class Step3V2DefectFixTests(unittest.TestCase):
    def test_defect1_elevation_preserves_gt_500m_amsl(self) -> None:
        # 750 m AMSL is valid elevation, NOT a depth outlier
        self.assertEqual(validate_elevation_value(750.5, "MS4"), ("NORMALIZATION_NOT_REQUIRED", 750.5, ""))
        self.assertEqual(validate_elevation_value(1200.0, "MSL"), ("NORMALIZATION_NOT_REQUIRED", 1200.0, ""))
        # Sentinels, negative, and >6000 m are flagged
        self.assertEqual(validate_elevation_value(-999.0, "MS4")[0], "SIGN_INVALID")
        self.assertEqual(validate_elevation_value(-25.0, "MSL")[0], "SIGN_AMBIGUOUS")
        self.assertEqual(validate_elevation_value(6500.0, "MS4")[0], "SIGN_INVALID")
        self.assertEqual(validate_elevation_value(float("nan"), "MS4")[0], "SIGN_INVALID")

    def test_defect2_gwl_source_specific_sign_heterogeneity(self) -> None:
        # GGZ negative -> empirical convention (not yet officially documented); GGZ positive -> SIGN_AMBIGUOUS (never blind abs)
        self.assertEqual(validate_depth_value(-12.5, "GGZ"), ("SIGN_CONVENTION_EMPIRICAL", 12.5, ""))
        self.assertEqual(validate_depth_value(12.5, "GGZ"), ("SIGN_AMBIGUOUS", None, "GGZ_POSITIVE_ANOMALY"))
        # HGZ positive -> verified; HGZ negative -> SIGN_AMBIGUOUS
        self.assertEqual(validate_depth_value(8.2, "HGZ"), ("SIGN_CONVENTION_EMPIRICAL", 8.2, ""))
        self.assertEqual(validate_depth_value(-8.2, "HGZ"), ("SIGN_AMBIGUOUS", None, "HGZ_NEGATIVE_ANOMALY"))
        # Zero depth and sentinels
        self.assertEqual(validate_depth_value(0.0, "GGZ")[0], "ZERO_DEPTH_REVIEW")
        self.assertEqual(validate_depth_value(-999.999, "GGZ")[0], "SIGN_INVALID")
        self.assertEqual(validate_depth_value(-600.0, "GGZ")[2], "DEPTH_EXTREME_GT_500M")

    def test_h12_leap_year_2025_is_366_days(self) -> None:
        self.assertEqual(expected_h12_days("2020-04-01", "2021-03-31"), 365)
        self.assertEqual(expected_h12_days("2021-04-01", "2022-03-31"), 365)
        self.assertEqual(expected_h12_days("2022-04-01", "2023-03-31"), 365)
        self.assertEqual(expected_h12_days("2023-04-01", "2024-03-31"), 366)  # includes 2024-02-29

    def test_defect4_partitions_atomic_gzip_and_truncation_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parts = _Partitions(root)
            parts.write("Madhya Pradesh", "2022", '{"a":1}\n')
            # While open, final file must NOT exist (only .part)
            final_p = root / "state=Madhya_Pradesh" / "year=2022" / "rainfall_Madhya_Pradesh_2022.jsonl.gz"
            self.assertFalse(final_p.exists())
            parts.close()
            self.assertTrue(final_p.exists())
            self.assertTrue(verify_gzip_file(final_p))

            # Truncated gzip must raise EOFError
            bad_p = root / "bad.jsonl.gz"
            bad_p.write_bytes(final_p.read_bytes()[:-10])
            with self.assertRaises(EOFError):
                verify_gzip_file(bad_p)


class Step3V2RainfallAndSeasonTests(unittest.TestCase):
    def test_coverage_thresholds_use_real_window_length(self) -> None:
        from offline_followup.step3_env_qa_v2 import coverage_threshold_days
        self.assertEqual(coverage_threshold_days(365, 0.90), 329)
        self.assertEqual(coverage_threshold_days(366, 0.90), 330)
        self.assertEqual(coverage_threshold_days(366, 0.80), 293)
        self.assertEqual(coverage_threshold_days(366, 0.95), 348)

    def test_both_premonsoon_definitions_are_kept_separate(self) -> None:
        from offline_followup.step3_env_qa_v2 import pre_post_ok, season_bits
        march_nov = season_bits("2023-03-15T00:00:00") | season_bits("2023-11-10T00:00:00")
        june_nov = season_bits("2023-06-15T00:00:00") | season_bits("2023-11-10T00:00:00")
        self.assertTrue(pre_post_ok(march_nov, "MAM"))
        self.assertFalse(pre_post_ok(march_nov, "AMJ"))
        self.assertFalse(pre_post_ok(june_nov, "MAM"))
        self.assertTrue(pre_post_ok(june_nov, "AMJ"))

    def test_identity_classification(self) -> None:
        from offline_followup.step3_env_qa_v2 import classify_groups
        r = classify_groups({"a": ["0.0"], "b": ["1.5", "1.5"], "c": ["1.5", "2.0"], "d": ["null", "0.0"]})
        self.assertEqual(r, {"a": "UNIQUE", "b": "EXACT_DUPLICATE", "c": "CONFLICT", "d": "CONFLICT"})

    def test_mps_pipeline_on_fixture(self) -> None:
        import csv, json, sqlite3
        from offline_followup import step3_env_qa_v2 as m
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data/checkpoints").mkdir(parents=True)
            raw = root / m.RF_RAW
            raw.mkdir(parents=True)
            def rec(st, t, v, mode="Manual", ag="IMD", code="MPS"):
                return {"stationCode": st, "dataTime": t, "dataValue": v, "agencyName": ag,
                        "dataAcquisitionMode": mode, "datatypeCode": code, "unit": "mm",
                        "latitude": 22.0, "longitude": 77.0}
            page1 = [rec("S1", "2023-04-01T08:30:00", 0.0), rec("S1", "2023-04-02T08:30:00", 4.5),
                     rec("S2", "2023-04-01T08:30:00", 1.0), rec("S3", "2023-04-01T08:30:00", 2.0, code="GPC")]
            page2 = [rec("S1", "2023-04-02T08:30:00", 4.5),        # exact duplicate
                     rec("S2", "2023-04-01T08:30:00", 3.0),        # conflict with page1
                     rec("S2", "2023-04-01T08:30:00", 1.0, mode="Telemetric")]   # other mode, separate identity
            for name, data in (("p1.json.gz", page1), ("p2.json.gz", page2)):
                (raw / name).write_bytes(gzip.compress(json.dumps({"data": data}).encode()))
            db = sqlite3.connect(root / m.RF_CHECKPOINT)
            db.executescript("CREATE TABLE units(unit_id, state); CREATE TABLE windows(window_id, unit_id, status);"
                             "CREATE TABLE pages(window_id, raw_path);"
                             "INSERT INTO units VALUES (1,'Madhya Pradesh');"
                             "INSERT INTO windows VALUES ('w1',1,'COMPLETE'),('w2',1,'COMPLETE');"
                             "INSERT INTO pages VALUES ('w1','p1.json.gz'),('w2','p2.json.gz');")
            db.commit(); db.close()
            before = (root / m.RF_CHECKPOINT).read_bytes()
            out, exp = root / "audit", root / "export"
            man = m.run_mps(root, out, root / "work", exp)
            self.assertEqual((root / m.RF_CHECKPOINT).read_bytes(), before)      # source untouched
            ps = man["per_state"]["Madhya Pradesh"]
            self.assertEqual(ps["raw_mps_rows"], 6)
            self.assertEqual(ps["exact_duplicate_rows_collapsed"], 1)
            self.assertEqual((ps["conflict_groups_quarantined"], ps["conflict_rows_quarantined"]), (1, 2))
            self.assertEqual(ps["accepted_identities"], 3)          # S1 d1 (zero), S1 d2, S2 telemetric
            self.assertEqual(man["rows_total"], 3)
            rows = [json.loads(l) for f in exp.rglob("*.jsonl.gz")
                    for l in gzip.decompress(f.read_bytes()).decode().splitlines()]
            self.assertIn(0.0, [r["data_value"] for r in rows])     # explicit zero kept
            self.assertNotIn(("S2", "Manual"), {(r["station_code"], r["acquisition_mode"]) for r in rows})
            self.assertEqual(max(r["identical_copies"] for r in rows), 2)
            q = list(csv.DictReader(gzip.open(exp / "mps_conflict_quarantine.csv.gz", "rt")))
            self.assertEqual(sorted(r["data_value_raw"] for r in q), ["1.0", "3.0"])
            self.assertFalse((root / "work" / "mps_work.sqlite").exists())
            self.assertFalse(list(exp.rglob("*.part")))


if __name__ == "__main__":
    unittest.main()
