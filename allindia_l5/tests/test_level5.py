"""ALL-INDIA Level 5 tests: response contract, v3 classifier per tier, input refusal, prior rule, golden
reproduction of the frozen 2026 file, API, pins, and the one-shot guards. Run with .venv_ml."""
from __future__ import annotations

import asyncio
import csv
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


def prior(u, ty=2026):
    return P.prior_at(u["history"] if u["prior_eligible"] == "True" else [], ty)


def unit_with_prior(tier):
    return next(u for u in clf().units.values() if u["tier"] == tier and prior(u)["category"] in clf().classes)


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
    def test_tier_a_is_persistence_plus_change_risk(self):
        u = unit_with_prior("A")
        r = clf().classify(req(u))
        valid(r)
        self.assertEqual((r["status"], r["tier"], r["model"]["method"]), ("OK", "A", "persistence_plus_change_risk"))
        self.assertEqual(r["prediction"]["value"], prior(u)["category"])          # operator decision 2026-12-12
        self.assertIsNone(r["prediction"]["probabilities"])
        probs = r["prediction"]["details"]["change_risk_model_probabilities"]
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=4)
        self.assertAlmostEqual(r["prediction"]["change_risk"], 1 - probs[prior(u)["category"]], places=6)
        self.assertTrue(any(w.startswith("Prediction = the last published official category") and "0.630" in w
                            and "0.798" in w for w in r["warnings"]), r["warnings"])

    def test_every_tier_states_its_method(self):
        for t, text in (("A", "persistence"), ("B", "no gridded model beat it"), ("C", "no evaluated model")):
            u = unit_with_prior(t) if t != "C" else unit("C")
            r = clf().classify(req(u, features="null" if t == "A" else None))
            self.assertTrue(any(text in w.lower() for w in r["warnings"]), (t, r["warnings"]))

    def test_saline_prior_is_no_four_class_prior(self):
        h = [(2022, "Safe", None, "2022-11-09"), (2024, "Saline", None, "2025-01-10")]
        self.assertEqual(P.prior_at(h, 2026)["category"], "MISSING")
        self.assertEqual(P.prior_at(h, 2026)["published_category"], "Saline")
        for tier, feats in (("B", None), ("A", "null")):
            u = dict(unit_with_prior(tier), history=h, prior_eligible="True")
            with mock.patch.dict(clf().units, {u["unit_id"]: u}):
                r = clf().classify(req(u, features=feats))
            valid(r)
            self.assertEqual((r["status"], r["prediction"]), ("ABSTAIN_SALINE_PRIOR", None), tier)
            self.assertTrue(any(w.startswith("ABSTAIN_SALINE_PRIOR:") and "'Saline'" in w and "2024" in w
                                for w in r["warnings"]), r["warnings"])
            self.assertIn("Saline", r["confidence"]["basis"])
        u = dict(unit_with_prior("B"), history=[(2025, "Safe", None, "2025-11-07")], prior_eligible="True")
        with mock.patch.dict(clf().units, {u["unit_id"]: u}):                 # published after C(2026): no prior
            r = clf().classify(req(u, features=None))
        self.assertEqual(r["status"], "ABSTAIN_NO_PUBLISHED_PRIOR")

    def test_api_returns_saline_status_not_an_empty_answer(self):
        from model3_classification.api.app import create_app
        h = [(2024, "Saline", None, "2025-01-10")]
        u = dict(unit_with_prior("B"), history=h, prior_eligible="True")
        app = create_app()
        with mock.patch.object(P.ClassifierV3, "__init__", lambda self, *a, **k: self.__dict__.update(clf().__dict__)), \
                mock.patch.dict(clf().units, {u["unit_id"]: u}):
            (s, r), = asgi(app, [("POST", "/classify", json.dumps(req(u, features=None)).encode())])
        self.assertEqual((s, r["status"], r["prediction"]), (200, "ABSTAIN_SALINE_PRIOR", None))
        valid(r)
        self.assertTrue(r["warnings"] and "Saline" in r["confidence"]["basis"])

    def test_tier_b_is_persistence(self):
        u = unit_with_prior("B")
        r = clf().classify(req(u, features=None))
        valid(r)
        p = prior(u)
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
                if a["prior_published_category"] == "Saline":          # 2026-12-12 ruling, applied in serving only
                    a["prior_published_category"] = "MISSING"
                self.assertEqual((a["prior_published_category"], a["prior_assessment_year"], a["prior_soe_change_pct"],
                                  a["prior_distance_to_boundary_pct"]), (b["category"], b["year"], b["change"], b["distance"]))

    def test_golden_reproduces_frozen_2026(self):
        gold = json.loads((PKG / "golden_requests.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(gold), 20)
        checked = 0
        for g in gold:
            r = clf().classify(g["request"])
            fp = g["frozen"]["prior_published_category"]
            if fp not in clf().classes:                    # MISSING, or Saline (no four-class prior since 2026-12-12)
                self.assertEqual(r["status"], "ABSTAIN_SALINE_PRIOR" if fp == "Saline" else "ABSTAIN_NO_PUBLISHED_PRIOR")
                continue
            # the served prediction is persistence; the frozen file's predicted_category stays the rf|none one
            self.assertEqual(r["prediction"]["value"], fp)
            self.assertAlmostEqual(r["prediction"]["change_risk"], float(g["frozen"]["change_risk"]), delta=1e-4)
            probs = r["prediction"]["details"]["change_risk_model_probabilities"]
            for c in clf().classes:
                self.assertAlmostEqual(probs[c], float(g["frozen"][f"p_{c}"]), delta=1e-4)  # frozen file has 4 decimals
            checked += 1
        self.assertGreaterEqual(checked, 20)

    def test_geojson_map_matches_package(self):
        gj = ROOT / "reports/aquaviz_units_v3.geojson"
        self.assertLess(gj.stat().st_size, 25 * 1024 * 1024)
        fc = json.loads(gj.read_text(encoding="utf-8"))
        meta = json.loads((PKG / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(fc["type"], "FeatureCollection")
        self.assertEqual(len(fc["features"]), meta["units_by_tier"]["A"] + meta["units_by_tier"]["B"])  # certified units
        for f in fc["features"]:
            p = f["properties"]
            self.assertIn(f["geometry"]["type"], ("Polygon", "MultiPolygon"))
            u = clf().units[p["unit_id"]]
            want = prior(u)["category"]
            self.assertEqual(p["predicted_category_2026"], want if want in clf().classes else None, p["unit_id"])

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
        us = {"A": unit_with_prior("A"), "B": unit_with_prior("B"), "C": unit("C")}
        calls = [("GET", "/health", b"")] + [("POST", "/classify", json.dumps(req(us[t], features=None if t != "A" else "null")).encode())
                                             for t in "ABC"]
        bad = req(unit("A"))
        bad["features"]["soe"] = 1.0
        res = asgi(create_app(), calls + [("POST", "/classify", json.dumps(bad).encode())])
        (hs, h), *tiers, (bs, b) = res
        self.assertEqual((hs, h["model_version"], h["contract"]), (200, "classification-allindia-v3",
                                                                  "aquaviz_model_response_v1"))
        for (s, r), t in zip(tiers, "ABC"):
            self.assertEqual((s, r["tier"], r["status"]), (200, t, "OFFICIAL_HISTORY_ONLY" if t == "C" else "OK"))
            valid(r)
        self.assertEqual([r["prediction"]["value"] for _, r in tiers[:2]], [prior(us["A"])["category"], prior(us["B"])["category"]])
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

    def test_score_saves_per_row_results(self):
        import csv
        from allindia_l5 import prospective as PR
        if not PR.PRED_MAN.exists():
            self.skipTest("frozen predictions not built")
        pred = [r for r in csv.DictReader(open(PR.PRED, encoding="utf-8", newline="")) if r["unit_key"]][:3]
        with tempfile.TemporaryDirectory() as d:
            lab = Path(d) / "labels.csv"
            lab.write_text("unit_key,official_category\n" + "".join(f"{r['unit_key']},Safe\n" for r in pred),
                           encoding="utf-8")
            rows = Path(d) / "rows.csv"
            with mock.patch.object(PR, "SCORE", Path(d) / "s.json"), mock.patch.object(PR, "SCORE_MARK", Path(d) / "m.json"), \
                    mock.patch.object(PR, "SCORE_ROWS", rows):
                res = PR.cmd_score(lab, "2027-01-01")             # the real freeze commit date is checked
            got = list(csv.DictReader(open(rows, encoding="utf-8", newline="")))
            self.assertEqual(len(got), 3)
            self.assertEqual(res["rows_file"]["sha256"], __import__("hashlib").sha256(rows.read_bytes()).hexdigest())
            self.assertTrue(all(r["official_category_2026"] == "Safe" and "baseline_persistence" in r for r in got))
            with mock.patch.object(PR, "SCORE_ROWS", rows), self.assertRaises(RuntimeError):
                PR.cmd_score(lab, "2027-01-01")                       # never twice

    def test_extend_years_is_runtime_only(self):
        src = (ROOT / "offline_followup/step3_v3_corrections.py").read_text(encoding="utf-8")
        self.assertIn("TARGET_YEARS = (2022, 2023, 2024, 2025)\n", src)


class OutlineLayerTests(unittest.TestCase):
    def test_map_layers_cover_india_and_account_for_every_tier_c_unit(self):
        states = json.loads((ROOT / "reports/aquaviz_state_outlines.geojson").read_text(encoding="utf-8"))
        dist = json.loads((ROOT / "reports/aquaviz_districts_tier_c.geojson").read_text(encoding="utf-8"))
        units = csv.DictReader(open(ROOT / "models/model3_allindia_v3/units.csv", encoding="utf-8", newline=""))
        tier_c = sum(u["tier"] == "C" for u in units)
        self.assertEqual(len(states["features"]), 36)
        self.assertEqual(sum(f["properties"]["units"] for f in dist["features"]), dist["units_shown"])
        self.assertEqual(dist["units_shown"] + sum(dist["units_unmatched"].values()), tier_c)


if __name__ == "__main__":
    unittest.main()
