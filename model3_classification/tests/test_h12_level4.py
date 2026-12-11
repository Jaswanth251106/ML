"""Level 4 tests: oversampling only inside fit, ordinal decomposition, selection rule, unseal guard, binary scoring.
Needs scikit-learn (run with .venv_ml); skipped otherwise. Synthetic data only; no network."""
from __future__ import annotations

import importlib.util
import unittest
from unittest import mock

HAS_SKLEARN = importlib.util.find_spec("sklearn") is not None

if HAS_SKLEARN:
    import numpy as np
    from sklearn.base import BaseEstimator, ClassifierMixin

    from model3_classification.src import h12_level4 as L4

    class Spy(BaseEstimator, ClassifierMixin):
        """Records the labels it is fitted on and the number of rows it predicts."""
        fitted, predicted = [], []

        def fit(self, X, y):
            Spy.fitted.append(list(y))
            self.classes_ = np.unique(y)
            return self

        def predict(self, X):
            Spy.predicted.append(len(X))
            return np.array([self.classes_[0]] * len(X))

        def predict_proba(self, X):
            Spy.predicted.append(len(X))
            p = np.zeros((len(X), len(self.classes_)))
            p[:, 0] = 1
            return p


@unittest.skipUnless(HAS_SKLEARN, "scikit-learn not installed (run with .venv_ml)")
class OversamplingTests(unittest.TestCase):
    def test_resamples_only_fit_rows_and_never_prediction_rows(self):
        Spy.fitted, Spy.predicted = [], []
        X = np.arange(12).reshape(6, 2).astype(float)
        y = np.array(["Safe"] * 4 + ["Critical"] * 2)
        m = L4.RandomOverSampleClassifier(Spy()).fit(X, y)
        self.assertEqual(sorted(Counter_(Spy.fitted[0]).items()), [("Critical", 4), ("Safe", 4)])
        self.assertEqual((m.n_fit_rows_, m.n_resampled_rows_), (6, 8))
        m.predict(X[:3])
        self.assertEqual(Spy.predicted, [3])                               # validation rows not resampled

    def test_inside_search_validation_folds_are_not_resampled(self):
        """In a CV search the wrapper is fitted on training folds only; scoring sees the original fold sizes."""
        from sklearn.model_selection import cross_val_predict
        Spy.fitted, Spy.predicted = [], []
        X = np.random.RandomState(0).randn(30, 2)
        y = np.array(["Safe"] * 24 + ["Critical"] * 6)
        cv = [([i for i in range(30) if not a <= i < a + 10], list(range(a, a + 10))) for a in (0, 10, 20)]
        cross_val_predict(L4.RandomOverSampleClassifier(Spy()), X, y, cv=cv)
        self.assertEqual(Spy.predicted, [10, 10, 10])
        self.assertTrue(all(len(f) > 20 - 1 for f in Spy.fitted))          # training folds grew by oversampling


def Counter_(xs):
    from collections import Counter
    return Counter(xs)


@unittest.skipUnless(HAS_SKLEARN, "scikit-learn not installed (run with .venv_ml)")
class OrdinalTests(unittest.TestCase):
    def test_probabilities_sum_to_one_and_follow_order(self):
        from sklearn.linear_model import LogisticRegression
        rs = np.random.RandomState(1)
        x = np.repeat(np.arange(4), 30).astype(float)
        X = np.column_stack([x + rs.randn(120) * 0.1])
        y = np.array([L4.CLASSES[int(v)] for v in x])
        m = L4.OrdinalClassifier(LogisticRegression()).fit(X, y)
        p = m.predict_proba(X)
        self.assertTrue(np.allclose(p.sum(1), 1.0))
        self.assertTrue((p >= 0).all())
        self.assertEqual(list(m.predict(np.array([[0.0], [3.0]]))), ["Safe", "Over-Exploited"])

    def test_constant_threshold_when_a_class_is_absent(self):
        from sklearn.linear_model import LogisticRegression
        X = np.array([[0.0], [0.1], [3.0], [3.1]])
        y = np.array(["Safe", "Safe", "Over-Exploited", "Over-Exploited"])
        m = L4.OrdinalClassifier(LogisticRegression()).fit(X, y)
        self.assertEqual(len(m.models_), 3)
        self.assertTrue(np.allclose(m.predict_proba(X).sum(1), 1.0))

    def test_build_prefixes_grids_for_wrappers(self):
        est, grid = L4.build("hist_gradient_boosting", "oversample", "ordinal")
        self.assertIsInstance(est, L4.RandomOverSampleClassifier)
        self.assertTrue(all(k.startswith("estimator__estimator__clf__") for k in grid))
        est.set_params(**{k: v[0] for k, v in grid.items()})               # every grid key is a real parameter
        est, grid = L4.build("random_forest", "balanced", "nominal")
        self.assertEqual(est.named_steps["clf"].class_weight, "balanced")
        self.assertTrue(all(len(v) for v in grid.values()))


@unittest.skipUnless(HAS_SKLEARN, "scikit-learn not installed (run with .venv_ml)")
class SelectionRuleTests(unittest.TestCase):
    def _res(self, f1s, crit_tp, ba=0.5):
        cm = [[0] * 4 for _ in range(4)]
        cm[2][2] = crit_tp
        return {"folds": [{"scores": {"macro_f1": v, "balanced_accuracy": ba}} for v in f1s], "confusion_summed": cm}

    def _base(self, pers):
        return {"nominal": {"persistence": {"folds": [{"scores": {"macro_f1": pers}}] * 5}}}

    def test_rule_requires_gain_and_critical_and_picks_best(self):
        cands = {L4.cand_id(*c): self._res([0.30] * 5, 0) for c in L4.candidates()}
        cands["random_forest|none|nominal"] = self._res([0.40] * 5, 1)            # eligible
        cands["hist_gradient_boosting|balanced|nominal"] = self._res([0.50] * 5, 0)  # best but no Critical
        cands["random_forest|balanced|ordinal"] = self._res([0.24] * 5, 3)        # Critical but gain < 0.05
        out = L4.apply_rule("X", self._base(0.20), cands)
        self.assertEqual(out["chosen"], "random_forest|none|nominal")
        t = {r["candidate"]: r for r in out["candidates"]}
        self.assertFalse(t["hist_gradient_boosting|balanced|nominal"]["eligible"])
        self.assertFalse(t["random_forest|balanced|ordinal"]["eligible"])

    def test_no_model_when_none_eligible(self):
        cands = {L4.cand_id(*c): self._res([0.22] * 5, 2) for c in L4.candidates()}
        self.assertEqual(L4.apply_rule("X", self._base(0.20), cands)["chosen"], "NO_MODEL_SELECTED")

    def test_tie_break_balanced_accuracy_then_fixed_order(self):
        cands = {L4.cand_id(*c): self._res([0.40] * 5, 1, ba=0.5) for c in L4.candidates()}
        out = L4.apply_rule("X", self._base(0.20), cands)
        self.assertEqual(out["chosen"], "hist_gradient_boosting|balanced|nominal")
        cands["random_forest|oversample|ordinal"] = self._res([0.40] * 5, 1, ba=0.6)
        self.assertEqual(L4.apply_rule("X", self._base(0.20), cands)["chosen"], "random_forest|oversample|ordinal")

    def test_missing_candidate_refuses_selection(self):
        with self.assertRaises(RuntimeError):
            L4.apply_rule("X", self._base(0.2), {})


@unittest.skipUnless(HAS_SKLEARN, "scikit-learn not installed (run with .venv_ml)")
class UnsealGuardTests(unittest.TestCase):
    def test_refused_when_not_committed_or_already_scored(self):
        class R:
            def __init__(self, rc): self.returncode, self.stdout = rc, ""
        with mock.patch.object(L4, "_git", side_effect=lambda *a: R(1)):
            p = L4.unseal_problems()
            self.assertTrue(any("not committed" in x for x in p))
        with mock.patch.object(L4, "_git", side_effect=lambda *a: R(0)), \
                mock.patch.object(L4.MARKER.__class__, "exists", return_value=True):
            self.assertTrue(any("already scored" in x for x in L4.unseal_problems()))

    def test_cmd_test_reads_nothing_when_refused(self):
        with mock.patch.object(L4, "unseal_problems", return_value=["x"]), \
                mock.patch.object(L4, "read_sealed_rows") as rd:
            with self.assertRaises(PermissionError):
                L4.cmd_test(log=lambda *a: None)
            rd.assert_not_called()

    def test_cv_and_baselines_refuse_sealed_rows(self):
        from model3_classification.src import h12_level3 as L3
        rows = [{"target_year": "2025", "state": "Odisha", L3.TARGET: "Safe", L3.PRIOR: "", L3.GROUP: "1"}]
        with self.assertRaises(L3.SealedTestViolation):
            L4.baselines_cv(rows)
        with self.assertRaises(L3.SealedTestViolation):
            L4.nested_cv(rows, [], "random_forest", "balanced", "nominal")


@unittest.skipUnless(HAS_SKLEARN, "scikit-learn not installed (run with .venv_ml)")
class BinaryScoreTests(unittest.TestCase):
    def test_binary_mapping_and_scores(self):
        self.assertEqual(L4.to_binary(["Safe", "Critical", "Over-Exploited", "Semi-Critical"]),
                         ["Safe", "Stressed", "Stressed", "Stressed"])
        sc, cm = L4.score(["Safe", "Safe", "Stressed", "Stressed"], ["Safe", "Stressed", "Stressed", "Stressed"],
                          "binary")
        self.assertEqual(cm, [[1, 1], [0, 2]])
        self.assertAlmostEqual(sc["balanced_accuracy"], 0.75)
        self.assertAlmostEqual(sc["recall|Stressed"], 1.0)


if __name__ == "__main__":
    unittest.main()
