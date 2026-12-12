"""Level 5 tests: packaged model loads, input validation (422), abstain paths, reproduction of the Level 4
predictions, golden v1 outputs, metadata free of forbidden features, API endpoints.

Needs .venv_ml (scikit-learn; fastapi for the API tests). Tests that need the packaged model or the
git-ignored data files skip with a reason when those are absent. No network: the API is driven in-process
through ASGI calls, not over a socket."""
from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

HAS_SKLEARN = importlib.util.find_spec("sklearn") is not None
HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None
ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "models" / "model3_h12_v1"
HAS_MODEL = (MODEL_DIR / "model.joblib").is_file() and (MODEL_DIR / "metadata.json").is_file()
GOLDEN = ROOT / "data" / "processed" / "h12_level5" / "golden_requests.json"

if HAS_SKLEARN:
    from model3_classification.src import predict as P

NEEDS = unittest.skipUnless(HAS_SKLEARN and HAS_MODEL, "needs .venv_ml and models/model3_h12_v1 (run "
                                                       "h12_level5_package train)")

_CLF = None


def clf():
    global _CLF
    if _CLF is None:
        _CLF = P.Classifier(MODEL_DIR)
    return _CLF


def good_request(state="Rajasthan"):
    """A complete, plausible request built from the middle of the training ranges."""
    meta = clf().meta
    feats = {}
    for k in meta["feature_names"]:
        lo, hi = meta["feature_ranges"][k]
        v = (lo + hi) / 2
        feats[k] = max(1, int(round(v))) if k in meta["count_features"] else round(v, 3)
    return {"geography": {"state": state, "block_lgd": "9999", "district_lgd_code": "999"},
            "target_year": 2026, "features": feats}


@NEEDS
class LoadTests(unittest.TestCase):
    def test_model_loads_with_metadata(self):
        c = clf()
        self.assertEqual(c.version, "classification-h12-v1")
        self.assertEqual(c.classes, ["Safe", "Semi-Critical", "Critical", "Over-Exploited"])
        self.assertEqual(len(c.features), 16)
        self.assertEqual(P.sha256_file(MODEL_DIR / "model.joblib"), c.meta["model_sha256"])

    def test_changed_model_file_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(MODEL_DIR / "model.joblib", Path(d) / "model.joblib")
            meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
            meta["model_sha256"] = "0" * 64
            (Path(d) / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                P.Classifier(Path(d))

    def test_ok_output_schema(self):
        out = clf().classify(good_request())
        self.assertEqual(out["status"], P.OK)
        for k in ("geography", "prediction", "probabilities", "label_basis", "data_period", "data_quality",
                  "model_version"):
            self.assertIn(k, out)
        self.assertIn(out["prediction"], clf().classes)
        self.assertEqual(list(out["probabilities"]), clf().classes)
        self.assertAlmostEqual(sum(out["probabilities"].values()), 1.0, places=5)
        self.assertEqual(out["prediction"], max(out["probabilities"], key=out["probabilities"].get))
        self.assertEqual(set(out["data_quality"]), {"coverage", "warnings"})
        self.assertEqual(out["data_period"], {"target_reference_date": "2026-03-31",
                                              "prediction_cutoff": "2025-03-31",
                                              "feature_window_start": "2024-04-01",
                                              "feature_window_end": "2025-03-31"})
        self.assertIn("not an official", out["disclaimer"].lower())


@NEEDS
class ValidationTests(unittest.TestCase):
    def errors(self, payload):
        with self.assertRaises(P.InputError) as cm:
            clf().classify(payload)
        return " | ".join(cm.exception.errors)

    def test_missing_feature_named(self):
        r = good_request()
        del r["features"]["rf_wet_day_fraction"]
        self.assertIn("missing feature names", self.errors(r))
        self.assertIn("rf_wet_day_fraction", self.errors(r))

    def test_string_bool_nan_and_bad_count_refused(self):
        r = good_request()
        r["features"]["rf_mean_daily_mm"] = "1.5"
        r["features"]["gwl_manual_fluctuation_m"] = True
        r["features"]["gwl_manual_pre_monsoon_depth_m"] = float("nan")
        r["features"]["gwl_manual_n_stations"] = 2.5
        r["features"]["rf_n_stations"] = -1
        e = self.errors(r)
        for s in ("rf_mean_daily_mm must be a number or null, got str", "gwl_manual_fluctuation_m must be a "
                  "number or null, got bool", "gwl_manual_pre_monsoon_depth_m must be finite",
                  "gwl_manual_n_stations is a station count", "rf_n_stations is a station count"):
            self.assertIn(s, e)

    def test_unknown_and_forbidden_feature_refused(self):
        r = good_request()
        r["features"]["official_category"] = 1
        self.assertIn("unknown feature 'official_category'", self.errors(r))

    def test_structure_errors(self):
        self.assertIn("JSON object", self.errors([1, 2]))
        r = good_request()
        r["geography"] = {"state": ""}
        r["target_year"] = "2026"
        e = self.errors(r)
        self.assertIn("geography.state", e)
        self.assertIn("geography.block_lgd", e)
        self.assertIn("target_year", e)


@NEEDS
class AbstainTests(unittest.TestCase):
    def test_no_groundwater_group_abstains(self):
        r = good_request()
        for k in r["features"]:
            if k.startswith("gwl_") and not k.endswith("_n_stations"):
                r["features"][k] = None
        out = clf().classify(r)
        self.assertEqual(out["status"], P.ABSTAIN_DATA)
        self.assertIsNone(out["prediction"])
        self.assertIsNone(out["probabilities"])
        self.assertTrue(any("groundwater" in w for w in out["data_quality"]["warnings"]))
        self.assertLess(out["data_quality"]["coverage"]["features_present"], 16)

    def test_zero_stations_abstains_even_with_values(self):
        r = good_request()
        r["features"]["gwl_manual_n_stations"] = 0
        r["features"]["gwl_telemetric_n_stations"] = 0
        self.assertEqual(clf().classify(r)["status"], P.ABSTAIN_DATA)

    def test_missing_rainfall_abstains(self):
        r = good_request()
        r["features"]["rf_wet_day_fraction"] = None
        out = clf().classify(r)
        self.assertEqual(out["status"], P.ABSTAIN_DATA)
        self.assertTrue(any("rainfall" in w for w in out["data_quality"]["warnings"]))

    def test_one_group_is_enough(self):
        r = good_request()
        for k in r["features"]:
            if k.startswith("gwl_telemetric_") and not k.endswith("_n_stations"):
                r["features"][k] = None
        self.assertEqual(clf().classify(r)["status"], P.OK)

    def test_out_of_scope_state(self):
        out = clf().classify(good_request(state="Kerala"))
        self.assertEqual(out["status"], P.ABSTAIN_SCOPE)
        self.assertIsNone(out["prediction"])

    def test_unseen_class_warning(self):
        out = clf().classify(good_request(state="Odisha"))
        self.assertTrue(any("never seen" in w for w in out["data_quality"]["warnings"]))


@NEEDS
class MetadataTests(unittest.TestCase):
    def test_no_forbidden_feature_names(self):
        from model3_classification.src import h12_level5_package as PK
        from offline_preparation.features import leakage
        meta = clf().meta
        names = set(meta["feature_names"]) | set(meta["feature_ranges"]) | set(meta["count_features"])
        for g in meta["minimum_input"]["gwl_groups"]:
            names |= {g["count"], *g["required"]}
        names |= {meta["minimum_input"]["rainfall"]["count"], *meta["minimum_input"]["rainfall"]["required"]}
        self.assertEqual(PK.forbidden(sorted(names)), [])
        self.assertEqual(leakage.forbidden_predictors(sorted(names)), [])
        self.assertTrue(names <= set(meta["feature_names"]))
        self.assertEqual(meta["forbidden_feature_check"]["violations"], [])

    def test_required_metadata_fields(self):
        m = clf().meta
        self.assertEqual(m["dataset"]["name"], "MANUAL_GE2")
        self.assertEqual(len(m["dataset"]["sha256"]), 64)
        self.assertIn("step2_v2", m["label_source"]["snapshot"])
        self.assertTrue(m["training"]["timestamp"].endswith("+05:30"))
        for k in ("python", "scikit_learn", "numpy"):
            self.assertTrue(m["environment"][k])
        self.assertEqual(m["level4_reproduction"]["equal"], m["level4_reproduction"]["rows"])
        self.assertAlmostEqual(m["level4_test_metrics"]["scores"]["model"]["overall"]["macro_f1"],
                               0.5583, places=4)


@unittest.skipUnless(HAS_SKLEARN and HAS_MODEL and GOLDEN.is_file(),
                     "needs .venv_ml, the packaged model and data/processed/h12_level5/golden_requests.json")
class ReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = json.loads(GOLDEN.read_text(encoding="utf-8"))

    def test_v1_outputs_for_10_saved_rows(self):
        self.assertEqual(len(self.golden["v1"]), 10)
        self.assertEqual(self.golden["model_sha256"], clf().meta["model_sha256"])
        for g in self.golden["v1"]:
            got = clf().classify(copy.deepcopy(g["request"]))
            self.assertEqual(got["prediction"], g["response"]["prediction"], g["candidate_id"])
            for c, p in g["response"]["probabilities"].items():
                self.assertAlmostEqual(got["probabilities"][c], p, places=6)

    def test_level4_predictions_for_10_saved_rows(self):
        """predict.py, given the Level 4 configuration fitted the Level 4 way (2025 fit rows only), returns the
        saved Level 4 2025 predictions. No score is computed."""
        import joblib
        import numpy as np
        from model3_classification.src import h12_level3 as L3
        from model3_classification.src import h12_level5_package as PK
        chosen, params = PK.level4_settings()
        rows, preds, _ = PK.load_all_rows()
        fit = [r for r in rows if int(r["target_year"]) < 2025 and r["fit_eligible_when_heldout_2025"] == "True"]
        ref = PK.make_estimator(chosen, params).fit(L3.matrix(fit, preds), np.array([r[L3.TARGET] for r in fit]))
        with tempfile.TemporaryDirectory() as d:
            joblib.dump(ref, Path(d) / "model.joblib")
            meta = copy.deepcopy(clf().meta)
            meta["model_sha256"] = P.sha256_file(Path(d) / "model.joblib")
            (Path(d) / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
            c = P.Classifier(Path(d))
            self.assertEqual(len(self.golden["level4"]), 10)
            for g in self.golden["level4"]:
                out = c.classify(copy.deepcopy(g["request"]))
                self.assertEqual(out["status"], P.OK)
                self.assertEqual(out["prediction"], g["level4_prediction"], g["candidate_id"])


def asgi(app, calls):
    """Run (method, path, body-bytes) calls against an ASGI app in-process, inside its lifespan."""
    async def run():
        out = []
        async with app.router.lifespan_context(app):
            for method, path, body in calls:
                msgs, sent = [], False

                async def receive():
                    nonlocal sent
                    if not sent:
                        sent = True
                        return {"type": "http.request", "body": body, "more_body": False}
                    return {"type": "http.disconnect"}

                async def send(m):
                    msgs.append(m)

                scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                         "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
                         "root_path": "", "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80),
                         "headers": [(b"content-type", b"application/json"),
                                     (b"content-length", str(len(body)).encode())]}
                await app(scope, receive, send)
                status = next(m["status"] for m in msgs if m["type"] == "http.response.start")
                data = b"".join(m.get("body", b"") for m in msgs if m["type"] == "http.response.body")
                out.append((status, json.loads(data)))
        return out
    return asyncio.run(run())


@unittest.skipUnless(HAS_SKLEARN and HAS_MODEL and HAS_FASTAPI, "needs .venv_ml with fastapi and the model")
class ApiTests(unittest.TestCase):
    def test_health_classify_and_errors(self):
        from model3_classification.api.app import create_app
        ok = json.dumps(good_request()).encode()
        bad = json.dumps({**good_request(), "features": {"rf_n_stations": "x"}}).encode()
        abstain = good_request()
        abstain["features"]["rf_mean_daily_mm"] = None
        res = asgi(create_app(MODEL_DIR), [("GET", "/health", b""), ("POST", "/classify", ok),
                                          ("POST", "/classify", bad), ("POST", "/classify", b"{not json"),
                                          ("POST", "/classify", json.dumps(abstain).encode())])
        (hs, h), (cs, c), (bs, b), (js, j), (as_, a) = res
        self.assertEqual((hs, h["status"], h["model_version"]), (200, "ok", "classification-h12-v1"))
        self.assertEqual((cs, c["status"]), (200, "OK"))
        self.assertEqual(c, P.to_response(clf().classify(good_request()), clf()))   # ALL-INDIA L5: shared contract
        self.assertEqual((bs, b["status"]), (422, "INVALID_INPUT"))
        self.assertTrue(any("missing feature names" in e for e in b["errors"]))
        self.assertEqual((js, j["status"]), (422, "INVALID_INPUT"))
        self.assertEqual((as_, a["status"]), (200, "ABSTAIN_INSUFFICIENT_DATA"))

    def test_health_503_when_model_missing(self):
        from model3_classification.api.app import create_app
        with tempfile.TemporaryDirectory() as d:
            (hs, h), (cs, c) = asgi(create_app(Path(d)), [("GET", "/health", b""),
                                                         ("POST", "/classify", b"{}")])
        self.assertEqual((hs, h["status"]), (503, "unavailable"))
        self.assertEqual(cs, 503)


if __name__ == "__main__":
    unittest.main()
