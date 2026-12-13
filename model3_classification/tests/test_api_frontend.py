"""Frontend endpoints (/units, /units/{id}, /map, /codes, CORS) and the deploy/hf_space copy. In-process ASGI."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import os
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
HAS_LIBS = all(importlib.util.find_spec(m) for m in ("sklearn", "fastapi", "jsonschema"))


def asgi(app, path, query="", method="GET", body=b"", headers=()):
    """One request through the app; returns (status, headers, parsed JSON or None)."""
    async def run():
        msgs = []

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(m):
            msgs.append(m)

        async with app.router.lifespan_context(app):
            await app({"type": "http", "method": method, "path": path, "query_string": query.encode(),
                       "headers": [(k.encode(), v.encode()) for k, v in headers], "http_version": "1.1",
                       "scheme": "http", "server": ("t", 80), "client": ("t", 1), "root_path": ""}, receive, send)
        start = next(m for m in msgs if m["type"] == "http.response.start")
        data = b"".join(m.get("body", b"") for m in msgs if m["type"] == "http.response.body")
        head = {k.decode().lower(): v.decode() for k, v in start["headers"]}
        return start["status"], head, json.loads(data) if head.get("content-type") == "application/json" else None
    return asyncio.run(run())


@unittest.skipUnless(HAS_LIBS, "needs .venv_ml")
class FrontendApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jsonschema
        from model3_classification.api.app import create_app
        cls.app = create_app()
        cls.valid = jsonschema.Draft202012Validator(json.loads(
            (ROOT / "docs/contracts/aquaviz_model_response_v1.json").read_text(encoding="utf-8"))).validate
        cls.units = cls.get("/units")[2]

    @classmethod
    def get(cls, path, query="", **kw):
        return asgi(cls.app, path, query, **kw)

    def first(self, tier, status):
        return next(u for u in self.units if u["tier"] == tier and u["status"] == status)

    def test_units_fields_codes_and_filters(self):
        self.assertEqual(len(self.units), 6754)
        keys = {"unit_id", "unit_name", "unit_type", "state", "district_name", "latitude", "longitude", "tier",
                "category", "category_code", "status", "last_official_year", "change_risk", "method", "provisional",
                "disclaimer"}
        codes = {None: None, "Safe": 0, "Semi-Critical": 1, "Critical": 2, "Over-Exploited": 3}
        for u in self.units:
            self.assertEqual(set(u), keys)
            self.assertEqual(u["category_code"], codes[u["category"]])
            self.assertEqual(u["category"] is None, u["status"] != "OK")
            self.assertEqual(u["change_risk"] is not None, u["tier"] == "A" and u["status"] == "OK", u["unit_id"])
            if u["tier"] != "C":
                self.assertIsNotNone(u["latitude"])
        located = [u for u in self.units if u["latitude"] is not None]
        self.assertGreater(len(located), 6700)
        self.assertTrue(all(6 < u["latitude"] < 38 and 68 < u["longitude"] < 98 for u in located))
        s, _, got = self.get("/units", "state=bihar&district=ARARIA&tier=A&target_year=2026")
        self.assertEqual(s, 200)
        self.assertTrue(got and all((u["state"], u["district_name"], u["tier"]) == ("Bihar", "ARARIA", "A") for u in got))
        self.assertEqual(self.get("/units", "state=Nowhere")[2], [])
        self.assertTrue(all(u["change_risk"] is None for u in self.get("/units", "target_year=2027")[2]))

    def test_units_match_the_classifier_and_the_frozen_file(self):
        clf_app = self.app
        shapes = json.loads((ROOT / "reports/aquaviz_units_v3.geojson").read_text(encoding="utf-8"))["features"]
        frozen = {f["properties"]["unit_id"]: f["properties"] for f in shapes}
        by_id = {u["unit_id"]: u for u in self.units}
        self.assertTrue({u["unit_id"] for u in self.units if u["tier"] != "C"} <= set(frozen))
        for k, p in frozen.items():
            self.assertEqual(by_id[k]["category"], p["predicted_category_2026"], k)
        from model3_classification.src import predict as P
        clf = P.ClassifierV3()
        for u in [x for x in self.units if x["tier"] != "A"][::7] + [self.first("A", "OK")]:
            r = clf.classify({"unit": {"unit_id": u["unit_id"], "state": u["state"]}, "target_year": 2026,
                              "features": dict.fromkeys(clf.inputs) if u["tier"] == "A" else None})
            self.assertEqual((u["status"], u["category"], u["method"]),
                             (r["status"], (r["prediction"] or {}).get("value"), r["model"]["method"]), u["unit_id"])
        self.assertIsNotNone(clf_app)

    def test_unit_detail_200_404_422(self):
        for tier, status in (("A", "OK"), ("B", "OK"), ("C", "OFFICIAL_HISTORY_ONLY")):
            u = self.first(tier, status)
            s, _, got = self.get(f"/units/{u['unit_id']}")
            self.assertEqual(s, 200)
            self.valid(got["response"])
            self.assertEqual(got["response"]["status"], status)
            self.assertTrue(got["official_history"])
            if tier == "A":
                self.assertEqual(got["response"]["prediction"]["change_risk"], u["change_risk"])
                s, _, later = self.get(f"/units/{u['unit_id']}", "target_year=2027")
                self.valid(later["response"])
                self.assertIsNone(later["response"]["prediction"]["change_risk"])
        s, _, got = self.get("/units/LGD_BLOCK:0")
        self.assertEqual((s, got["status"]), (404, "NOT_FOUND"))
        s, _, got = self.get("/units/LGD_BLOCK:1624", "target_year=abc")
        self.assertEqual((s, got["status"]), (422, "INVALID_INPUT"))

    def test_map(self):
        s, _, got = self.get("/map")
        self.assertEqual((s, got["type"]), (200, "FeatureCollection"))
        shown = []
        for f in got["features"]:
            self.assertIn(f["geometry"]["type"], ("Polygon", "MultiPolygon"))
            p = f["properties"]
            shown += [m["unit_id"] for m in p.get("units", [p])]
        self.assertEqual(sorted(shown), sorted(u["unit_id"] for u in self.units if u["latitude"] is not None))
        c = self.get("/map", "tier=C&state=Kerala")[2]["features"]
        self.assertTrue(c and all(f["properties"]["unit_type"] == "DISTRICT" and f["properties"]["units"] for f in c))

    def test_bad_query_422_on_units_and_map(self):
        for path in ("/units", "/map"):
            for q in ("tier=Z", "target_year=1", "target_year=x"):
                s, _, got = self.get(path, q)
                self.assertEqual((s, got["status"]), (422, "INVALID_INPUT"), (path, q))

    def test_codes_health_classify_cors(self):
        s, _, got = self.get("/codes")
        self.assertEqual((s, [c["category_code"] for c in got["category_codes"]], sorted(got["tiers"])),
                         (200, [0, 1, 2, 3, None], ["A", "B", "C"]))
        self.assertEqual(self.get("/health")[0], 200)
        u = self.first("B", "OK")
        body = json.dumps({"unit": {"unit_id": u["unit_id"], "state": u["state"]}, "target_year": 2026}).encode()
        self.assertEqual(self.get("/classify", method="POST", body=body)[0], 200)
        self.assertEqual(self.get("/classify", method="POST", body=b"{")[0], 422)
        _, head, _ = self.get("/codes", headers=[("origin", "https://a.example")])
        self.assertEqual(head["access-control-allow-origin"], "*")
        from model3_classification.api.app import create_app
        with mock.patch.dict(os.environ, {"AQUAVIZ_CORS_ORIGINS": "https://a.example, https://b.example"}):
            app = create_app()
        for origin, allowed in (("https://b.example", "https://b.example"), ("https://evil.example", None)):
            _, head, _ = asgi(app, "/codes", headers=[("origin", origin)])
            self.assertEqual(head.get("access-control-allow-origin"), allowed)


class SpaceFolderTests(unittest.TestCase):
    def test_space_copy_matches_the_project(self):
        from deploy.build_hf_space import FILES, OUT
        for f in FILES:
            self.assertEqual((OUT / f).read_bytes(), (ROOT / f).read_bytes(), f"{f}: run deploy/build_hf_space.py")
        meta = json.loads((OUT / "models/model3_allindia_v3/metadata.json").read_text(encoding="utf-8"))
        units = (OUT / "models/model3_allindia_v3/units.csv").read_bytes()
        self.assertEqual(hashlib.sha256(units).hexdigest(), meta["units_sha256"])
        self.assertFalse((OUT / "data").exists())


if __name__ == "__main__":
    unittest.main()
