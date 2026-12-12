import unittest
from unittest import mock

import numpy as np
import pandas as pd

from allindia_l3 import run as L3
from allindia_l4 import run as R


class OversampleTests(unittest.TestCase):
    def test_balances_classes_and_keeps_every_row(self):
        from sklearn.dummy import DummyClassifier
        seen = {}

        class Spy(DummyClassifier):
            def fit(self, X, y, **k):
                seen["X"], seen["y"] = X, np.asarray(y)
                return super().fit(X, y)

        X = pd.DataFrame({"x": range(10)})
        y = np.array(["Safe"] * 8 + ["Critical"] * 2)
        m = R.Oversampled(Spy()).fit(X, y)
        self.assertEqual(sorted(np.unique(seen["y"], return_counts=True)[1]), [8, 8])
        self.assertEqual(set(seen["X"]["x"]), set(range(10)))
        self.assertEqual(list(m.classes_), ["Critical", "Safe"])


class CalibrationTests(unittest.TestCase):
    def test_kind_by_change_count(self):
        s = np.linspace(0, 1, 200)
        self.assertEqual(R.fit_calibrator(s, s > 0.5)[1], "isotonic")             # 99 changes
        self.assertEqual(R.fit_calibrator(s, s > 0.9)[1], "sigmoid")              # 20 changes
        f, k = R.fit_calibrator(s, np.zeros(200, bool))
        self.assertEqual((f, k), (None, "none"))
        self.assertTrue(np.isnan(R.calibrate(None, s)).all())
        self.assertAlmostEqual(R.brier([1.0, 0.0, np.nan], [1, 1, 0]), 0.5)


class SelectionRuleTests(unittest.TestCase):
    def cand(self, a, b=0.3):
        return {c: {"macro_f1": a if c == "hgb|none" else 0.1, "change_pr_auc": b} for c in R.candidates()}

    def test_tie_keeps_persistence_and_must_beat_both(self):
        base = {"persistence": 0.6, "soe_trend_rule": 0.6}
        self.assertEqual(R.select(self.cand(0.6), base)["selected"], "persistence")
        self.assertEqual(R.select(self.cand(0.61), base)["selected"], "hgb|none")
        self.assertEqual(R.select(self.cand(0.61), {"persistence": 0.6, "soe_trend_rule": 0.62})["selected"],
                         "persistence")

    def test_pr_auc_then_order_break_ties(self):
        c = {x: {"macro_f1": 0.7, "change_pr_auc": 0.2} for x in R.candidates()}
        c["hgb|oversample"]["change_pr_auc"] = 0.4
        self.assertEqual(R.select(c, {"persistence": 0, "soe_trend_rule": 0})["best_candidate"], "hgb|oversample")
        c["hgb|oversample"]["change_pr_auc"] = 0.2
        self.assertEqual(R.select(c, {"persistence": 0, "soe_trend_rule": 0})["best_candidate"], "rf|balanced")


class GuardTests(unittest.TestCase):
    def test_2025_rows_need_the_test_marker(self):
        with mock.patch.object(R, "LOGS", R.ROOT / "logs" / "__no_such_dir__"):
            with self.assertRaises(L3.SealViolation):
                R.read_2025("A")

    def test_rule_must_pin_code(self):
        with mock.patch.object(R, "code_sha", return_value="0" * 64):
            self.assertTrue(R.rule_problems())


if __name__ == "__main__":
    unittest.main()
