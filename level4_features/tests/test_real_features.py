"""Tests for the real-data M8 baseline. Pure rules use hand-made values; output checks read the real build."""
import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from level4_features.real import build_real_features as b
from model3_classification.experiments import train_baseline as t

SERIES = {date(2022, 5, 10): 8.0, date(2022, 8, 10): 3.0, date(2022, 11, 10): 5.0, date(2023, 1, 10): 6.0,
          date(2023, 5, 10): 9.0, date(2023, 11, 10): 6.0, date(2024, 1, 10): 7.0}


def label(**changes):
    row = {"verified_eligibility": "VERIFIED_FOUR_CLASS", "category": "Safe", "state": "Odisha",
           "assessment_year": "2023", "district_identity_status": "IDENTITY_VERIFIED",
           "assessment_series": "x", "official_unit_type": "BLOCK"}
    row.update(changes)
    return row


class Rules(unittest.TestCase):
    def test_hand_computed_features(self):
        features, last = b.unit_features([SERIES], 2024)
        self.assertEqual(features["gwl_depth_pre_monsoon_m"], 9.0)
        self.assertEqual(features["gwl_depth_post_monsoon_m"], 6.0)
        self.assertEqual(features["gwl_recharge_fluctuation_m"], 3.0)
        self.assertEqual(features["gwl_change_1y_m"], 1.0)
        self.assertEqual(last, date(2024, 1, 10))

    def test_nothing_after_cutoff_is_used(self):
        future = dict(SERIES)
        future[date(2024, 4, 1)] = 199.0
        self.assertEqual(b.unit_features([SERIES], 2024), b.unit_features([future], 2024))

    def test_history_and_season_requirements(self):
        self.assertEqual(b.unit_features([SERIES], 2020), (None, None))
        self.assertEqual(b.unit_features([{date(2023, 5, 1): 4.0, date(2023, 8, 1): 2.0}], 2024), (None, None))

    def test_sign_range_and_duplicates(self):
        self.assertFalse(b.valid_depth(-1.0))
        self.assertFalse(b.valid_depth(201.0))
        day = date(2023, 5, 1)
        clean, conflicts = b.dedupe([("a", day, 1.0), ("a", day, 1.0), ("b", day, 1.0), ("b", day, 2.0)])
        self.assertEqual(dict(clean), {"a": {day: 1.0}})
        self.assertEqual(conflicts, 1)

    def test_label_rules(self):
        self.assertEqual(b.label_exclusion(label()), "")
        for bad in ({"verified_eligibility": "VERIFIED_SALINE", "category": "Saline"},
                    {"verified_eligibility": "QUARANTINED_SOURCE_CONFLICT"},
                    {"state": "Tamil Nadu", "official_unit_type": "FIRKA", "assessment_series": b.TN_SERIES},
                    {"assessment_year": "2020"}, {"district_identity_status": "IDENTITY_CANDIDATE"}):
            self.assertNotEqual(b.label_exclusion(label(**bad)), "", bad)


class TrainingGuards(unittest.TestCase):
    ROWS = [{"district_lgd_code": str(i % 11), "unit_key": f"u{i % 40}", "assessment_year": str(2022 + i % 3),
             "state": "AB"[i % 11 % 2], "official_category": t.CLASSES[i % 4]} for i in range(200)]

    def test_splits_have_no_leakage_and_are_reproducible(self):
        first = [(f, n, len(a), len(c)) for f, n, a, c in t.splits(self.ROWS)]
        self.assertEqual(first, [(f, n, len(a), len(c)) for f, n, a, c in t.splits(self.ROWS)])
        for family, _, train, test in t.splits(self.ROWS):
            if family == "temporal":
                self.assertLess(max(r["assessment_year"] for r in train), min(r["assessment_year"] for r in test))
            else:
                self.assertFalse({r["district_lgd_code"] for r in train} & {r["district_lgd_code"] for r in test})

    def test_metrics_by_hand(self):
        m = t.metrics(["Safe", "Safe", "Critical", "Over-Exploited"], ["Safe"] * 4)
        self.assertEqual(m["accuracy"], 0.5)
        self.assertAlmostEqual(m["balanced_accuracy"], 1 / 3)
        self.assertAlmostEqual(m["macro_f1"], (2 / 3) / 3)
        self.assertEqual(m["classes_absent_from_test"], ["Semi-Critical"])

    def test_state_majority_uses_training_labels_only(self):
        train = [{"state": "A", "official_category": "Critical"}, {"state": "B", "official_category": "Safe"},
                 {"state": "B", "official_category": "Safe"}]
        test = [{"state": "A", "official_category": "Safe"}, {"state": "C", "official_category": "Critical"}]
        self.assertEqual(t.state_majority(train, test), ["Critical", "Safe"])

    def test_training_is_held_without_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / "d.csv"
            data.write_text("x", encoding="utf-8")
            self.assertTrue(t.approval_problems(Path(folder) / "none.json", data))
            stale = Path(folder) / "a.json"
            stale.write_text(json.dumps({"approved_by": "op", "training_examples_sha256": "0",
                                         **{f: True for f in t.FLAGS}}), encoding="utf-8")
            self.assertEqual(len(t.approval_problems(stale, data)), 1)


@unittest.skipUnless((b.OUT / "training_examples.csv").is_file(), "real build not present")
class RealOutputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(b.OUT / "training_examples.csv", encoding="utf-8", newline="") as fh:
            cls.rows = list(csv.DictReader(fh))
        with open(b.PROC / "geography" / "nationwide" / "label_geography_crosswalk.csv", encoding="utf-8-sig",
                  newline="") as fh:
            cls.source = {r["record_id"]: r for r in csv.DictReader(fh) if r["cohort"] == "RECENT"}

    def test_provenance_labels_and_cutoff(self):
        self.assertEqual(len(self.rows), len({r["record_id"] for r in self.rows}))
        for r in self.rows:
            source = self.source[r["record_id"]]
            self.assertEqual(source["category"], r["official_category"])
            self.assertEqual(b.label_exclusion(source), "")
            self.assertIn(r["official_category"], t.CLASSES)
            self.assertLessEqual(r["last_observation_used"], r["feature_cutoff_date"])

    def test_tiers_and_forbidden_features(self):
        for r in self.rows:
            if r["tier"] == "A":
                self.assertEqual((r["geographic_granularity"], self.source[r["record_id"]]["geometry_status"]),
                                 ("UNIT", "GEOMETRY_CERTIFIED"))
                self.assertNotEqual(r["state"], "Tamil Nadu")
            else:
                self.assertEqual(r["geographic_granularity"], "DISTRICT")
            if r["state"] == "Tamil Nadu":
                self.assertEqual(r["unit_type"], "TALUK")
        schema = json.loads((b.OUT / "real_feature_schema.json").read_text(encoding="utf-8"))
        for column in schema["feature_columns"]:
            self.assertTrue(column.startswith("gwl_"), column)
        for column in self.rows[0]:
            self.assertNotIn("extraction", column.lower())


if __name__ == "__main__":
    unittest.main()
