"""ALL-INDIA Level 5 tests: response contract, v3 classifier per tier, input refusal, prior rule, golden
reproduction of the frozen 2026 file, API, pins, and the one-shot guards. Run with .venv_ml."""
from __future__ import annotations

import asyncio
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "models/model3_allindia_v3"
SCHEMA = json.loads((ROOT / "docs/contracts/aquaviz_model_response_v1.json").read_text(encoding="utf-8"))
HAS_PKG = (PKG / "metadata.json").is_file()

try:
    import jsonschema
    from model3_classification.src import predict as P
    HAS_LIBS = True
except ImportError:                                            # pragma: no cover
    HAS_LIBS = False


def valid(r):
    jsonschema.validate(r, SCHEMA)


_CLF = None


def clf():
    global _CLF
    if _CLF is None:
        _CLF = P.ClassifierV3(PKG)
    return _CLF


def unit(tier, **kw):
    return next(u for u in clf().units.values() if u["tier"] == tier and all(u[k] == v for k, v in kw.items()))


def req(u, features="null", ty=2026):
    f = {k: None for k in clf().inputs} if features == "null" else features
    return {"unit": {"unit_id": u["unit_id"], "state": u["state"]}, "target_year": ty, "features": f}


@unittest.skipUnless(HAS_LIBS, "needs .venv_ml")
class SchemaTests(unittest.TestCase):
    def test_schema_is_valid_draft_2020_12(self):
        jsonschema.Draft202012Validator.check_schema(SCHEMA)

    def test_schema_rejects_missing_disclaimer_and_extra_keys(self):
        r = {"contract_version": "aquaviz_model_response_v1", "status": "OK",
             "unit": {"unit_id": None, "unit_id_type": None, "state": "X", "district_lgd_code": None,
                      "district_name": None, "unit_name": None, "unit_type": None},
             "model": {"family": "recharge", "name": "n", "version": "1", "method": "m"}, "tier": None,
             "target": {"kind": "date", "value": "2026-03-31"}, "prediction": {"kind": "number", "value": 3.2, "unit": "m"},
             "confidence": {"level": "none", "score": None, "basis": ""},
             "data_period": {"start": None, "end": None, "cutoff": None}, "warnings": [],
             "disclaimer": "Screening estimate, not official."}
        valid(r)                                             # a recharge-model response fits the same contract
        for bad in ({k: v for k, v in r.items() if k != "disclaimer"}, {**r, "extra": 1}):
            with self.assertRaises(jsonschema.ValidationError):
                valid(bad)


@unittest.skipUnless(HAS_LIBS and HAS_PKG, "needs .venv_ml and the v3 package")
class V3Tests(unittest.TestCase):
    def test_tier_a_model_response(self):
        r = clf().classify(req(unit("A")))
        valid(r)
        self.assertEqual((r["status"], r["tier"], r["model"]["method"]), ("OK", "A", "random_forest"))
        self.assertAlmostEqual(sum(r["prediction"]["probabilities"].values()), 1.0, places=4)
        self.assertIn(r["prediction"]["value"], clf().classes)
        self.assertTrue(any("persistence" in w for w in r["warnings"]))

    def test_tier_b_is_persistence(self):
        u = next(x for x in clf().units.values() if x["tier"] == "B"
                 and P.prior_at(x["history"] if x["prior_eligible"] == "True" else [], 2026)["category"] in clf().classes)
        r = clf().classify(req(u, features=None))
        valid(r)
        p = P.prior_at(u["history"] if u["prior_eligible"] == "True" else [], 2026)
        self.assertEqual((r["status"], r["model"]["method"], r["prediction"]["value"]), ("OK", "persistence", p["category"]))
        self.assertTrue(r["confidence"]["basis"].startswith("persistence; no gridded model beat it"))
        self.assertTrue(r["prediction"]["details"]["reason"].startswith("persistence; no gridded model beat it"))

    def test_tier_c_official_history_only(self):
        r = clf().classify(req(unit("C"), features=None))
        valid(r)
        self.assertEqual((r["status"], r["model"]["method"]), ("OFFICIAL_HISTORY_ONLY", "official_history"))
        self.assertIsNone(r["prediction"]["value"])
        self.assertTrue(r["prediction"]["details"]["official_history"])

    def test_unknown_unit_abstains_in_contract(self):
        r = clf().classify({"unit": {"unit_id": "LGD_BLOCK:does-not-exist", "state": "Bihar"}, "target_year": 2026,
                            "features": None})
        valid(r)
        self.assertEqual(r["status"], "ABSTAIN_UNKNOWN_UNIT")

    def test_target_year_soe_or_category_refused(self):
        u = unit("A")
        for bad in ({**req(u), "official_category": "Safe"},
                    {**req(u), "features": {**req(u)["features"], "extraction_stage_percent": 80.0}},
                    {**req(u), "features": {**req(u)["features"], "prior_published_category": "Safe"}},
                    {**req(u), "features": {**req(u)["features"], "soe_pct_2026": 50.0}},
                    {**req(u), "unit": {**req(u)["unit"], "category": "Safe"}}):
            with self.assertRaises(P.InputError) as e:
                clf().classify(bad)
            self.assertTrue(any("refused input" in x for x in e.exception.errors), e.exception.errors)

    def test_validation_errors(self):
        u = unit("A")
        for bad, msg in (([], "JSON object"), ({**req(u), "target_year": "2026"}, "target_year"),
                         ({**req(u), "features": {**req(u)["features"], "imd_water_year_total_mm": "9"}}, "number"),
                         ({**req(u), "features": {"imd_water_year_total_mm": 1.0}}, "missing feature"),
                         ({**req(u), "unit": {"unit_id": u["unit_id"], "state": "Nowhere"}}, "not Nowhere"),
                         ({**req(u), "features": None}, "required for a Tier A")):
            with self.assertRaises(P.InputError) as e:
                clf().classify(bad)
            self.assertTrue(any(msg in x for x in e.exception.errors), (msg, e.exception.errors))

    def test_prior_rule_equals_level2(self):
        from allindia_l2 import rules
        rng = random.Random(1)
        us = list(clf().units.values())
        for u in rng.sample(us, 300):
            for ty in (2023, 2024, 2025, 2026, 2027):
                a = rules.prior_features([tuple(h) for h in u["history"]], ty)
                b = P.prior_at(u["history"], ty)
                self.assertEqual((a["prior_published_category"], a["prior_assessment_year"], a["prior_soe_change_pct"],
                                  a["prior_distance_to_boundary_pct"]), (b["category"], b["year"], b["change"], b["distance"]))

    def test_golden_reproduces_frozen_2026(self):
        gold = json.loads((PKG / "golden_requests.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(gold), 20)
        for g in gold:
            r = clf().classify(g["request"])
            self.assertEqual(r["prediction"]["value"], g["frozen"]["predicted_category"])
            self.assertEqual(r["prediction"]["details"]["prior_category"], g["frozen"]["prior_published_category"])
            for c in clf().classes:
                self.assertAlmostEqual(r["prediction"]["probabilities"][c], float(g["frozen"][f"p_{c}"]), delta=1e-4)  # frozen file has 4 decimals

    def test_pins_equal_metadata(self):
        meta = json.loads((PKG / "metadata.json").read_text(encoding="utf-8"))
        pins = dict(l.strip().split("==") for l in (ROOT / "requirements-api.txt").read_text(encoding="utf-8").splitlines()
                    if "==" in l and not l.startswith("#"))
        for lib in ("scikit-learn", "numpy", "pandas"):
            self.assertEqual(pins[lib], meta["library_versions"][lib], lib)
        self.assertIn("python:" + ".".join(meta["library_versions"]["python"].split(".")[:2]),
                      (ROOT / "Dockerfile").read_text(encoding="utf-8"))

    def test_changed_model_file_refused(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            for f in PKG.iterdir():
                shutil.copyfile(f, Path(d) / f.name)
            with open(Path(d) / "units.csv", "a", encoding="utf-8") as f:
                f.write("\n")
            with self.assertRaises(RuntimeError):
                P.ClassifierV3(Path(d))

    def test_legacy_packages_map_into_the_contract(self):
        v2 = P.load_classifier(P.MODEL_DIR_V2)
        r = P.to_response(v2.classify({"geography": {"state": "Rajasthan", "block_lgd": "1"}, "target_year": 2026,
                                       "prior": None, "features": {k: None for k in v2.numeric}}), v2)
        valid(r)
        self.assertEqual(r["status"], "ABSTAIN_NO_PUBLISHED_PRIOR")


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


@unittest.skipUnless(HAS_LIBS and HAS_PKG, "needs .venv_ml with fastapi and the v3 package")
class ApiTests(unittest.TestCase):
    def test_default_app_serves_all_tiers_in_the_contract(self):
        from model3_classification.api.app import create_app
        calls = [("GET", "/health", b"")] + [("POST", "/classify", json.dumps(req(unit(t), features=None if t != "A" else "null")).encode())
                                             for t in "ABC"]
        bad = req(unit("A"))
        bad["features"]["soe"] = 1.0
        res = asgi(create_app(), calls + [("POST", "/classify", json.dumps(bad).encode())])
        (hs, h), *tiers, (bs, b) = res
        self.assertEqual((hs, h["model_version"], h["contract"]), (200, "classification-allindia-v3",
                                                                  "aquaviz_model_response_v1"))
        for (s, r), t in zip(tiers, "ABC"):
            self.assertEqual((s, r["tier"]), (200, t))
            valid(r)
        self.assertEqual((bs, b["status"]), (422, "INVALID_INPUT"))


@unittest.skipUnless(HAS_LIBS, "needs .venv_ml")
class GuardTests(unittest.TestCase):
    def test_predict_never_overwrites(self):
        from allindia_l5 import prospective as PR
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "predictions_2026.csv"
            p.write_text("x", encoding="utf-8")
            with mock.patch.object(PR, "PRED", p), self.assertRaises(RuntimeError):
                PR.cmd_predict()

    def test_score_refused_when_published_before_commit(self):
        from allindia_l5 import prospective as PR
        if not PR.PRED_MAN.exists():
            self.skipTest("frozen predictions not built")
        with tempfile.TemporaryDirectory() as d:
            lab = Path(d) / "labels.csv"
            lab.write_text("unit_key,official_category\n", encoding="utf-8")
            with mock.patch.object(PR, "SCORE", Path(d) / "s.json"), \
                    mock.patch.object(PR, "SCORE_MARK", Path(d) / "m.json"), self.assertRaises(RuntimeError) as e:
                PR.cmd_score(lab, "2026-01-01")
            self.assertIn("not committed before publication", str(e.exception))
            self.assertFalse((Path(d) / "m.json").exists())

    def test_extend_years_is_runtime_only(self):
        src = (ROOT / "offline_followup/step3_v3_corrections.py").read_text(encoding="utf-8")
        self.assertIn("TARGET_YEARS = (2022, 2023, 2024, 2025)\n", src)


if __name__ == "__main__":
    unittest.main()
