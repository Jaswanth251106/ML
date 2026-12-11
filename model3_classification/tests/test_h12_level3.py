"""Level 3 tests: sealed 2025 test set, approval gate, folds, baselines, pipelines (synthetic data; no network).

The sealing tests run in .venv (stdlib only). The model tests need scikit-learn and are skipped without it
(run them with .venv_ml)."""
from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from model3_classification.src import h12_level3 as L3

HAS_SKLEARN = importlib.util.find_spec("sklearn") is not None
FEATS = ["gwl_manual_n_stations", "gwl_manual_pre_monsoon_depth_m", "rf_mean_daily_mm"]
HEADER = ["candidate_id", "state", "target_year", "block_lgd", "district_lgd_code", "official_category",
          "baseline_persistence_prior_category", "baseline_persistence_prior_year",
          "fit_eligible_when_heldout_2025", *FEATS]


def synth_rows(n_per_district=4, districts=12, sealed=6):
    rows, i = [], 0
    classes = L3.CLASSES
    for d in range(districts):
        st = L3.STATES[d % 3]
        for k in range(n_per_district):
            cat = classes[(d + k) % 4]
            depth = {"Safe": 5, "Semi-Critical": 9, "Critical": 13, "Over-Exploited": 20}[cat] + (k % 3) * 0.5
            rows.append([f"B{i}|{2022 + k % 3}|r", st, str(2022 + k % 3), f"B{i}", f"D{d}", cat, "", "",
                         str(k % 3 < 2),
                         str(1 + k % 2), "" if k == 3 else f"{depth:.2f}", f"{2 + d % 3:.2f}"])
            i += 1
    for s in range(sealed):                    # sealed rows: poisoned label and non-numeric features
        rows.append([f"S{s}|2025|r", "Rajasthan", "2025", f"S{s}", "DSEALED", "POISON", "Safe", "2023",
                     "False", "x", "x", "x"])
    return rows


class Build:
    def __init__(self, rows=None):
        self.root = Path(tempfile.mkdtemp(prefix="l3_")).resolve()
        d = self.root / "build" / "PRIMARY"
        d.mkdir(parents=True)
        self.table = d / "t.csv.gz"
        with gzip.open(self.table, "wt", encoding="utf-8", newline="") as f:
            w = csv.writer(f); w.writerow(HEADER); w.writerows(rows if rows is not None else synth_rows())
        sha = hashlib.sha256(self.table.read_bytes()).hexdigest()
        (d / "manifest.json").write_text(json.dumps({
            "file": "t.csv.gz", "sha256": sha, "feature_columns": FEATS, "design_predictors": FEATS,
            "group_column": "district_lgd_code", "target_column": "official_category"}), encoding="utf-8")
        self.approval = self.root / "approval.json"
        self.write_approval(sha)

    def write_approval(self, sha, **over):
        a = {"approved_by": "fixture operator", "label_snapshot_approved": True, "mapping_snapshot_approved": True,
             "cutoff_approved": True, "datasets": {"PRIMARY": {"sha256": sha}}}
        a.update(over)
        self.approval.write_text(json.dumps(a), encoding="utf-8")

    def load(self):
        return L3.load_dataset("PRIMARY", self.root / "build", self.approval)

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


class SealedTestTests(unittest.TestCase):
    def setUp(self):
        self.b = Build()

    def tearDown(self):
        self.b.cleanup()

    def test_loader_discards_every_2025_row(self):
        rows, info = self.b.load()
        self.assertEqual(info["sealed_rows_discarded"], 6)
        self.assertEqual(info["dev_rows"], 48)
        self.assertFalse(any(r["target_year"] == "2025" for r in rows))
        self.assertNotIn("POISON", {r["official_category"] for r in rows})

    def test_only_target_year_of_a_sealed_record_is_accessed(self):
        """Fails if the loader reads any field (label, features, ids) of a 2025 record."""
        iy = HEADER.index("target_year")
        touched = []

        class Spy(list):
            def __getitem__(self, k):
                if self.sealed and k != iy:
                    touched.append(k)
                return list.__getitem__(self, k)

            def __iter__(self):
                if self.sealed:
                    touched.append("iter")
                return list.__iter__(self)

        real_reader = csv.reader

        def spy_reader(f, *a, **k):
            for rec in real_reader(f, *a, **k):
                s = Spy(rec)
                s.sealed = rec[iy] == "2025"
                yield s

        with mock.patch.object(L3.csv, "reader", spy_reader):
            rows, info = self.b.load()
        self.assertEqual(info["sealed_rows_discarded"], 6)
        self.assertEqual(touched, [], "a sealed 2025 record was read beyond its target_year")

    def test_training_and_evaluation_refuse_sealed_rows(self):
        rows, _ = self.b.load()
        leak = dict(rows[0], target_year="2025")
        with self.assertRaises(L3.SealedTestViolation):
            L3.assert_unsealed(rows + [leak])
        with self.assertRaises(L3.SealedTestViolation):
            L3.make_folds(rows + [leak])
        with self.assertRaises(L3.SealedTestViolation):
            L3.baseline_predictions(rows, [leak])
        with self.assertRaises(L3.SealedTestViolation):
            L3.evaluate_dataset(rows + [leak], FEATS, with_models=False)

    def test_unexpected_year_refused(self):
        b = Build(synth_rows() + [["X|2021|r", "Odisha", "2021", "X", "D1", "Safe", "", "", "False", "1", "1", "1"]])
        try:
            with self.assertRaises(ValueError):
                b.load()
        finally:
            b.cleanup()


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.b = Build()

    def tearDown(self):
        self.b.cleanup()

    def test_hash_mismatch_refused(self):
        self.b.write_approval("0" * 64)
        with self.assertRaises(L3.ApprovalError):
            self.b.load()

    def test_flag_and_approver_required(self):
        sha = hashlib.sha256(self.b.table.read_bytes()).hexdigest()
        self.b.write_approval(sha, cutoff_approved=False)
        with self.assertRaises(L3.ApprovalError):
            self.b.load()
        self.b.write_approval(sha, approved_by=" ")
        with self.assertRaises(L3.ApprovalError):
            self.b.load()

    def test_missing_approval_refused(self):
        self.b.approval.unlink()
        with self.assertRaises(L3.ApprovalError):
            self.b.load()


class FoldAndBaselineTests(unittest.TestCase):
    def setUp(self):
        self.b = Build()
        self.rows, _ = self.b.load()

    def tearDown(self):
        self.b.cleanup()

    def test_folds_partition_rows_without_district_overlap(self):
        folds = L3.make_folds(self.rows)
        self.assertEqual(len(folds), 5)
        for tr, te in folds:
            self.assertFalse({self.rows[i]["district_lgd_code"] for i in tr} &
                             {self.rows[i]["district_lgd_code"] for i in te})
        self.assertEqual(sorted(i for _, te in folds for i in te), list(range(len(self.rows))))
        self.assertEqual(folds, L3.make_folds(self.rows))                     # deterministic

    def test_baselines(self):
        train = [{"state": "Rajasthan", "official_category": "Over-Exploited",
                  "baseline_persistence_prior_category": "", "target_year": "2023"}] * 3 + \
                [{"state": "Odisha", "official_category": "Safe", "baseline_persistence_prior_category": "",
                  "target_year": "2023"}] * 2
        test = [{"state": "Odisha", "official_category": "Safe", "baseline_persistence_prior_category": "Critical",
                 "target_year": "2024"},
                {"state": "Madhya Pradesh", "official_category": "Safe", "baseline_persistence_prior_category": "",
                 "target_year": "2024"}]
        p, info = L3.baseline_predictions(train, test)
        self.assertEqual(p["majority"], ["Over-Exploited"] * 2)
        self.assertEqual(p["state_majority"], ["Safe", "Over-Exploited"])     # MP absent from train: majority
        self.assertEqual(p["persistence"], ["Critical", "Over-Exploited"])    # no prior: majority
        self.assertEqual(info["persistence_rows_without_prior_given_majority"], 1)
        self.assertEqual(info["state_majority_fallback_rows"], 1)

    def test_baseline_only_evaluation_runs_and_counts_add_up(self):
        res = L3.evaluate_dataset(self.rows, FEATS, with_models=False)
        for n in L3.BASELINES:
            self.assertEqual(sum(map(sum, res["confusion"][n])), len(self.rows))
            self.assertTrue(all(o["fold"] is not None and o[n] in L3.CLASSES for o in res["oof"]))
        agg = L3.aggregate(res)
        self.assertTrue(any(r["metric"] == "macro_f1" and r["scope"] == "overall" for r in agg))


@unittest.skipUnless(HAS_SKLEARN, "scikit-learn not installed (run with .venv_ml)")
class ModelTests(unittest.TestCase):
    def setUp(self):
        self.b = Build()
        self.rows, _ = self.b.load()

    def tearDown(self):
        self.b.cleanup()

    def test_pipelines_keep_preprocessing_inside_and_match_spec(self):
        m = L3.make_models()
        lr = m["logistic_regression"]
        self.assertEqual([s for s, _ in lr.steps], ["impute", "scale", "clf"])
        self.assertTrue(lr.named_steps["impute"].add_indicator)
        self.assertEqual(lr.named_steps["clf"].class_weight, "balanced")
        self.assertEqual(lr.named_steps["clf"].max_iter, 2000)
        rf = m["random_forest"].named_steps["clf"]
        self.assertEqual((rf.n_estimators, rf.class_weight, rf.min_samples_leaf, rf.random_state),
                         (500, "balanced", 2, L3.SEED))
        hgb = m["hist_gradient_boosting"].named_steps["clf"]
        self.assertEqual((hgb.class_weight, hgb.random_state), ("balanced", L3.SEED))

    def test_models_are_fitted_per_fold_and_deterministic(self):
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.pipeline import Pipeline
        from sklearn.impute import SimpleImputer
        small = {"random_forest": Pipeline([("impute", SimpleImputer(add_indicator=True)),
                                            ("clf", RandomForestClassifier(n_estimators=20, random_state=L3.SEED))])}
        r1 = L3.evaluate_dataset(self.rows, FEATS, models=small)
        r2 = L3.evaluate_dataset(self.rows, FEATS, models=small)
        self.assertEqual([o["random_forest"] for o in r1["oof"]], [o["random_forest"] for o in r2["oof"]])
        self.assertEqual(sum(map(sum, r1["confusion"]["random_forest"])), len(self.rows))


class RealDataSealTest(unittest.TestCase):
    """On the real Level 2 build (skipped if absent): no 2025 row is returned."""

    def test_real_datasets_are_sealed(self):
        if not (L3.BUILD / "manifest.json").is_file() or not L3.APPROVAL.is_file():
            self.skipTest("Level 2 build or approval not present")
        top = json.loads((L3.BUILD / "manifest.json").read_text(encoding="utf-8"))
        for name in L3.DATASETS:
            rows, info = L3.load_dataset(name)
            self.assertFalse(any(r["target_year"] == "2025" for r in rows))
            self.assertEqual(info["dev_rows"] + info["sealed_rows_discarded"], top["datasets"][name]["rows"])
            self.assertEqual(info["dev_rows"], {"PRIMARY": 181, "GWL_ONLY": 803, "MANUAL_GE2": 303}[name])


if __name__ == "__main__":
    unittest.main()
