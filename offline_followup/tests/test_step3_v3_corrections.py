"""Step 3 v3 corrective tests: H1 derived MS4, H2 year-aware H12 seasons, H3 rainfall daily regimes, provenance and
source immutability. Fixtures only; the real data is never written."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from offline_followup import step3_v3_corrections as v3


def _bits(t, *days):
    m = 0
    for d in days:
        m |= 1 << v3.day_index(t, date.fromisoformat(d))
    return m


class H1DerivedMs4Tests(unittest.TestCase):
    def test_allowlist_excludes_ms4_and_msl(self):
        self.assertEqual(v3.PRIMARY_GWL_ALLOWLIST, frozenset({"GGZ", "HGZ"}))
        v3.check_feature_codes({"GGZ", "HGZ"})
        for bad in ({"MS4"}, {"MSL"}, {"HGZ", "MSL"}):
            with self.assertRaises(ValueError):
                v3.check_feature_codes(bad)

    def test_ggz_and_derived_ms4_never_together(self):
        with self.assertRaisesRegex(ValueError, "derived from GGZ"):
            v3.check_feature_codes({"GGZ", "MS4"})

    def test_derived_relationship_detected(self):
        ggz = [-5.0, -7.25, -12.5, -3.1, -9.9, -10.0, -4.4, -6.6, -8.8, -11.1]
        derived = [(552.88 - g, g) for g in ggz]                  # MS4 = C - GGZ
        n, mean, std = v3.derivation_stats(derived)
        self.assertEqual(n, 10); self.assertAlmostEqual(mean, 552.88, places=6)
        self.assertEqual(v3.derivation_verdict(n, std), "DERIVED_FROM_GGZ_CONFIRMED")
        independent = [(540.0 + 0.3 * i * i, g) for i, g in enumerate(ggz)]
        n, _, std = v3.derivation_stats(independent)
        self.assertEqual(v3.derivation_verdict(n, std), "NOT_CONSTANT_REVIEW")
        self.assertEqual(v3.derivation_verdict(0, None), "NO_GGZ_PAIR_DERIVATION_UNVERIFIED")
        self.assertEqual(v3.derivation_verdict(3, 0.0), "TOO_FEW_PAIRS_INCONCLUSIVE")

    def test_datum_specific_statuses(self):
        self.assertEqual(v3.classify_gwl_code("MS4"), "DERIVED_FROM_GGZ_RESTRICTED")
        self.assertEqual(v3.classify_gwl_code("MSL"), "DATUM_UNVERIFIED_RESTRICTED")
        self.assertEqual(v3.classify_gwl_code("XYZ"), "UNKNOWN_DATATYPE_RESTRICTED")
        self.assertEqual(v3.depth_reading(-12.5, "GGZ"), ("SIGN_CONVENTION_EMPIRICAL", 12.5))
        self.assertEqual(v3.depth_reading(12.5, "GGZ"), ("SIGN_AMBIGUOUS", None))       # never abs()
        self.assertEqual(v3.depth_reading(8.0, "HGZ"), ("SIGN_CONVENTION_EMPIRICAL", 8.0))
        self.assertEqual(v3.depth_reading(0.0, "GGZ")[0], "ZERO_DEPTH_REVIEW")
        self.assertEqual(v3.depth_reading(-600.0, "GGZ")[0], "DEPTH_EXTREME_GT_500M")
        self.assertEqual(v3.depth_reading(750.0, "MS4")[0], "NOT_A_PRIMARY_DEPTH_CODE")


class H2SeasonTests(unittest.TestCase):
    def test_exact_windows_and_seasons(self):
        exp = {2022: ("2020-04-01", "2021-03-31"), 2023: ("2021-04-01", "2022-03-31"),
               2024: ("2022-04-01", "2023-03-31"), 2025: ("2023-04-01", "2024-03-31")}
        for t, (s, e) in exp.items():
            self.assertEqual(tuple(x.isoformat() for x in v3.h12_window(t)), (s, e))
        iv = v3.season_intervals(2025)
        self.assertEqual(iv["pre_monsoon_AM"], (date(2023, 4, 1), date(2023, 5, 31)))
        self.assertEqual(iv["post_monsoon_OND"], (date(2023, 10, 1), date(2023, 12, 31)))
        self.assertEqual(iv["late_window_march_recession"], (date(2024, 3, 1), date(2024, 3, 31)))
        self.assertEqual((v3.h12_window(2025)[1] - v3.h12_window(2025)[0]).days + 1, 366)   # leap 2024-02-29

    def test_boundaries_and_leap_day(self):
        self.assertIsNone(v3.day_index(2025, date(2023, 3, 31)))
        self.assertEqual(v3.day_index(2025, date(2023, 4, 1)), 0)
        self.assertEqual(v3.day_index(2025, date(2024, 3, 31)), 365)
        self.assertIsNotNone(v3.day_index(2025, date(2024, 2, 29)))
        self.assertIsNone(v3.day_index(2025, date(2024, 4, 1)))
        self.assertEqual(v3.target_years_for(date(2024, 3, 31)), [2025])
        self.assertEqual(v3.target_years_for(date(2024, 4, 1)), [])

    def test_march_of_following_year_is_not_pre_monsoon(self):
        m = _bits(2025, "2023-10-15", "2023-11-15", "2023-12-15", "2024-03-15")
        e = v3.evaluate_station_window(2025, 4, m, "Telemetric")
        self.assertFalse(e["has_pre_AM"]); self.assertTrue(e["has_march_T1"])
        self.assertFalse(e["primary_eligible_ge4_same_cycle"])
        self.assertTrue(e["v2_month_only_MAM_ge4"])          # the v2 defect, kept only for before/after accounting

    def test_pre_precedes_post_and_four_readings(self):
        m = _bits(2025, "2023-05-10", "2023-08-10", "2023-11-10", "2024-01-10")
        e = v3.evaluate_station_window(2025, 4, m, "Manual")
        self.assertTrue(e["pre_before_post"]); self.assertTrue(e["primary_eligible_ge4_same_cycle"])
        e3 = v3.evaluate_station_window(2025, 3, _bits(2025, "2023-05-10", "2023-08-10", "2023-11-10"), "Manual")
        self.assertFalse(e3["primary_eligible_ge4_same_cycle"])

    def test_two_reading_experiment_is_separate(self):
        m = _bits(2025, "2023-05-10", "2023-11-10")
        e = v3.evaluate_station_window(2025, 2, m, "Manual")
        self.assertTrue(e["experimental_manual_ge2_same_cycle"]); self.assertFalse(e["primary_eligible_ge4_same_cycle"])
        self.assertIsNone(v3.evaluate_station_window(2025, 2, m, "Telemetric")["experimental_manual_ge2_same_cycle"])

    def test_june_is_sensitivity_only(self):
        m = _bits(2025, "2023-06-20", "2023-07-20", "2023-10-20", "2023-11-20")
        e = v3.evaluate_station_window(2025, 4, m, "Manual")
        self.assertFalse(e["primary_eligible_ge4_same_cycle"]); self.assertTrue(e["sensitivity_june_pre_ge4"])


class H3RainfallTests(unittest.TestCase):
    def r(self, t, v):
        return (t, v, "rainfall/x.json.gz", 0, 1, 22.0, 77.0)

    def test_rain_day_boundary(self):
        self.assertEqual(v3.rain_day("2023-06-24T08:30:00"), "2023-06-24")
        self.assertEqual(v3.rain_day("2023-06-24T08:00:00"), "2023-06-24")
        self.assertEqual(v3.rain_day("2023-06-24T11:30:00"), "2023-06-25")
        self.assertEqual(v3.rain_day("2023-12-31T23:30:00"), "2024-01-01")

    def test_single_daily_report_and_verified_zero(self):
        self.assertEqual(v3.classify_rain_day("2023-06-24", [self.r("2023-06-24T08:00:00", 0.0)], False),
                         ("ACCEPTED_TIER_A", "SINGLE_DAILY_REPORT", 0.0))

    def test_duplicate_morning_reports_not_summed(self):
        same = [self.r("2023-06-24T08:00:00", 12.0), self.r("2023-06-24T08:30:00", 12.0)]
        self.assertEqual(v3.classify_rain_day("2023-06-24", same, False),
                         ("ACCEPTED_TIER_A", "DUPLICATE_DAILY_REPORT_COLLAPSED", 12.0))
        diff = [self.r("2023-06-24T08:00:00", 12.0), self.r("2023-06-24T08:30:00", 3.0)]
        self.assertEqual(v3.classify_rain_day("2023-06-24", diff, False)[0], "EXCLUDED_CONFLICTING_DUAL_DAILY_REPORT")

    def test_three_hour_intervals(self):
        vals = [0.0, 2.6, 12.8, 1.8, 0.0, 0.0, 0.0, 0.0]          # verifier's CWC example: 08:30 value is 0.0
        times = ["2023-06-23T11:30:00", "2023-06-23T14:30:00", "2023-06-23T17:30:00", "2023-06-23T20:30:00",
                 "2023-06-23T23:30:00", "2023-06-24T02:30:00", "2023-06-24T05:30:00", "2023-06-24T08:30:00"]
        rs = [self.r(t, v) for t, v in zip(times, vals)]
        dec, reg, val = v3.classify_rain_day("2023-06-24", rs, False)
        self.assertEqual((dec, reg), ("CANDIDATE_TIER_B", "EIGHT_THREE_HOUR_INTERVALS"))
        self.assertAlmostEqual(val, 17.2)                          # never the 0.0 morning reading
        self.assertEqual(v3.classify_rain_day("2023-06-24", rs[:-1], False)[0],
                         "EXCLUDED_INCOMPLETE_THREE_HOUR_INTERVALS")
        extra = rs + [self.r("2023-06-24T08:00:00", 9.0)]
        self.assertEqual(v3.classify_rain_day("2023-06-24", sorted(extra), False)[0],
                         "EXCLUDED_THREE_HOURLY_PLUS_EXTRA_REPORT")

    def test_morning_report_next_to_subdaily_days_is_ambiguous(self):
        self.assertEqual(v3.classify_rain_day("2023-06-24", [self.r("2023-06-24T08:30:00", 4.0)], True)[0],
                         "EXCLUDED_AMBIGUOUS_ADJACENT_SUBDAILY")

    def test_hourly_and_nonstandard_times_unsupported(self):
        hourly = [self.r(f"2023-06-23T{h:02d}:00:00", 0.1) for h in range(9, 24)] + \
                 [self.r(f"2023-06-24T{h:02d}:00:00", 0.1) for h in range(0, 9)]
        self.assertEqual(v3.classify_rain_day("2023-06-24", hourly, False)[0], "EXCLUDED_UNVERIFIED_HOURLY_REGIME")
        self.assertEqual(v3.classify_rain_day("2023-06-24", [self.r("2023-06-24T00:00:00", 1.0)], False)[0],
                         "EXCLUDED_UNVERIFIED_REPORT_TIME")
        self.assertEqual(v3.classify_rain_day("2023-06-24", [self.r("2023-06-24T08:30:00", None)], False)[0],
                         "EXCLUDED_NULL_OR_NONNUMERIC")

    def test_missing_day_is_absent_not_zero(self):
        obs = [self.r("2023-06-22T08:30:00", 0.0), self.r("2023-06-24T08:30:00", 5.0)]
        days = v3.build_daily_for_station(obs)
        self.assertEqual([d[0] for d in days], ["2023-06-22", "2023-06-24"])
        self.assertEqual(v3.coverage_threshold_days(366, 0.90), 330)


def _gz_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


class PipelineFixtureTests(unittest.TestCase):
    def test_rain_pipeline_provenance_and_immutability(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / v3.MPS_V2
            def row(st, t, v, mode="Manual", ag="Rajasthan SW"):
                return {"state": "Rajasthan", "agency": ag, "acquisition_mode": mode, "station_code": st,
                        "data_time": t, "datatype_code": "MPS", "data_value": v, "unit": "mm", "latitude": 26.0,
                        "longitude": 74.0, "raw_file": f"rainfall/Rajasthan/{st}.json.gz", "page_row": 7,
                        "identical_copies": 1}
            rows = [row("S1", "2023-06-01T08:00:00", 0.0), row("S1", "2023-06-02T08:00:00", 4.0),
                    row("S1", "2023-06-02T08:30:00", 4.0), row("S1", "2023-06-03T08:00:00", 1.0),
                    row("S1", "2023-06-03T08:30:00", 2.0), row("T1", "2023-06-01T08:00:00", 9.0, mode="Telemetric")]
            part = src / "state=Rajasthan/year=2023/rainfall_Rajasthan_2023.jsonl.gz"
            _gz_jsonl(part, rows)
            with gzip.open(src / "mps_conflict_quarantine.csv.gz", "wt") as f:
                f.write("state,agency\n")
            qsha = hashlib.sha256((src / "mps_conflict_quarantine.csv.gz").read_bytes()).hexdigest()
            (src / "export_manifest.json").write_text(json.dumps({
                "partitions": [{"path": "state=Rajasthan/year=2023/rainfall_Rajasthan_2023.jsonl.gz",
                                "sha256": hashlib.sha256(part.read_bytes()).hexdigest()}],
                "quarantine_file": {"sha256": qsha}}))
            ck = root / "data/checkpoints"; ck.mkdir(parents=True)
            db = sqlite3.connect(ck / "rainfall.sqlite"); db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0"); db.execute("CREATE TABLE t(x)"); db.execute("INSERT INTO t VALUES (1)")
            db.commit(); db.close()
            before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
            s = v3.run_rain(root)
            self.assertTrue(s["inputs_unchanged"]); self.assertTrue(s["checkpoint_db_and_wal_unchanged"])
            self.assertEqual({p: p.read_bytes() for p in src.rglob("*") if p.is_file()}, before)
            out = root / v3.RF_OUT
            days = list(csv.DictReader(gzip.open(next(out.rglob("mps_daily_*.csv.gz")), "rt", encoding="utf-8")))
            self.assertEqual([(d["rain_day"], d["daily_mm"], d["regime"]) for d in days],
                             [("2023-06-01", "0.0", "SINGLE_DAILY_REPORT"),
                              ("2023-06-02", "4.0", "DUPLICATE_DAILY_REPORT_COLLAPSED")])
            self.assertEqual(days[0]["verified_zero"], "True")
            self.assertTrue(all(d["source_refs"].startswith("rainfall/Rajasthan/S1.json.gz#7") for d in days))
            exc = list(csv.DictReader(gzip.open(out / "rainfall_daily_exclusion_manifest.csv.gz", "rt", encoding="utf-8")))
            self.assertEqual([(e["rain_day"], e["decision"], e["values"]) for e in exc],
                             [("2023-06-03", "EXCLUDED_CONFLICTING_DUAL_DAILY_REPORT", "1.0;2.0")])
            self.assertEqual(s["decisions_station_days"]["EXCLUDED_TELEMETRIC_ROWS"], 1)
            self.assertTrue(s["quarantine_v2_preserved_sha256_match"])
            with self.assertRaises(RuntimeError):                  # never overwrites a published release
                v3.run_rain(root)

    def test_gwl_pipeline_on_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / v3.GWL_PARTITIONS / "rajasthan/rajasthan_2023.csv.gz"
            p.parent.mkdir(parents=True)
            hdr = ["state", "agency", "station_code", "data_time", "data_value", "datatype_code",
                   "acquisition_mode", "latitude", "longitude"]
            rows = []
            for i, (dt, g) in enumerate([("2023-05-01", -10.0), ("2023-07-01", -6.0), ("2023-10-01", -5.0),
                                         ("2023-11-01", -6.5), ("2023-12-01", -7.0), ("2023-08-01", -4.0),
                                         ("2023-09-01", -4.5), ("2023-06-01", -9.0), ("2024-01-01", -7.5),
                                         ("2024-02-01", -8.0), ("2024-03-01", -8.5)]):
                rows.append(["Rajasthan", "RJ GW", "A1", f"{dt}T00:00:00", g, "GGZ", "Telemetric", 26, 74])
                rows.append(["Rajasthan", "RJ GW", "A1", f"{dt}T00:00:00", 300.0 - g, "MS4", "Telemetric", 26, 74])
            for dt in ("2023-10-10", "2023-11-10", "2023-12-10", "2024-03-10"):   # March T-1 only: not eligible
                rows.append(["Rajasthan", "RJ GW", "B2", f"{dt}T00:00:00", -3.0, "GGZ", "Telemetric", 26, 74])
            with gzip.open(p, "wt", newline="") as f:
                w = csv.writer(f); w.writerow(hdr); w.writerows(rows)
            before = p.read_bytes()
            s = v3.run_gwl(root)
            self.assertEqual(p.read_bytes(), before)
            self.assertEqual(s["ms4_derivation_verdict_stations"], {"DERIVED_FROM_GGZ_CONFIRMED": 1})
            elig = {r["station_code"]: r for r in csv.DictReader(gzip.open(
                root / v3.GW_OUT / "gwl_station_window_eligibility_v3.csv.gz", "rt", encoding="utf-8"))}
            self.assertEqual(elig["A1"]["primary_eligible_ge4_same_cycle"], "True")
            self.assertEqual(elig["A1"]["datatype_codes"], "GGZ")               # MS4 never enters eligibility
            self.assertEqual(elig["B2"]["primary_eligible_ge4_same_cycle"], "False")
            self.assertEqual(elig["B2"]["v2_month_only_MAM_ge4"], "True")


class SqliteIntegrityTests(unittest.TestCase):
    def test_digest_includes_wal(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "c.sqlite"
            con = sqlite3.connect(db); con.execute("PRAGMA journal_mode=WAL"); con.execute("PRAGMA wal_autocheckpoint=0")
            con.execute("CREATE TABLE t(x)"); con.commit()
            d1 = v3.sqlite_file_set_digest(db)
            con.execute("INSERT INTO t VALUES (1)"); con.commit()          # committed, lives only in the WAL
            d2 = v3.sqlite_file_set_digest(db)
            con.close()
            self.assertIsNotNone(d1["-wal"])
            self.assertEqual(d1["db"]["sha256"], d2["db"]["sha256"])        # main file alone does not change...
            self.assertNotEqual(d1["-wal"]["sha256"], d2["-wal"]["sha256"]) # ...the logical database does

    def test_module_never_opens_a_checkpoint(self):
        src = Path(v3.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sqlite3", src)


if __name__ == "__main__":
    unittest.main()
