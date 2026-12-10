"""M8 offline tests on SYNTHETIC fixtures (level4_features/src/fixtures.py). No real data, no network, no collector
state is read or written. Run with the isolated geo environment:

    .\\.venv_geo\\Scripts\\python.exe -B -m unittest level4_features.tests.test_feature_pipeline -v

Expected values are derived by hand from the fixture definitions (see the fixtures module docstring).
"""
from __future__ import annotations

import csv
import json
import shutil
import statistics
import unittest
from datetime import date
from pathlib import Path

from level4_features.src import fixtures, pipeline
from level4_features.src.dataset_builder import split_manifest
from level4_features.src.io_utils import read_table, table_meta
from level4_features.src.source_inventory import source_status
from level4_features.src.spatial_alignment import HAVE_SHAPELY, DistrictResolver, PolygonIndex
from level4_features.src.temporal_alignment import TimeGuard, cutoff_for, history

ROOT = Path(__file__).resolve().parents[2]
CFG = json.loads((ROOT / "config" / "m8_feature_config.json").read_text(encoding="utf-8"))
BASE = ROOT / CFG["paths"]["offline_root"] / "_unittest"


def _csv(p: Path) -> list[dict]:
    with p.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@unittest.skipUnless(HAVE_SHAPELY, "run with .venv_geo (shapely + pyarrow)")
class M8OfflinePipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pipeline.reset_offline_tree(BASE)
        cls.trees = {}
        for name, verified in (("verified", True), ("default", False)):
            root = BASE / name
            cfg = fixtures.offline_config(CFG, verified)
            fixtures.build_fixture_tree(root, cfg)
            cls.trees[name] = (root, cfg, pipeline.run_build(root, cfg, mode="offline"))
        root, cfg, _ = cls.trees["verified"]
        cls.R, cls.C = root, cfg
        cls.out = root / cfg["paths"]["out_root"]
        cls.aud = root / cfg["paths"]["audit_dir"]
        cls.A = {r["row_id"]: r for r in read_table(cls.out / "training" / "strict_unit_level.parquet")}
        cls.D = {r["row_id"]: r for r in read_table(cls.out / "training" / "gwl_rainfall_variant.parquet")}
        cls.X = {r["row_id"]: r for r in read_table(cls.out / "training" / "exploratory_partial.parquet")}
        cls.summary = json.loads((cls.aud / "m8_final_summary.json").read_text(encoding="utf-8"))
        cls.spatial = {r["station_key"]: r for r in _csv(cls.aud / "spatial_mapping_report.csv")}
        cls.labels = {r["label_record_id"]: r for r in _csv(cls.aud / "label_decisions.csv")}
        cls.excl = _csv(cls.aud / "excluded_training_records.csv")

    L1 = "LGD_BLOCK:5001|2023|N-2023-1"
    L2 = "LGD_BLOCK:5001|2022|N-2022-1"
    L9 = "LGD_BLOCK:5003|2022|N-2022-3"

    # 1 valid groundwater observations -> hand-computed features (S1, cutoff 2023-03-31)
    def test_01_groundwater_features(self):
        r = self.A[self.L1]
        self.assertAlmostEqual(r["gwl_mean"], 11.5)                     # months 14, 10, 9, 13
        self.assertAlmostEqual(r["gwl_median"], 11.5)
        self.assertAlmostEqual(r["gwl_min"], 9.0)
        self.assertAlmostEqual(r["gwl_max"], 14.0)
        self.assertAlmostEqual(r["gwl_std"], statistics.stdev([14, 10, 9, 13]))
        self.assertAlmostEqual(r["gwl_premonsoon_depth"], 14.0)
        self.assertAlmostEqual(r["gwl_postmonsoon_depth"], 9.0)
        self.assertAlmostEqual(r["gwl_seasonal_change"], -5.0)
        self.assertAlmostEqual(r["gwl_change_1y"], 1.0)                 # 11.5 - 10.5
        self.assertAlmostEqual(r["gwl_recent_3m_mean"], 13.0)           # only 2023-01 in Jan-Mar 2023
        self.assertEqual(r["gwl_months_observed"], 4)
        self.assertEqual(r["gwl_missing_months"], 8)
        pts = [(2021 + 4.5 / 12, 13), (2021 + 7.5 / 12, 9), (2021 + 10.5 / 12, 8), (2022 + 0.5 / 12, 12),
               (2022 + 4.5 / 12, 14), (2022 + 7.5 / 12, 10), (2022 + 10.5 / 12, 9), (2023 + 0.5 / 12, 13)]
        slopes = [(b[1] - a[1]) / (b[0] - a[0]) for i, a in enumerate(pts) for b in pts[i + 1:]]
        self.assertAlmostEqual(r["gwl_trend_m_per_year"], statistics.median(slopes))
        self.assertEqual(self.A[self.L2]["gwl_mean"], 10.5)

    # 2 manual vs telemetry: never mixed; telemetry reduced to station-days (frequency does not weigh)
    def test_02_manual_vs_telemetry(self):
        r = self.A[self.L1]
        self.assertAlmostEqual(r["gwl_telemetric_mean"], (9 * 20 + 3 * 21) / 12)
        self.assertEqual(r["gwl_telemetric_observation_count"], 365)   # station-days, not 4x readings
        self.assertEqual(r["gwl_station_count"], 1)                     # manual S1 only
        self.assertEqual(r["gwl_telemetric_station_count"], 1)          # S2 only (S5 is on the edge)
        self.assertAlmostEqual(self.A[self.L2]["gwl_telemetric_mean"], 20.0)
        self.assertEqual(self.A[self.L2]["gwl_telemetric_observation_count"], 90)

    # 3 accumulated vs interval rainfall
    def test_03_rainfall_types(self):
        a = self.summary["partition_audit"]["rainfall/Alpha_State/2022"]
        self.assertEqual(a["excluded_day_counter_reset_inside_day"], 1)
        self.assertEqual(a["excluded_semantics:MPM|mm|unknown_interval|UNKNOWN"], 31)
        sd = {(r["station_key"], r["day"]): float(r["rain_mm"]) for r in
              _csv(self.R / self.C["paths"]["work_dir"] / "rainfall" / "station_day_Alpha_State_2022.csv")}
        self.assertEqual(sd[("CWC|R3|TST", "2022-01-01")], 6.0)       # last reading of a non-decreasing day
        self.assertEqual(sd[("CWC|R3|TST", "2022-01-03")], 4.0)
        self.assertNotIn(("CWC|R3|TST", "2022-01-02"), sd)
        r = self.A[self.L1]
        self.assertAlmostEqual(r["rain_365d_mm"], 122 * 10 + 243 * 1)  # 1463, R1 only
        self.assertAlmostEqual(r["rain_730d_mm"], 2926.0)
        self.assertAlmostEqual(r["rain_monsoon_mm"], 1220.0)
        self.assertAlmostEqual(r["rain_pre_monsoon_mm"], 92.0)
        self.assertEqual(r["rain_max_dry_spell_days_365d"], 182)
        self.assertEqual(r["rain_anomaly_status"], "EXCLUDED_BASELINE_TOO_SHORT")
        self.assertIsNone(r["rain_anomaly_pct"])

    # missing rainfall days are never zero-filled
    def test_03b_missing_rain_days_not_zero_filled(self):
        r = self.X["LGD_BLOCK:5002|2023|N-2023-2"]                      # R2: 80 % of days
        self.assertIsNone(r["rain_365d_mm"])
        self.assertAlmostEqual(r["rain_coverage_ratio"], 292 / 365)
        self.assertEqual(r["rain_365d_mm_missing"], 1)

    # 4 ET at district level only
    def test_04_et_district_level(self):
        r = self.A[self.L1]
        self.assertEqual(r["ctx_district_et_days_observed_365d"], 364)  # 2022-07-01 conflicting -> excluded
        self.assertAlmostEqual(r["ctx_district_et_365d_total"], 4.0 * 364)
        self.assertAlmostEqual(self.A[self.L9]["ctx_district_et_365d_total"], 3.0 * 365)
        et = read_table(self.out / "evapotranspiration" / "et_features.parquet")
        self.assertEqual({x["entity_level"] for x in et}, {"DISTRICT"})
        self.assertFalse([c for c in self.A[self.L1] if c.startswith("et_")])
        self.assertEqual(self.summary["partition_audit"]["evapotranspiration/Alpha_State/2022"]
                         ["excluded_district_day_conflicting_values"], 1)

    # 5 compatible / incompatible boundaries, edge and outside points
    def test_05_boundaries(self):
        self.assertEqual(self.spatial["CGWB|S1|manual"]["block_lgd_code"], "5001")
        self.assertEqual(self.spatial["CGWB|S5|telemetric"]["block_status"], "EDGE_AMBIGUOUS")
        self.assertEqual(self.spatial["CGWB|S5|telemetric"]["block_lgd_code"], "")
        self.assertEqual(self.spatial["CGWB|S6|manual"]["block_status"], "OUTSIDE_ALL")
        self.assertEqual(self.spatial["CGWB|S6|manual"]["district_membership_source"], "NONE")
        self.assertNotIn("LGD_BLOCK:5004|2023|N-2023-4", self.X)          # CANDIDATE_ONLY unit
        rs = [e for e in self.excl if e["label_record_id"] == "N-2023-4"]
        self.assertTrue(rs and all("CANDIDATE_ONLY" in e["reason"] for e in rs))
        idx = PolygonIndex([("a", fixtures_poly(0, 0, 2, 2)), ("b", fixtures_poly(1, 0, 3, 2))], "test")
        self.assertEqual(idx.classify(1.5, 1.0, 30.0)[0], "MULTIPLE_MATCH_AMBIGUOUS")
        self.assertEqual(idx.classify(0.5, 1.0, 30.0), ("INSIDE", "a", ["a"]))

    # 6 historical boundary -> provisional, exploratory only
    def test_06_historical_geometry(self):
        rid = "LGD_BLOCK:5002|2023|N-2023-2"
        self.assertNotIn(rid, self.A)
        self.assertNotIn(rid, self.D)
        self.assertIn("HISTORICAL_GEOMETRY_PROVISIONAL_2017_VINTAGE", self.X[rid]["limitations"])
        self.assertEqual(self.X[rid]["mapping_confidence"], "PROVISIONAL")
        self.assertIn("5002", self.summary["repaired_block_polygons_used"])

    # 7 missing coordinates -> district membership via certified request district, never a block
    def test_07_missing_coordinates(self):
        s3 = self.spatial["CGWB|S3|manual"]
        self.assertEqual((s3["coord_status"], s3["block_lgd_code"], s3["district_lgd_code"],
                          s3["district_membership_source"]), ("NO_COORDINATES", "", "9001", "REQUEST_DISTRICT_CROSSWALK"))
        s7 = self.spatial["CGWB|S7|manual"]
        self.assertEqual((s7["coord_status"], s7["district_lgd_code"]), ("INVALID_COORDINATES", "9002"))

    # 8 cross-state duplicate district names
    def test_08_duplicate_district_names(self):
        self.assertEqual(self.spatial["CGWB|S4|manual"]["district_lgd_code"], "9003")
        res = DistrictResolver(_csv(self.R / self.C["paths"]["india_wris_crosswalk"]),
                               _csv(self.R / self.C["paths"]["lgd_districts"]))
        self.assertEqual(res.resolve("Alpha State", "Northpur")[0], "9002")
        self.assertEqual(res.resolve("Beta State", "NORTHPUR")[0], "9003")
        self.assertEqual(res.resolve("Gamma State", "Northpur"), (None, "UNRESOLVED"))

    # 9 firka without polygon: district context only, nothing copied into unit columns
    def test_09_unit_without_polygon(self):
        rid = "UNIT:STATE[2022]|AU-CF|CENTRAL|2022|S-2022-10"
        r = self.X[rid]
        self.assertIn("NO_UNIT_GEOMETRY_DISTRICT_CONTEXT_ONLY", r["limitations"])
        self.assertIsNone(r["gwl_mean"])
        self.assertIsNone(r["rain_365d_mm"])
        self.assertAlmostEqual(r["ctx_district_gwl_mean"], 22.75)
        self.assertEqual(r["spatial_precision"], "DISTRICT_CONTEXT_ONLY")
        self.assertNotIn(rid, self.A)

    # 10 RJ-type conflict: both rows excluded, neither category chosen
    def test_10_conflict(self):
        for lr in ("S-2023-3", "N-2023-3"):
            self.assertEqual(self.labels[lr]["decision"], "EXCLUDED")
            self.assertIn("CONFLICTING_TARGET", self.labels[lr]["decision_reasons"])
        self.assertFalse([r for r in list(self.A.values()) + list(self.X.values()) if "2023-3" in r["label_record_ids_all"]])

    # 11 series sharing a name are different areas, not a conflict
    def test_11_series_sharing_names(self):
        self.assertEqual(self.labels["N-2022-3"]["decision"], "CANDIDATE")
        self.assertEqual(self.labels["S-2022-10"]["decision"], "CANDIDATE")
        self.assertNotEqual(self.labels["N-2022-3"]["geographic_unit_id"], self.labels["S-2022-10"]["geographic_unit_id"])
        self.assertEqual(self.A[self.L9]["target_class"], "Over-Exploited")

    # 12 readings after the cutoff are refused
    def test_12_after_cutoff(self):
        r = self.A[self.L1]
        self.assertEqual(r["gwl_max"], 14.0)                            # the 99 m reading of 2023-04-15 is refused
        self.assertEqual(r["gwl_telemetric_max"], 21.0)                 # -500 after cutoff refused
        self.assertEqual(r["gwl_refused_after_cutoff"], 4)
        self.assertEqual(r["rain_refused_after_cutoff"], 30)               # R1 April 2023 (999 mm) refused
        g = TimeGuard(date(2023, 3, 31), date(2020, 1, 1))
        self.assertFalse(g.admit(date(2023, 4, 1)))
        self.assertTrue(g.admit(date(2023, 3, 31)))
        for t in _csv(self.aud / "temporal_alignment_report.csv"):
            self.assertLessEqual(t["feature_start_date"], t["feature_cutoff_date"])

    # 13 missing annual history: 2020 rows flagged, never strict, never back-filled
    def test_13_missing_history(self):
        h = history(cutoff_for(2020, self.C), self.C)
        self.assertFalse(h["history_sufficient"])
        self.assertEqual(h["feature_start_date"], "2020-01-01")
        rid = "LGD_BLOCK:5001|2020|N-2020-1"
        self.assertNotIn(rid, self.A)
        self.assertIn("INSUFFICIENT_HISTORY", self.X[rid]["limitations"])
        self.assertIsNone(self.X[rid]["rain_365d_mm"])
        e = [x for x in self.excl if x["label_record_id"] == "N-2020-1" and x["dataset"] == "strict_unit_level"][0]
        self.assertEqual((e["missing_temporal_history"], e["resolvable_later"]), ("YES", "NO"))

    # 14 duplicate observations
    def test_14_duplicates(self):
        a = self.summary["partition_audit"]["groundwater/Alpha_State/2022"]
        self.assertEqual(a["exact_duplicate_readings_collapsed"], 1)
        self.assertEqual(a["conflicting_time_keys_excluded"], 1)
        sd = {(r["station_key"], r["day"]): r for r in
              _csv(self.R / self.C["paths"]["work_dir"] / "groundwater" / "station_day_Alpha_State_2022.csv")}
        x = sd[("CGWB|S2|telemetric", "2022-06-10")]
        self.assertEqual((float(x["depth_bgl_m"]), int(x["n_readings"])), (20.0, 3))

    # 15 incomplete partitions block readiness
    def test_15_incomplete_partitions(self):
        bad = BASE / "incomplete" / "partitions" / "state=Alpha_State" / "year=2022"
        bad.mkdir(parents=True, exist_ok=True)
        (bad / "observations.csv").write_text("request_state,request_district\nAlpha", encoding="utf-8")
        st = source_status(BASE / "incomplete", self.C, "groundwater", partitions_dir=BASE / "incomplete" / "partitions",
                           stable_seconds=0)
        self.assertFalse(st["ready"])
        self.assertTrue(any("schema" in b for b in st["blockers"]))
        root = BASE / "incomplete"
        (root / self.C["paths"]["groundwater"]["building_dir_markers"][0]).mkdir(parents=True, exist_ok=True)
        st2 = source_status(root, self.C, "groundwater", stable_seconds=0)
        self.assertTrue(any("export in progress" in b for b in st2["blockers"]))
        self.assertTrue(any("no finalized" in b for b in st2["blockers"]))

    # 16 unverified ET unit: no numeric ET anywhere, strict-with-ET not written
    def test_16_unverified_et(self):
        root, cfg, s = self.trees["default"]
        out = root / cfg["paths"]["out_root"]
        self.assertIn("strict_unit_level", s["datasets_not_written"])
        self.assertFalse((out / "training" / "strict_unit_level.parquet").exists())
        for p in (out / "training" / "exploratory_partial.parquet", out / "evapotranspiration" / "et_features.parquet"):
            cols = set(read_table(p)[0])
            self.assertFalse([c for c in cols if "et_" in c and c.endswith(("_total", "_mean_daily_365d"))])
        self.assertEqual(s["et_numeric_features"], "EXCLUDED_UNIT_OR_QUANTITY_UNVERIFIED")
        # manual semantics UNKNOWN -> no strict groundwater -> D not written (no empty file)
        self.assertFalse((out / "training" / "gwl_rainfall_variant.parquet").exists())
        x = {r["row_id"]: r for r in read_table(out / "training" / "exploratory_partial.parquet")}
        self.assertIsNone(x[self.L1]["gwl_mean"])                        # manual UNKNOWN never used
        self.assertAlmostEqual(x[self.L1]["gwl_telemetric_mean"], 20.25)  # PROVISIONAL, exploratory only
        self.assertIn("PROVISIONAL_MEASUREMENT_SEMANTICS", x[self.L1]["limitations"])

    # 17 Saline excluded to its own list
    def test_17_saline(self):
        sal = _csv(self.aud / "saline_exclusion_records.csv")
        self.assertEqual([r["label_record_id"] for r in sal], ["S-2023-6"])
        for ds in (self.A, self.D, self.X):
            self.assertNotIn("Saline", {r["target_class"] for r in ds.values()})

    # 18 district-context features
    def test_18_district_context(self):
        r = self.A[self.L1]
        self.assertAlmostEqual(r["ctx_district_gwl_mean"], statistics.fmean([22, 20, 19.5, 21.5]))  # S1 + S3
        self.assertAlmostEqual(r["ctx_district_rain_365d_mm"], 1463.0)  # R2 (80 %) not counted
        self.assertAlmostEqual(self.A[self.L9]["ctx_district_gwl_mean"], statistics.fmean([24, 22, 21.5, 23.5]))

    # 19 split leakage
    def test_19_splits(self):
        man = json.loads((self.aud / "training_split_manifest.json").read_text(encoding="utf-8"))
        for name in ("strict_unit_level", "gwl_rainfall_variant", "exploratory_partial"):
            self.assertTrue(all(man["datasets"][name]["leakage_checks"].values()))
        ch = man["datasets"]["strict_unit_level"]["chronological"]
        self.assertEqual(ch["test"], [self.L1])
        self.assertEqual(sorted(ch["train"]), sorted([self.L2, self.L9]))
        rows = [{"row_id": f"r{i}", "assessment_year": y, "lgd_district_code": d, "geographic_unit_id": u,
                 "target_class": "Safe", "unit_series": "s"}
                for i, (y, d, u) in enumerate([(2022, "1", "U1"), (2023, "2", "U1"), (2022, "3", "U3"), (2023, "4", "U4")])]
        m = split_manifest("t", rows, {"splits": {**self.C["splits"], "spatial_folds": 3}})
        self.assertTrue(m["leakage_checks"]["no_geographic_unit_in_train_and_test"])
        self.assertEqual(self.A[self.L1]["merged_series_rows"], 2)
        meta = table_meta(self.out / "training" / "strict_unit_level.parquet")
        roles = meta["column_roles"]
        self.assertEqual(roles["target_class"], "target")
        for c in self.C["labels"]["never_predictors"]:
            self.assertNotEqual(roles.get(c), "predictor")
        self.assertEqual(roles["gwl_mean"], "predictor")
        self.assertEqual(roles["gwl_mean_missing"], "missing_indicator")
        self.assertEqual(roles["gwl_station_count"], "quality")
        self.assertTrue(meta["synthetic"])

    # 20 interrupted build and resume: same result, no duplicate partitions
    def test_20_interrupt_resume(self):
        root = BASE / "resume"
        cfg = fixtures.offline_config(CFG, True)
        fixtures.build_fixture_tree(root, cfg)
        with self.assertRaises(pipeline.InterruptedBuild):
            pipeline.run_build(root, cfg, mode="offline", fail_after=5)
        s = pipeline.run_build(root, cfg, mode="offline")
        self.assertEqual(s["partitions"]["skipped_unchanged"], 5)
        self.assertEqual(s["partitions"]["processed"], 11)
        work = root / cfg["paths"]["work_dir"]
        self.assertEqual(len(list((work / "groundwater").glob("station_day_*.csv"))), 8)
        self.assertFalse(list(work.rglob("*.part")) + list(work.rglob("_tmp_*.sqlite")))
        a = read_table(root / cfg["paths"]["out_root"] / "training" / "strict_unit_level.parquet")
        self.assertEqual(a, sorted(self.A.values(), key=lambda r: r["row_id"]))
        s2 = pipeline.run_build(root, cfg, mode="offline")                 # fully resumed: nothing reprocessed
        self.assertEqual((s2["partitions"]["processed"], s2["partitions"]["skipped_unchanged"]), (0, 16))

    def test_21_no_empty_datasets_and_labelled_synthetic(self):
        for p in (self.out / "training").glob("*.parquet"):
            self.assertGreater(len(read_table(p)), 0)
            self.assertTrue(table_meta(p)["synthetic"])
        self.assertEqual(self.summary["status"], "OFFLINE_VALIDATION_SYNTHETIC_ONLY")
        self.assertFalse(self.summary["model_trained"])


def fixtures_poly(x0, y0, x1, y1):
    from shapely.geometry import shape
    return shape(fixtures._sq(x0, y0, x1, y1))


if __name__ == "__main__":
    unittest.main()
