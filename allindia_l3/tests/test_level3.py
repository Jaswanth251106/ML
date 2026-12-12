import csv
import gzip
import tempfile
import unittest
from pathlib import Path

import numpy as np

from allindia_l3 import run


class SealTests(unittest.TestCase):
    def test_loader_drops_2025_and_guard_refuses_them(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.csv.gz"
            with gzip.open(p, "wt", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["target_year", "holdout_status", "official_category"])
                w.writerows([[2024, "DEVELOPMENT", "Safe"], [2025, "SEALED", "Critical"], [2025, "SEEN_ONCE", "Safe"]])
            rows, dropped = run.read_dev(p, "target_year")
        self.assertEqual((len(rows), dropped), (1, 2))
        for bad in ({"target_year": "2025", "holdout_status": "SEEN_ONCE"},
                    {"target_year": "2024", "holdout_status": "SEALED"},
                    {"target_year": "2024", "next_holdout_status": "SEALED"}):
            with self.assertRaises(run.SealViolation):
                run.assert_development([bad])

    def test_real_tables_hold_no_2025_row(self):
        if not (run.L2 / "TIER_A.csv.gz").is_file():
            self.skipTest("Level 2 release not on disk")
        for t in ("A", "B"):
            rows, _ = run.load_tier(t)
            self.assertTrue(rows)
            self.assertFalse([r for r in rows if r["target_year"] == "2025" or r["holdout_status"] != "DEVELOPMENT"])
        rows, _ = run.load_transitions()
        self.assertFalse([r for r in rows if int(r["next_year"]) > 2024])


class RuleTests(unittest.TestCase):
    def test_cut_and_trend(self):
        self.assertEqual([run.cut(v) for v in (70, 70.1, 90, 100, 100.1)],
                         ["Safe", "Semi-Critical", "Semi-Critical", "Critical", "Over-Exploited"])
        r = {"prior_published_category": "Semi-Critical", "prior_published_soe_pct": "85",
             "prior_soe_change_pct": "4", "prior_assessment_year": "2023", "unit_key": "U", "target_year": "2025"}
        self.assertEqual(run.soe_trend(r, {("U", 2023): 2022}, "Safe"), "Critical")      # 85 + 4/1*2 = 93
        self.assertEqual(run.soe_trend(r, {}, "Safe"), "Semi-Critical")                  # no A**: SoE as is
        r2 = {"prior_published_category": "Critical", "prior_published_soe_pct": ""}
        self.assertEqual(run.soe_trend(r2, {}, "Safe"), "Critical")                      # persistence
        self.assertEqual(run.soe_trend({"prior_published_category": "MISSING"}, {}, "Safe"), "Safe")


class MetricTests(unittest.TestCase):
    def test_change_metrics_without_prior_rows(self):
        m = run.change_metrics(["Safe"], ["Safe"], ["MISSING"], None)
        self.assertEqual((m["change_n"], m["change_true"]), (0, 0))


class ChangeModelTests(unittest.TestCase):
    def test_no_change_returns_prior_and_direction_side(self):
        import pandas as pd
        from sklearn.tree import DecisionTreeClassifier
        n = 40
        X = pd.DataFrame({run.PRIOR: ["Semi-Critical"] * n, "x": [0.0] * 20 + [1.0] * 20})
        y = np.array(["Semi-Critical"] * 20 + ["Critical"] * 20)

        class Tree(DecisionTreeClassifier):
            def fit(self, X, y, **k):
                return super().fit(X[["x"]], y)

            def predict(self, X):
                return super().predict(X[["x"]])

            def predict_proba(self, X):
                return super().predict_proba(X[["x"]])

        m = run.ChangeModel(Tree(random_state=0)).fit(X, y)
        self.assertEqual(m.dir_, "worse")
        p = m.predict(pd.DataFrame({run.PRIOR: ["Semi-Critical", "Semi-Critical", "MISSING"], "x": [0.0, 1.0, 1.0]}))
        self.assertEqual(list(p), ["Semi-Critical", "Critical", "Critical"])

    def test_direction_never_truncates_class_names(self):
        # stage 2 favours Semi-Critical (13 chars); the direction stage says "worse" -> Over-Exploited (14 chars)
        import pandas as pd
        from sklearn.dummy import DummyClassifier
        X = pd.DataFrame({run.PRIOR: ["MISSING"] * 6 + ["Critical"] * 2})
        y = np.array(["Semi-Critical"] * 6 + ["Over-Exploited"] * 2)
        m = run.ChangeModel(DummyClassifier(strategy="prior")).fit(X, y)
        self.assertEqual(list(m.predict(pd.DataFrame({run.PRIOR: ["Critical"] * 2}))), ["Over-Exploited"] * 2)

if __name__ == "__main__":
    unittest.main()
