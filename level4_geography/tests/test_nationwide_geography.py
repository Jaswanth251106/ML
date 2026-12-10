"""Tests of the nationwide M7 extension (level4_geography/nationwide). Synthetic LGD/Bharat Maps fixtures only.
    .venv\\Scripts\\python.exe -m unittest level4_geography.tests.test_nationwide_geography -v
"""
from __future__ import annotations

import csv
import unittest
from pathlib import Path

from level4_labels.nationwide.states import match_state
from level4_geography.nationwide import build as B
from level4_geography.nationwide import unit_types as UT
from level4_geography.src.geographic_matcher import Reference

ROOT = Path(__file__).resolve().parents[2]

NOTE = """      Total             6553   4510    68.82   ...
Blocks- Arunachal Pradesh, Assam,Bihar, Haryana, Andaman & Nicobar
Island,Jammu & Kashmir
Taluks- Goa,   Gujarat, Karnataka, Maharashtra,Tamil Nadu, Puducherry
Mandals- Andhra Pradesh, Telangana
District- Dadra & Nagar Haveli, Daman & Diu
Valley- Himachal Pradesh
Firka- Tamil Nadu Region- Puducherry
UT- Chandigarh
Tehsil- Delhi *West Bengal- The Ground Water Resource Assessment as on 2013 has been considered
                                         213
"""

LGD = {"states": [{"stateCode": 6, "stateNameEnglish": "Haryana"}],
       "districts": {6: [{"districtCode": 61, "districtNameEnglish": "Karnal"},
                         {"districtCode": 62, "districtNameEnglish": "Panipat"}]},
       "blocks": {61: [{"blockCode": 1001, "blockNameEnglish": "Gharaunda"},
                       {"blockCode": 1002, "blockNameEnglish": "Nilokheri"},
                       {"blockCode": 1003, "blockNameEnglish": "Rajgarh"}],
                  62: [{"blockCode": 1004, "blockNameEnglish": "Israna"},
                       {"blockCode": 1005, "blockNameEnglish": "Madlauda"}]},
       "subdistricts": {61: [{"subdistrictCode": 501, "subdistrictNameEnglish": "Karnal"}]}, "source": {}}


def record(name, district="Karnal", year="2024"):
    return {"record_id": f"X:p1:l{abs(hash(name)) % 999}", "assessment_year": year, "state_name": "Haryana",
            "state_lgd_code": "6", "district_name": district, "assessment_unit_name_original": name}


class Fixture:
    @classmethod
    def setUpClass(cls):
        bm_block = {1002: [{"attributes": {"block_name": "NILOKHERI BLOCK", "Dist_LGD": 61}}]}
        cls.dref = B.district_refs(LGD, {}, {})
        cls.bref = {6: B.unit_ref(LGD, "blocks", [61, 62], bm_block)}
        cls.sref = {6: B.unit_ref(LGD, "subdistricts", [61, 62])}

    def m(self, name, utype="BLOCK", district="Karnal"):
        return B.match_record(record(name, district), 6, utype, self.dref, self.bref, self.sref, LGD)


class UnitTypes(unittest.TestCase):
    def test_note_parsed_for_every_label(self):
        m, ev = UT.parse(["header", NOTE], match_state)
        self.assertEqual(ev["page"], 2)
        self.assertEqual(m["Assam"], "BLOCK")
        self.assertEqual(m["Andaman And Nicobar Islands"], "BLOCK")            # 'Island' singular
        self.assertEqual(m["Gujarat"], "TALUK")
        self.assertEqual(m["Telangana"], "MANDAL")
        self.assertEqual(m["The Dadra And Nagar Haveli And Daman And Diu"], "DISTRICT")
        self.assertEqual(m["Himachal Pradesh"], "VALLEY")
        self.assertEqual(m["Puducherry"], "REGION")
        self.assertEqual(m["Delhi"], "TEHSIL")                                # footnote after '*' ignored
        self.assertEqual(m["Tamil Nadu"], "FIRKA")                            # later label wins; both are recorded
        self.assertNotIn("West Bengal", m)


class Identity(Fixture, unittest.TestCase):
    def test_exact_block_in_verified_district(self):
        o = self.m("GHARAUNDA")
        self.assertEqual((o["identity_status"], o["official_unit_id"], o["official_unit_id_type"]),
                         ("IDENTITY_VERIFIED", 1001, "LGD_BLOCK"))
        self.assertEqual(o["district_identity_status"], "IDENTITY_VERIFIED")

    def test_official_alternate_name(self):
        o = self.m("Nilokheri Block")
        self.assertEqual((o["identity_status"], o["unit_match_method"]), ("IDENTITY_VERIFIED", "OFFICIAL_ALTERNATE_NAME"))

    def test_fuzzy_never_certifies(self):
        o = self.m("Ramgarh")                                                 # one letter from Rajgarh
        self.assertEqual(o["identity_status"], "CANDIDATE")
        self.assertEqual(o["official_unit_id"], "")

    def test_name_in_other_district_is_candidate_only(self):
        o = self.m("Israna", district="Karnal")
        self.assertEqual((o["identity_status"], o["unit_match_method"]), ("CANDIDATE", "EXACT_NAME_OTHER_DISTRICT"))

    def test_unverified_district_never_certifies(self):
        o = self.m("Gharaunda", district="Unknownpur")
        self.assertEqual(o["district_identity_status"], "UNRESOLVED")
        self.assertEqual(o["identity_status"], "CANDIDATE")

    def test_taluk_uses_subdistricts_not_blocks(self):
        o = self.m("Karnal", utype="TALUK")
        self.assertEqual((o["official_unit_id_type"], o["official_unit_id"]), ("LGD_SUBDISTRICT", 501))
        self.assertEqual(self.m("Gharaunda", utype="TALUK")["identity_status"], "UNRESOLVED")

    def test_district_unit(self):
        o = self.m("Panipat", utype="DISTRICT")
        self.assertEqual((o["official_unit_id_type"], o["official_unit_id"]), ("LGD_DISTRICT", 62))

    def test_firka_and_valley_have_no_lgd_identity(self):
        for t in ("FIRKA", "VALLEY", "ISLAND"):
            o = self.m("Gharaunda", utype=t)
            self.assertEqual(o["identity_status"], "UNIT_AS_PUBLISHED_PARENT_VERIFIED")
            self.assertEqual(o["official_unit_id"], "")

    def test_same_name_twice_in_district_is_ambiguous(self):
        R = Reference()
        R.add(1, "Rampur", parent=9)
        R.add(2, "RAMPUR", parent=9)
        self.assertEqual(R.match("Rampur", parent=9)["status"], "AMBIGUOUS")


class Geometry(unittest.TestCase):
    def base(self, **kw):
        o = {"district_lgd_code": 61, "identity_status": "IDENTITY_VERIFIED", "official_unit_id_type": "LGD_BLOCK",
             "official_unit_id": 1001, "official_unit_type": "BLOCK", "review_reason": "", "state": "Haryana",
             "assessment_year": 2024, "assessment_series": "S", "state_lgd_code": 6, "identity_origin": "NATIONWIDE"}
        o.update(kw)
        return o

    def run_geom(self, o, bm_block, new_blocks=None, validity=None, dist_units=None):
        B.geometry(o, bm_block, {}, validity or {}, {}, new_blocks or {}, dist_units or {}, {6: [61, 62]})
        return o

    def poly(self, dist=61):
        return {1001: [{"attributes": {"Dist_LGD": dist}, "geojson_file": "x.geojson"}]}

    def test_certified_when_no_change_evidence(self):
        v = {("BM_BLOCK_2017", "1001"): {"valid": "YES", "reason": "", "share_inside_district_pct": "99.9"}}
        self.assertEqual(self.run_geom(self.base(), self.poly(), validity=v)["geometry_status"], "GEOMETRY_CERTIFIED")

    def test_new_block_in_district_means_review(self):
        v = {("BM_BLOCK_2017", "1001"): {"valid": "YES", "reason": "", "share_inside_district_pct": "100"}}
        o = self.run_geom(self.base(), self.poly(), new_blocks={61: ["Newblock"]}, validity=v)
        self.assertEqual((o["geometry_status"], o["geometry_temporal_risk"]), ("GEOMETRY_REVIEW", "MEDIUM"))

    def test_moved_block_means_review(self):
        v = {("BM_BLOCK_2017", "1001"): {"valid": "YES", "reason": "", "share_inside_district_pct": "100"}}
        self.assertEqual(self.run_geom(self.base(), self.poly(dist=62), validity=v)["geometry_status"], "GEOMETRY_REVIEW")

    def test_unchecked_validity_is_not_certified(self):
        self.assertEqual(self.run_geom(self.base(), self.poly())["geometry_status"], "GEOMETRY_REVIEW")

    def test_missing_boundary(self):
        self.assertEqual(self.run_geom(self.base(), {})["geometry_status"], "GEOMETRY_UNAVAILABLE_BLOCK_NOT_IN_2017_LAYER")

    def test_subdistrict_has_no_polygon(self):
        o = self.run_geom(self.base(official_unit_id_type="LGD_SUBDISTRICT", official_unit_type="TALUK"), {})
        self.assertEqual(o["geometry_status"], "GEOMETRY_UNAVAILABLE_NO_OFFICIAL_SUBDISTRICT_POLYGON")

    def test_identity_not_verified_gets_no_geometry(self):
        o = self.run_geom(self.base(identity_status="CANDIDATE"), self.poly())
        self.assertEqual(o["geometry_status"], "GEOMETRY_UNAVAILABLE_IDENTITY_NOT_VERIFIED")

    def test_m7_upgrade_only_for_type_reason_and_low_risk(self):
        m7 = {"overall_status": "HISTORICAL_GEOMETRY_REVIEW", "historical_compatibility": "LOW",
              "exact_unresolved_reason": "block equivalence of the assessment unit only probable (unit type not printed in this series)",
              "geometry_identity": "LGD block 1", "geometry_source_year": "2017"}
        o = self.run_geom(self.base(_m7=dict(m7), identity_origin="M7"), {})
        self.assertEqual(o["geometry_status"], "GEOMETRY_CERTIFIED")
        self.assertIn("UPGRADED_FROM_M7", o["review_reason"])
        o = self.run_geom(self.base(_m7=dict(m7, historical_compatibility="MEDIUM"), identity_origin="M7"), {})
        self.assertEqual(o["geometry_status"], "GEOMETRY_REVIEW")
        o = self.run_geom(self.base(_m7=dict(m7), identity_origin="M7", official_unit_type="FIRKA"), {})
        self.assertEqual(o["geometry_status"], "GEOMETRY_REVIEW")

    def test_district_units_need_full_cover(self):
        o = self.base(official_unit_id_type="LGD_DISTRICT", official_unit_id=61, official_unit_type="DISTRICT")
        bm_d = {61: [{"attributes": {"year_stat": "2011_c"}, "geojson_file": "d.geojson"}]}
        B.geometry(o, {}, bm_d, {}, {}, {}, {("Haryana", 2024, "S"): {61}}, {6: [61, 62]})
        self.assertEqual(o["geometry_status"], "GEOMETRY_REVIEW")
        o = self.base(official_unit_id_type="LGD_DISTRICT", official_unit_id=61, official_unit_type="DISTRICT")
        B.geometry(o, {}, bm_d, {}, {}, {}, {("Haryana", 2024, "S"): {61, 62}}, {6: [61, 62]})
        self.assertEqual(o["geometry_status"], "GEOMETRY_CERTIFIED")


class Linkage(unittest.TestCase):
    def test_district_only_is_declared(self):
        o = {"state": "Bihar", "geometry_status": "GEOMETRY_UNAVAILABLE_NO_OFFICIAL_SUBDISTRICT_POLYGON",
             "district_identity_status": "IDENTITY_VERIFIED"}
        B.linkage(o, {"Madhya Pradesh"})
        self.assertEqual(o["rainfall_aggregation"], "DISTRICT_LEVEL_ONLY_DECLARED_APPROXIMATION")
        self.assertTrue(o["environmental_data_collected_for_state"].startswith("NO"))


class Isolation(unittest.TestCase):
    def test_nationwide_storage_is_separate_from_m7(self):
        import json
        cfg = json.loads((ROOT / "config" / "geography_nationwide_config.json").read_text(encoding="utf-8"))
        m7 = json.loads((ROOT / "config" / "geography_four_state_config.json").read_text(encoding="utf-8"))
        for k in ("raw_dir", "processed_dir", "audit_dir", "checkpoint"):
            self.assertNotEqual(cfg["storage"][k], m7["storage"][k])
        self.assertTrue(cfg["storage"]["raw_dir"].startswith("data/raw/geography/nationwide"))

    def test_no_collector_checkpoint_referenced(self):
        for p in (ROOT / "level4_geography" / "nationwide").glob("*.py"):
            t = p.read_text(encoding="utf-8")
            for forbidden in ("groundwater.sqlite", "rainfall.sqlite", "et.sqlite", "geographic_references.sqlite"):
                self.assertNotIn(forbidden, t)


@unittest.skipUnless((ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv").is_file(), "not built")
class RealOutputs(unittest.TestCase):
    def test_every_certified_geometry_has_verified_identity(self):
        with open(ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["geometry_status"] == "GEOMETRY_CERTIFIED":
                    self.assertEqual(r["identity_status"], "IDENTITY_VERIFIED", r["record_id"])

    def test_tamil_nadu_firka_never_gets_block_or_taluk_id(self):
        with open(ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["state"] == "Tamil Nadu" and r["official_unit_type"] == "FIRKA":
                    self.assertNotEqual(r["geometry_status"], "GEOMETRY_CERTIFIED")

    def test_printed_firka_is_never_retyped_by_the_compilation_statement(self):
        """Regression: the TN 2024/2025 state-report firkas must not take the compilation's TALUK statement."""
        n = 0
        with open(ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["unit_type_published"] == "FIRKA":
                    n += 1
                    self.assertEqual(r["official_unit_type"], "FIRKA", r["record_id"])
                    self.assertEqual(r["unit_type_basis"], "PRINTED_IN_RECORD_SOURCE")
                    self.assertNotIn(r["official_unit_id_type"], ("LGD_BLOCK", "LGD_SUBDISTRICT"), r["record_id"])
        self.assertEqual(n, 2400)


if __name__ == "__main__":
    unittest.main()
