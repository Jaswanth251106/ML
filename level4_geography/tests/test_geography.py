"""Focused offline tests for M7 geography preparation (no network)."""
from __future__ import annotations

import math
import unittest
from pathlib import Path

from level4_geography.src import assessment_unit_reference as aur
from level4_geography.src import boundary_loader as bl
from level4_geography.src.geographic_matcher import Reference, norm
from level4_geography.src.official_boundary_sources import pem_der_sha256

R = 6378137.0


def fwd(lon, lat):
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


class MercatorTests(unittest.TestCase):
    def test_inverse_is_exact(self):
        for lon, lat in [(77.2, 28.6), (68.1, 6.5), (97.4, 37.0)]:
            x, y = fwd(lon, lat)
            lo, la = bl.merc_to_wgs84(x, y)
            self.assertAlmostEqual(lo, lon, places=9)
            self.assertAlmostEqual(la, lat, places=9)


class EsriRingTests(unittest.TestCase):
    def ring(self, pts):
        return [list(fwd(*p)) for p in pts]

    def test_outer_and_hole_grouped_and_oriented(self):
        outer = self.ring([(77, 20), (77, 21), (78, 21), (78, 20), (77, 20)])           # clockwise (Esri outer)
        hole = self.ring([(77.2, 20.2), (77.8, 20.2), (77.8, 20.8), (77.2, 20.8), (77.2, 20.2)])  # counter-clockwise
        g, flags = bl.esri_polygon_to_geojson({"rings": [outer, hole]}, 102100)
        self.assertEqual(g["type"], "Polygon")
        self.assertEqual(len(g["coordinates"]), 2)
        self.assertGreater(bl.signed_area(g["coordinates"][0]), 0)                       # RFC 7946 outer CCW
        self.assertLess(bl.signed_area(g["coordinates"][1]), 0)
        self.assertEqual(flags, [])

    def test_two_outers_make_multipolygon(self):
        a = self.ring([(77, 20), (77, 21), (78, 21), (78, 20), (77, 20)])
        b = self.ring([(80, 20), (80, 21), (81, 21), (81, 20), (80, 20)])
        g, _ = bl.esri_polygon_to_geojson({"rings": [a, b]}, 3857)
        self.assertEqual(g["type"], "MultiPolygon")

    def test_problems_are_flagged_not_repaired(self):
        self.assertEqual(bl.esri_polygon_to_geojson(None, 3857), (None, ["GEOMETRY_MISSING_OR_EMPTY"]))
        g, flags = bl.esri_polygon_to_geojson({"rings": [self.ring([(77, 20), (77, 21), (78, 21)])]}, 3857)
        self.assertIsNone(g)
        self.assertIn("RING_FEWER_THAN_4_POINTS", flags)
        g, flags = bl.esri_polygon_to_geojson({"rings": [self.ring([(10, 50), (10, 51), (11, 51), (11, 50), (10, 50)])]}, 3857)
        self.assertIn("COORDINATES_OUTSIDE_INDIA_EXTENT", flags)
        self.assertIsNone(bl.esri_polygon_to_geojson({"rings": [[[0, 0]]]}, 4326)[0])     # unknown CRS: not guessed


class MatcherTests(unittest.TestCase):
    def setUp(self):
        self.ref = Reference()
        self.ref.add(610, "Ariyalur", parent="Tamil Nadu")
        self.ref.add(600, "Kancheepuram", parent="Tamil Nadu")
        self.ref.add_alt(600, "Kanchipuram", "Bharat Maps BM_DISTRICT_2017.dtname")
        self.ref.add(1, "Pratapgarh", parent="Rajasthan")
        self.ref.add(2, "Pratapgarh", parent="Uttar Pradesh")

    def test_rules(self):
        m = self.ref.match("ARIYALUR", parent="Tamil Nadu")
        self.assertEqual((m["status"], m["rule"], m["ids"]), ("MATCHED", "EXACT_NAME_SAME_PARENT", [610]))
        m = self.ref.match("KANCHIPURAM", parent="Tamil Nadu")
        self.assertEqual((m["status"], m["rule"]), ("MATCHED", "OFFICIAL_ALTERNATE_NAME"))
        m = self.ref.match("Kancheepuram  District", parent="Tamil Nadu")
        self.assertEqual(m["status"], "CANDIDATE")                                       # similarity never certifies
        self.assertEqual(self.ref.match("Pratapgarh")["status"], "AMBIGUOUS")            # same name, two parents
        self.assertEqual(self.ref.match("Pratapgarh", parent="Rajasthan")["ids"], [1])
        self.assertEqual(self.ref.match("Zzzz", parent="Tamil Nadu")["status"], "UNRESOLVED")
        self.assertEqual(norm("Trichy-North"), norm("TRICHY  NORTH"))


class UnitSeriesTests(unittest.TestCase):
    def rec(self, state, doc, year, d, u):
        return {"state": state, "source_doc_id": doc, "assessment_year": str(year), "duplicate_status": "PRIMARY",
                "m7_district_key": d, "m7_unit_key": u}

    def test_unit_systems_are_not_merged(self):
        recs = [self.rec("Tamil Nadu", f"CGWB-BLOCK-{y}", y, "ARIYALUR", f"F{i}") for y in (2020, 2022) for i in range(10)]
        recs += [self.rec("Tamil Nadu", f"CGWB-BLOCK-{y}", y, "ARIYALUR", f"T{i}") for y in (2023, 2024) for i in range(3)]
        recs += [self.rec("Tamil Nadu", "TN-2024", 2024, "ARIYALUR", f"F{i}") for i in range(10)]
        s = aur.series_of(recs)
        self.assertEqual(s[("Tamil Nadu", "CGWB_NATIONAL_LIST", 2020)], s[("Tamil Nadu", "CGWB_NATIONAL_LIST", 2022)])
        self.assertNotEqual(s[("Tamil Nadu", "CGWB_NATIONAL_LIST", 2022)], s[("Tamil Nadu", "CGWB_NATIONAL_LIST", 2023)])
        self.assertTrue(s[("Tamil Nadu", "STATE_GWRA_REPORT", 2024)].startswith("STATE_GWRA_REPORT"))
        self.assertNotEqual(aur.unit_ref_id("Tamil Nadu", "A", "D1", "U"), aur.unit_ref_id("Tamil Nadu", "A", "D2", "U"))

    def test_unit_definition_sentences(self):
        ev = [{"doc_id": "MP", "text": "assessment units (313 administrative blocks and 4 urban areas)"},
              {"doc_id": "TN", "text": "1202 assessment units (firkas), 392 units"}]
        k = aur.stated_types(ev)
        self.assertEqual(k["MP"], {"BLOCK", "URBAN"})
        self.assertEqual(k["TN"], {"FIRKA"})


class TlsFingerprintTests(unittest.TestCase):
    def test_der_fingerprint_of_pem(self):
        import base64
        import hashlib
        der = b"\x30\x03\x02\x01\x01"
        pem = b"-----BEGIN CERTIFICATE-----\n" + base64.b64encode(der) + b"\n-----END CERTIFICATE-----\n"
        self.assertEqual(pem_der_sha256(pem), hashlib.sha256(der).hexdigest())



class CorrectionTaskTests(unittest.TestCase):
    """M6/M7 correction: series compatibility and the corrected India-WRIS crosswalk rules."""

    def test_series_compatibility_never_transfers_labels_and_separates_firka_from_taluk(self):
        import level4_geography.prepare_mapping_readiness as pmr

        def u(series, d, n, typ="", eq=""):
            return {"unit_ref_id": f"{series}|{d}|{n}", "state": "Tamil Nadu", "unit_series": series,
                    "district_key": d, "unit_key": n, "unit_type_as_published": typ, "unit_equivalence": eq}
        units = [u("STATE[2024-2025]", "D", "KADAMBATHUR", "FIRKA"), u("STATE[2024-2025]", "D", "X", "FIRKA"),
                 u("NAT[2023-2025]", "D", "KADAMBATHUR", eq="TALUK_BY_NAME_AND_COUNT_EVIDENCE_TYPE_NOT_PRINTED")]
        pairs, links = pmr.series_compatibility(units)
        self.assertEqual(pairs[0]["compatibility"], "INCOMPATIBLE_DIFFERENT_UNIT_SYSTEM")
        self.assertTrue(pairs[0]["label_transfer"].startswith("NOT_ALLOWED"))
        self.assertEqual(links[0]["relation"], "SAME_NAME_DIFFERENT_UNIT_SYSTEM_NOT_THE_SAME_AREA")

    def test_wris_certifies_only_official_alternates_and_records_out_of_state(self):
        import csv
        import json
        import tempfile
        from level4_geography.src.wris_crosswalk_review import review
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            cross = root / "p/crosswalks"
            cross.mkdir(parents=True)
            (root / "p/district_boundaries").mkdir(parents=True)
            feat = {"type": "Feature", "properties": {"aquaviz_state": "Tamil Nadu", "dist_lgd": 590,
                                                      "dtname": "Thiruvarur", "d_pan_name": "Tiruvarur"}}
            (root / "p/district_boundaries/bm_district_current_4326.geojson").write_text(
                '{"type":"FeatureCollection","features":[\n' + json.dumps(feat, separators=(",", ":")) + "\n]}\n",
                encoding="utf-8")
            cols = ["state", "india_wris_statecode", "india_wris_district_id", "india_wris_district_name",
                    "lgd_district_code", "lgd_district_name", "match_rule", "match_status", "match_evidence",
                    "candidate_lgd_codes"]
            rows = [["Tamil Nadu", "22", "1", "Tiruvarur", "", "", "CANDIDATE_REVIEW", "CANDIDATE", "", "590 589"],
                    ["Tamil Nadu", "22", "2", "Nilgiris", "", "", "CANDIDATE_REVIEW", "CANDIDATE", "", "587"],
                    ["Madhya Pradesh", "12", "3", "Rajnandgaon", "", "", "", "UNRESOLVED", "", ""]]
            with (cross / "india_wris_district_crosswalk.csv").open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(cols)
                w.writerows(rows)
            with (cross / "lgd_districts.csv").open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["lgd_district_code", "district_name"])
                w.writerows([["590", "Thiruvarur"], ["589", "Thiruvallur"], ["587", "The Nilgiris"]])
            with (cross / "assessment_unit_district_crosswalk.csv").open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["state", "district_as_published", "lgd_district_code", "parent_district_status", "unit_series"])
            oos = root / "r/administrative_references/lgd/districts_out_of_scope"
            oos.mkdir(parents=True)
            (oos / "state_22.json").write_text(json.dumps([{"districtNameEnglish": "Rajnandgaon", "districtCode": 388}]),
                                               encoding="utf-8")
            out, _ = review(root, {"storage": {"processed_dir": "p", "raw_dir": "r"}})
            st = {r["india_wris_district_name"]: r for r in out}
            self.assertEqual((st["Tiruvarur"]["corrected_match_status"], st["Tiruvarur"]["corrected_lgd_district_code"]),
                             ("CERTIFIED", "590"))
            self.assertEqual(st["Nilgiris"]["corrected_match_status"], "CANDIDATE")       # similarity never certifies
            self.assertEqual(st["Rajnandgaon"]["corrected_match_status"], "OUT_OF_STATE_DISCREPANCY")
            self.assertEqual(st["Rajnandgaon"]["corrected_lgd_district_code"], "")         # not moved


if __name__ == "__main__":
    unittest.main()
