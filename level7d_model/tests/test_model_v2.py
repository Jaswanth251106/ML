"""Level 7D tests on synthetic rows only (no real data, no 2025 rows).

    .venv_ml\\Scripts\\python.exe -m unittest discover -s level7d_model/tests -t . -v
"""
from __future__ import annotations

import random
import unittest
from unittest import mock

import numpy as np

from level7d_model import model_v2 as M

C = M.CLASSES


def synth(n=240, seed=1):
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        prior = rnd.choice(list(C) + [M.MISSING])
        depth = rnd.uniform(0, 30)
        if prior != M.MISSING and rnd.random() < 0.8:
            y = prior
        else:
            y = C[min(3, int(depth // 8))]
        rows.append({"candidate_id": f"{i:04d}", "state": rnd.choice(M.MAIN_STATES), "target_year": str(2022 + i % 3),
                     "district_lgd_code": str(i % 24), M.TARGET: y, M.PRIOR: prior,
                     M.STATE: None, "gwl_manual_window_median_depth_m": f"{depth:.2f}",
                     "worldcover_cropland_share": "" if i % 5 == 0 else f"{rnd.random():.3f}"})
        rows[-1][M.STATE] = rows[-1]["state"]
    return rows


COLS = [M.PRIOR, M.STATE, "gwl_manual_window_median_depth_m", "worldcover_cropland_share"]


class TestScores(unittest.TestCase):
    def test_change_metrics(self):
        y = ["Safe", "Critical", "Safe", "Safe"]
        prior = ["Safe", "Safe", M.MISSING, "Critical"]
        pred = ["Safe", "Critical", "Safe", "Critical"]      # change rows: 2 (idx1, idx3); predicted change: idx1
        s = M.scores(y, pred, prior)
        self.assertEqual((s["change_rows_with_prior"], s["change_true"], s["change_predicted"]), (3, 2, 1))
        self.assertEqual(s["change_precision"], 1.0)
        self.assertEqual(s["change_recall"], 0.5)
        self.assertFalse(s["critical_recall_reportable"])
        self.assertEqual(s["accuracy"], 0.75)

    def test_persistence_baseline_uses_prior_else_majority(self):
        train = [{M.TARGET: "Safe", "state": "Odisha"}] * 3 + [{M.TARGET: "Critical", "state": "Odisha"}]
        test = [{M.PRIOR: "Critical", "state": "Odisha"}, {M.PRIOR: M.MISSING, "state": "Kerala"}]
        p = M.baseline_predictions(train, test)
        self.assertEqual(p["persistence"], ["Critical", "Safe"])
        self.assertEqual(p["state_majority"], ["Safe", "Safe"])


class TestTwoStage(unittest.TestCase):
    def test_predicts_prior_when_no_change_and_never_prior_when_change(self):
        rows = synth()
        X, y = M.matrix(rows, COLS), np.array([r[M.TARGET] for r in rows])
        est, _ = M.build("random_forest", "two_stage", "none", COLS, M.MAIN_STATES)
        est.fit(X, y)
        pred = est.predict(X)
        pc = est.p_change(X)
        for i, r in enumerate(rows):
            if r[M.PRIOR] in C:
                if pc[i] <= 0.5:
                    self.assertEqual(pred[i], r[M.PRIOR])
                else:
                    self.assertNotEqual(pred[i], r[M.PRIOR])
        p = est.predict_proba(X)
        self.assertTrue(np.allclose(p.sum(axis=1), 1.0))

    def test_no_prior_in_fit_rows_uses_stage2_alone(self):
        # Regression (Level 7D defect 1): with no prior in the fit rows stage 1 used to be "always CHANGE",
        # so every test row with a prior was forced away from it.
        rows = synth()
        fit = [dict(r, **{M.PRIOR: M.MISSING}) for r in rows]
        Xf, y = M.matrix(fit, COLS), np.array([r[M.TARGET] for r in fit])
        est, _ = M.build("random_forest", "two_stage", "none", COLS, M.MAIN_STATES)
        est.fit(Xf, y)
        self.assertIsNone(est.stage1_)
        X = M.matrix(rows, COLS)                       # test rows do carry priors
        np.testing.assert_array_equal(est.predict(X), est.stage2_.predict(X))
        np.testing.assert_allclose(est.predict_proba(X), est._p2(X))
        self.assertTrue(np.isnan(est.p_change(X)).all())

    def test_all_candidates_fit(self):
        rows = synth(120)
        X, y = M.matrix(rows, COLS), np.array([r[M.TARGET] for r in rows])
        for fam, fr, w in M.candidates():
            est, grid = M.build(fam, fr, w, COLS, M.MAIN_STATES)
            est.fit(X, y)
            self.assertTrue(set(map(str, est.predict(X))) <= set(C), (fam, fr, w))
            self.assertTrue(grid)
        self.assertEqual(len(M.candidates()), 12)


class TestNestedSmoke(unittest.TestCase):
    def test_nested_runs_and_refuses_2025(self):
        rows = synth(150)
        with mock.patch.object(M, "N_ITER", 2), mock.patch.object(M, "JOBS", 1):
            res = M.nested(rows, COLS, M.MAIN_STATES, "hist_gradient_boosting", "nominal", "balanced", log=lambda *_: 0)
        self.assertEqual(len(res["folds"]), M.OUTER)
        self.assertNotIn(None, res["oof_pred"])
        rows[0]["target_year"] = "2025"
        with self.assertRaises(RuntimeError):
            M.nested(rows, COLS, M.MAIN_STATES, "random_forest", "nominal", "none", log=lambda *_: 0)

    def test_load_rows_refuses_2025(self):
        with self.assertRaises(RuntimeError):
            M.load_rows((2024, 2025), M.MAIN_STATES)


class TestRule(unittest.TestCase):
    def _res(self, f1s, ba=0.5):
        return {"folds": [{"scores": {"macro_f1": v, "balanced_accuracy": ba}} for v in f1s]}

    def test_best_that_beats_persistence(self):
        base = {"persistence": self._res([0.5] * 5)}
        cands = {M.cand_id(*c): self._res([0.4] * 5) for c in M.candidates()}
        cands["random_forest|ordinal|none"] = self._res([0.6] * 5)
        cands["hist_gradient_boosting|nominal|none"] = self._res([0.55] * 5)
        s = M.apply_rule(base, cands)
        self.assertEqual(s["selected"], "random_forest|ordinal|none")

    def test_no_model_when_none_beats(self):
        base = {"persistence": self._res([0.7] * 5)}
        cands = {M.cand_id(*c): self._res([0.6] * 5) for c in M.candidates()}
        s = M.apply_rule(base, cands)
        self.assertEqual(s["selected"], "NO_MODEL_SELECTED")
        self.assertEqual(s["best_ranked"], M.cand_id(*M.candidates()[0]))   # tie -> fixed order

    def test_equal_to_persistence_does_not_beat(self):
        base = {"persistence": self._res([0.6] * 5)}
        cands = {M.cand_id(*c): self._res([0.6] * 5) for c in M.candidates()}
        self.assertEqual(M.apply_rule(base, cands)["selected"], "NO_MODEL_SELECTED")


class TestGuard(unittest.TestCase):
    def test_refuses_without_committed_rule(self):
        with mock.patch.object(M, "rule_problems", return_value=["not committed"]):
            for cmd in (M.cmd_cv, M.cmd_select, M.cmd_backtest):
                with self.assertRaises(RuntimeError):
                    cmd(log=lambda *_: 0)

    def test_backtest_refuses_when_results_exist(self):
        with mock.patch.object(M, "rule_problems", return_value=[]), \
                mock.patch.object(M.Path, "exists", return_value=True):
            with self.assertRaises(RuntimeError) as e:
                M.cmd_backtest(log=lambda *_: 0)
        self.assertIn("already run", str(e.exception))


if __name__ == "__main__":
    unittest.main()
