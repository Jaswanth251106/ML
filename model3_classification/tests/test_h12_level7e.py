"""Level 7E tests: v2 package (persistence + change-risk score), v1 kept unchanged, API default v2.

Needs .venv_ml. Tests that need the packaged v2 model or git-ignored data skip with a reason when absent."""
from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
import subprocess
import unittest
from pathlib import Path

HAS_SKLEARN = importlib.util.find_spec("sklearn") is not None
HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None
ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "models" / "model3_h12_v1"
V2 = ROOT / "models" / "model3_h12_v2"
HAS_V2 = (V2 / "model.joblib").is_file() and (V2 / "metadata.json").is_file()
GOLDEN = ROOT / "data" / "processed" / "h12_level7e" / "golden_requests_v2.json"
NEEDS = unittest.skipUnless(HAS_SKLEARN and HAS_V2, "needs .venv_ml and models/model3_h12_v2")

if HAS_SKLEARN:
    from model3_classification.src import predict as P

_C = None


def clf():
    global _C
    if _C is None:
        _C = P.ClassifierV2(V2)
    return _C


def req(state="Rajasthan", prior="Over-Exploited", t=2026):
    m = clf().meta
    feats = {k: round(sum(m["feature_ranges"][k]) / 2, 3) if k in m["feature_ranges"] else None
             for k in m["numeric_features"]}
    pr = None if prior is None else {"category": prior, "assessment_year": t - 2, "available_date": f"{t - 2}-12-31"}
    return {"geography": {"state": state, "block_lgd": "9999", "district_lgd_code": "999"}, "target_year": t,
            "prior": pr, "features": feats}


@NEEDS
class V2PackageTests(unittest.TestCase):
    def test_prediction_is_the_prior(self):
        for c in P.CLASSES_V2 if hasattr(P, "CLASSES_V2") else clf().classes:
            out = clf().classify(req(prior=c))
            self.assertEqual((out["status"], out["prediction"], out["method"]), ("OK", c, "persistence"))
            self.assertTrue(0.0 <= out["change_risk"] <= 1.0)
            self.assertNotEqual(out["most_likely_class_if_changed"], c)

    def test_no_prior_abstains(self):
        out = clf().classify(req(prior=None))
        self.assertEqual((out["status"], out["prediction"], out["change_risk"]), ("ABSTAIN_NO_PUBLISHED_PRIOR", None, None))

    def test_out_of_scope(self):
        self.assertEqual(clf().classify(req(state="Kerala"))["status"], "ABSTAIN_OUT_OF_SCOPE")

    def test_prior_after_cutoff_refused(self):
        r = req()
        r["prior"]["available_date"] = "2025-04-01"            # C(2026) = 2025-03-31
        with self.assertRaises(P.InputError) as e:
            clf().classify(r)
        self.assertTrue(any("after the cutoff" in x for x in e.exception.errors))
        r["prior"]["available_date"] = "2025-03-31"
        self.assertEqual(clf().classify(r)["status"], "OK")

    def test_validation(self):
        bad = [lambda r: r.pop("prior"), lambda r: r["prior"].update(category="Saline"),
               lambda r: r["features"].update(gwl_manual_n_stations=3), lambda r: r["features"].pop(next(iter(r["features"]))),
               lambda r: r["features"].update({next(iter(r["features"])): "1.5"}),
               lambda r: r["prior"].update(assessment_year=2026)]
        for f in bad:
            r = copy.deepcopy(req())
            f(r)
            with self.assertRaises(P.InputError):
                clf().classify(r)

    def test_metadata(self):
        from level7c_features import checks
        m = clf().meta
        self.assertEqual(m["package_type"], "persistence_plus_change_risk")
        self.assertEqual(m["estimator"]["level7d_candidate"], "random_forest|two_stage|none")
        self.assertFalse([c for c in m["feature_names"] if checks.name_problems(c)])
        self.assertFalse([c for c in m["feature_names"] if "n_stations" in c or c.startswith("imd_")])
        self.assertTrue(m["training"]["rows_with_prior"] > 0)
        self.assertFalse(any(v["beats"] for v in m["rolling_test_vs_persistence"].values()))
        for k in ("post_hoc_choices", "evaluation", "not_official", "scope"):
            self.assertIn(k, m)

    def test_card_states_required_items(self):
        card = (V2 / "MODEL_CARD.md").read_text(encoding="utf-8")
        for s in ("Post-hoc choices", "Rolling test vs persistence", "Critical support", "not an official CGWB/GEC",
                  "Madhya Pradesh, Odisha, Rajasthan", "Training years"):
            self.assertIn(s.lower(), card.lower(), s)

    @unittest.skipUnless(GOLDEN.is_file(), "golden requests not generated")
    def test_golden(self):
        for g in json.loads(GOLDEN.read_text(encoding="utf-8")):
            self.assertEqual(clf().classify(g["request"]), g["response"], g["candidate_id"])

    def test_v2_still_loads_after_v3_default(self):
        self.assertEqual(Path(P.MODEL_DIR), P.MODEL_DIR_V3)           # ALL-INDIA Level 5: v3 is the default
        self.assertIsInstance(P.load_classifier(V2), P.ClassifierV2)
        self.assertIsInstance(P.load_classifier(V1), P.Classifier)


class V1UnchangedTests(unittest.TestCase):
    def test_v1_model_and_metadata_identical_to_level5_commit(self):
        for n in ("model.joblib", "metadata.json"):
            head = subprocess.run(["git", "show", f"d619cf2:models/model3_h12_v1/{n}"], cwd=ROOT,
                                  capture_output=True).stdout
            if not head:
                self.skipTest("git history not available")
            self.assertEqual((V1 / n).read_bytes().replace(b"\r\n", b"\n"), head.replace(b"\r\n", b"\n"), n)

    def test_v1_card_marked_superseded(self):
        self.assertIn("SUPERSEDED", (V1 / "MODEL_CARD.md").read_text(encoding="utf-8").splitlines()[1])


def asgi(app, calls):
    async def run():
        out = []
        async with app.router.lifespan_context(app):
            for method, path, body in calls:
                msgs = []

                async def receive(b=body):
                    return {"type": "http.request", "body": b, "more_body": False}

                async def send(m):
                    msgs.append(m)
                await app({"type": "http", "method": method, "path": path, "headers": [], "query_string": b"",
                           "http_version": "1.1", "scheme": "http", "server": ("t", 80), "client": ("t", 1),
                           "root_path": ""}, receive, send)
                st = next(m["status"] for m in msgs if m["type"] == "http.response.start")
                out.append((st, json.loads(b"".join(m.get("body", b"") for m in msgs if m["type"] == "http.response.body"))))
        return out
    return asyncio.run(run())


@unittest.skipUnless(HAS_SKLEARN and HAS_V2 and HAS_FASTAPI, "needs .venv_ml with fastapi and the v2 package")
class V2ApiTests(unittest.TestCase):
    def test_app_serves_v2_in_the_contract(self):
        from model3_classification.api.app import create_app
        late = req()
        late["prior"]["available_date"] = "2025-06-01"
        (hs, h), (cs, c), (ls, l), (ns, n) = asgi(create_app(V2), [
            ("GET", "/health", b""), ("POST", "/classify", json.dumps(req()).encode()),
            ("POST", "/classify", json.dumps(late).encode()),
            ("POST", "/classify", json.dumps(req(prior=None)).encode())])
        self.assertEqual((hs, h["model_version"]), (200, "classification-h12-v2-persistence-changerisk"))
        self.assertEqual((cs, c["status"], c["prediction"]["value"]), (200, "OK", "Over-Exploited"))
        self.assertEqual(c, P.to_response(clf().classify(req()), clf()))
        self.assertEqual((ls, l["status"]), (422, "INVALID_INPUT"))
        self.assertEqual((ns, n["status"]), (200, "ABSTAIN_NO_PUBLISHED_PRIOR"))


if __name__ == "__main__":
    unittest.main()
