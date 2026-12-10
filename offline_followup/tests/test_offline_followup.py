"""Offline tests: OCR page detection, unit-type evidence grades, label review verdicts, forecasting leakage rules."""
from __future__ import annotations

import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from offline_followup import forecasting as fc
from offline_followup import label_review as lr
from offline_followup import ocr_plan, unit_identity as ui
from offline_followup.common import decimals, parse_publication_date


def lab(rid, state="Rajasthan", year="2025", district="BUNDI", unit="KESHORAI PATAN", cat="Semi-Critical",
        orig=None, stage="", ext="", res="", utype="", doc="RJ-2025", dup="PRIMARY", pub="CGWB repository posting date 07 May,2026"):
    return {"record_id": rid, "state": state, "assessment_year": year, "district": district,
            "assessment_unit_name": unit, "assessment_unit_type": utype, "official_category": cat,
            "category_original": orig or cat, "stage_of_extraction_pct": stage,
            "annual_groundwater_extraction": ext, "annual_extractable_resource": res, "source_doc_id": doc,
            "source_page_or_table": "PDF page 1", "source_url": "", "original_record": "row text", "flags": "",
            "duplicate_status": dup, "source_publication_date": pub}


class Common(unittest.TestCase):
    def test_publication_date_and_decimals(self):
        self.assertEqual(parse_publication_date("CGWB repository posting date 20 Feb,2024"), date(2024, 2, 20))
        self.assertIsNone(parse_publication_date("Exact issue date unverified"))
        self.assertEqual(decimals("70"), 0)
        self.assertEqual(decimals("6004.5"), 1)
        self.assertIsNone(decimals("n/a"))


class OcrPlan(unittest.TestCase):
    def test_blank_pages_and_ranges(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "page_0001.txt").write_text("Table 1 Block Category Safe " * 3, encoding="utf-8")
            (p / "page_0002.txt").write_text("  \n\f ", encoding="utf-8")
            (p / "page_0003.txt").write_text("12", encoding="utf-8")          # too little text: scanned
            # page 4 missing from the cache entirely
            self.assertEqual(ocr_plan.pages_without_text(p, 4), [2, 3, 4])
        self.assertEqual(ocr_plan.ranges([2, 3, 4, 7, 9, 10]), "2-4,7,9-10")

    def test_priority_rules(self):
        base = {"kind": "state_report", "coverage": "Odisha", "extraction_status": "NO_UNIT_TABLE_FOUND",
                "assessment_year": "2025"}
        self.assertEqual(ocr_plan.priority(base)[0], "P1")
        self.assertEqual(ocr_plan.priority(base | {"extraction_status": "EXTRACTED"})[0], "P2")
        self.assertEqual(ocr_plan.priority(base | {"coverage": "Kerala", "extraction_status": "EXTRACTED"})[0], "P3")
        self.assertEqual(ocr_plan.priority(base | {"kind": "methodology"})[0], "P4")
        self.assertEqual(ocr_plan.priority(base | {"kind": "national_appendices", "coverage": "India"})[0], "P1")


class UnitIdentity(unittest.TestCase):
    docs = {"RJ-2025": {"types": {"BLOCK", "URBAN_AREA"}, "refs": ["RJ-2025 p.79: 295 blocks + 07 Urban units"]},
            "RJ-2023": {"types": {"BLOCK"}, "refs": ["RJ-2023 p.37: assessment units (Blocks)"]}}
    comp = {("2023", "Rajasthan"): {"official_unit_type": "BLOCK", "source_document": "PNM1141", "source_page": "205"}}

    def test_grades(self):
        a = ui.resolve(lab("a", utype="BLOCK"), None, None, self.docs, self.comp)
        self.assertEqual((a["resolved_unit_type"], a["evidence_grade"]), ("BLOCK", "A"))
        b = ui.resolve(lab("b", year="2023", doc="RJ-2023"), None, None, self.docs, self.comp)
        self.assertEqual((b["resolved_unit_type"], b["evidence_grade"]), ("BLOCK", "B"))
        c = ui.resolve(lab("c", year="2023", doc="CGWB-BLOCK-2023"), None, None, self.docs, self.comp)
        self.assertEqual((c["resolved_unit_type"], c["evidence_grade"]), ("BLOCK", "C"))
        n = ui.resolve(lab("n", year="2017", doc="X"), None, None, self.docs, self.comp)
        self.assertEqual((n["resolved_unit_type"], n["evidence_grade"]), ("NOT_RECOVERED", "-"))

    def test_urban_units_are_never_blocks(self):
        u = ui.resolve(lab("u", unit="KOTA_URBAN", utype="BLOCK"), None, None, self.docs, self.comp)
        self.assertEqual(u["resolved_unit_type"], "URBAN_AREA")
        self.assertIn("URBAN_NAMED_UNIT_NOT_TYPED_BLOCK_PRINTED", u["flags"])
        r = ui.resolve(lab("r", unit="KOTA_URBAN", year="2023", doc="CGWB-BLOCK-2023"), None, None, self.docs, self.comp)
        self.assertEqual(r["resolved_unit_type"], "URBAN_AREA_REVIEW")

    def test_no_official_gec_id_is_invented_and_lgd_link_must_match_type(self):
        xw = {"official_unit_type": "BLOCK", "unit_type_basis": "NATIONAL_COMPILATION_STATEMENT",
              "official_unit_id": "637", "official_unit_id_type": "LGD_BLOCK", "identity_status": "IDENTITY_VERIFIED",
              "district_lgd_code": "94"}
        ok = ui.resolve(lab("i", year="2023", doc="CGWB-BLOCK-2023"), xw, None, self.docs, self.comp)
        self.assertEqual((ok["official_gec_unit_id"], ok["gec_unit_id_status"]), ("", "NOT_PUBLISHED_IN_SOURCE"))
        self.assertEqual(ok["admin_link_valid_for_type"], "YES")
        bad = ui.resolve(lab("j", unit="KOTA_URBAN", year="2023", doc="CGWB-BLOCK-2023"), xw, None, self.docs, self.comp)
        self.assertEqual(bad["admin_link_valid_for_type"], "NO")
        self.assertIn("ADMIN_LINK_TYPE_MISMATCH", bad["flags"])
        self.assertIn("M7_TYPE_DIFFERS(BLOCK)", bad["flags"])

    def test_taluk_and_firka_stay_distinct(self):
        comp = {("2023", "Tamil Nadu"): {"official_unit_type": "TALUK", "source_document": "N", "source_page": "1"}}
        t = ui.resolve(lab("t", state="Tamil Nadu", year="2023", doc="CGWB-BLOCK-2023"), None, None, {}, comp)
        f = ui.resolve(lab("f", state="Tamil Nadu", year="2024", doc="TN-2024", utype="FIRKA"), None, None, {}, comp)
        self.assertEqual((t["resolved_unit_type"], f["resolved_unit_type"]), ("TALUK", "FIRKA"))
        cov = ui.coverage([t, f])
        self.assertEqual({c["resolved_unit_type"] for c in cov}, {"TALUK", "FIRKA"})


class LabelReview(unittest.TestCase):
    def test_official_boundaries(self):
        self.assertEqual(lr.class_interval(69.0, 70.0), {"Safe"})                       # 70 is Safe
        self.assertEqual(lr.class_interval(70.01, 70.4), {"Semi-Critical"})
        self.assertEqual(lr.class_interval(99.0, 100.5), {"Critical", "Over-Exploited"})
        self.assertEqual(lr.class_interval(89.0, 101.0), {"Semi-Critical", "Critical", "Over-Exploited"})

    def test_rounded_integer_stage_is_consistent_after_recomputation(self):
        r = lab("x", stage="70", ext="1998", res="2845", cat="Semi-Critical")       # RJ-2025 Chohtan figures
        out = lr.stage_category_items([r])
        self.assertEqual(out[0]["verdict"], "CONSISTENT_AFTER_RECOMPUTATION")
        self.assertEqual(r["official_category"], "Semi-Critical")                     # never changed

    def test_printed_stage_contradicts_category(self):
        r = lab("y", year="2023", stage="339.37", ext="19026.8", res="5606.5", cat="Semi-Critical", orig="SC")
        self.assertEqual(lr.stage_category_items([r])[0]["verdict"], "PRINTED_STAGE_CONTRADICTS_PRINTED_CATEGORY")

    def test_arithmetic_mismatch_category_unaffected(self):
        r = lab("z", state="Odisha", stage="45.34", ext="1327.06", res="2289.77", cat="Safe")
        out = lr.arithmetic_items([r])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["verdict"], "CATEGORY_UNAFFECTED")

    def test_conflict_group_evidence_favours_stage_supported_category(self):
        a = lab("a", year="2023", doc="CGWB-BLOCK-2023", cat="Over-Exploited", district="Jalor", unit="Sayla")
        b = lab("b", year="2023", doc="RJ-2023", cat="Semi-Critical", orig="SC", district="JALOR", unit="SAYLA",
                stage="339.37", ext="19026.8", res="5606.5")
        out = lr.conflict_groups([a, b])
        self.assertEqual({r["verdict"] for r in out}, {"EVIDENCE_FAVOURS:Over-Exploited"})
        self.assertEqual((a["official_category"], b["official_category"]), ("Over-Exploited", "Semi-Critical"))

    def test_conflict_without_stage_is_unresolved(self):
        a = lab("a", cat="Safe")
        b = lab("b", cat="Critical", doc="CGWB-BLOCK-2025")
        self.assertEqual({r["verdict"] for r in lr.conflict_groups([a, b])}, {"UNRESOLVED"})

    def test_near_threshold_ambiguous_when_interval_straddles(self):
        r = lab("n", stage="90", ext="9", res="10", cat="Semi-Critical")             # 8.5/10.5 .. 9.5/9.5 straddles 90
        self.assertEqual(lr.threshold_items([r])[0]["verdict"], "ROUNDING_AMBIGUOUS")

    def test_district_variants(self):
        recs = [lab("1", district="AGAR MALWA"), lab("2", district="Agar Malwa"), lab("3", district="Agar-Malwa")]
        out = lr.district_variants(recs, {"1": "667", "2": "667", "3": "667"})
        self.assertEqual(out[0]["verdict"], "SAME_LGD_DISTRICT_VERIFIED")
        self.assertEqual(out[0]["difference"], "CASE_SPACING_OR_PUNCTUATION")
        out = lr.district_variants(recs, {"1": "667", "2": "668"})
        self.assertEqual(out[0]["verdict"], "DIFFERENT_LGD_CODES_REVIEW")


class Forecasting(unittest.TestCase):
    def ident(self, rid, year, utype="BLOCK", link="637", status="IDENTITY_VERIFIED"):
        return {"record_id": rid, "state": "Rajasthan", "assessment_year": str(year), "resolved_unit_type": utype,
                "district_as_published": "Bundi", "unit_name_as_published": "Keshorai Patan",
                "admin_link_valid_for_type": "YES" if link else "NO", "admin_link_type": "LGD_BLOCK",
                "admin_link_id": link, "identity_status": status, "district_lgd_code": "94"}

    def test_cutoff_and_window(self):
        self.assertEqual(fc.cutoff(2025), date(2024, 3, 31))
        self.assertEqual(fc.cutoff(2025, 24), date(2023, 3, 31))
        self.assertEqual(fc.feature_window(2022), (date(2020, 4, 1), date(2021, 3, 31)))
        self.assertEqual(fc.shift_months(date(2024, 3, 31), 1), date(2024, 2, 29))

    def _rows(self):
        labels = {"r20": lab("r20", year="2020", doc="CGWB-BLOCK-2020", cat="Safe"),
                  "r22": lab("r22", year="2022", doc="CGWB-BLOCK-2022", cat="Safe"),
                  "r23": lab("r23", year="2023", doc="RJ-2023", cat="Semi-Critical"),
                  "r24": lab("r24", year="2024", doc="CGWB-BLOCK-2024", cat="Semi-Critical"),
                  "r25": lab("r25", year="2025", doc="RJ-2025", cat="Over-Exploited")}
        published = {"CGWB-BLOCK-2020": date(2023, 6, 7), "CGWB-BLOCK-2022": date(2023, 6, 7),
                     "RJ-2023": date(2024, 2, 20), "CGWB-BLOCK-2024": date(2025, 1, 10), "RJ-2025": date(2026, 5, 7)}
        ident = [self.ident(k, int(k[1:]) + 2000) for k in labels]
        return fc.build_rows(ident, labels, published, open_review_ids=set())

    def test_eligibility_and_persistence_uses_only_posted_labels(self):
        rows = {r["record_id"]: r for r in self._rows()}
        self.assertIn("ENV_WINDOW_BEFORE_DATA_START", rows["r20"]["exclusion_reasons"])
        self.assertEqual(rows["r22"]["eligible"], "YES")
        # target 2025, cutoff 2024-03-31: 2023 label posted 2024-02-20 is known; 2024 label (posted 2025) is not
        self.assertEqual((rows["r25"]["persistence_prior_year"], rows["r25"]["persistence_prior_label"]),
                         (2023, "Semi-Critical"))
        # target 2023, cutoff 2022-03-31: 2020/2022 labels posted only in June 2023 -> no prior known
        self.assertEqual(rows["r23"]["persistence_prior_label"], "")

    def test_temporal_split_excludes_labels_not_posted_by_cutoff(self):
        rows = [r for r in self._rows() if r["eligible"] == "YES"]
        tr, te, late = fc.temporal_split(rows, 2025)
        self.assertEqual({rows[i]["target_year"] for i in tr}, {2022, 2023})
        self.assertEqual({rows[i]["target_year"] for i in late}, {2024})
        self.assertEqual({rows[i]["target_year"] for i in te}, {2025})

    def test_checks_refuse_leakage_and_mixed_types(self):
        rows = [r for r in self._rows() if r["eligible"] == "YES"]
        self.assertEqual(fc.check_rows(rows, ["gwl_mean_depth_m"]), [])
        self.assertTrue(fc.check_rows(rows, ["stage_of_extraction_pct"]))
        self.assertTrue(fc.check_rows(rows, [], {rows[0]["record_id"]: [date(2030, 1, 1)]}))
        mixed = rows + [dict(rows[0], unit_type="FIRKA")]
        self.assertTrue(any("mixed" in p for p in fc.check_rows(mixed)))

    def test_open_review_items_and_review_types_are_excluded(self):
        labels = {"a": lab("a", year="2023", doc="RJ-2023"), "b": lab("b", year="2023", doc="RJ-2023")}
        ident = [self.ident("a", 2023), self.ident("b", 2023, utype="URBAN_AREA_REVIEW")]
        rows = {r["record_id"]: r for r in fc.build_rows(ident, labels, {"RJ-2023": date(2024, 2, 20)}, {"a"})}
        self.assertIn("OPEN_LABEL_REVIEW_ITEM", rows["a"]["exclusion_reasons"])
        self.assertIn("UNIT_TYPE_URBAN_AREA_REVIEW", rows["b"]["exclusion_reasons"])

    def test_spatio_temporal_split_has_no_district_overlap(self):
        rows = []
        for i in range(20):
            for y in (2022, 2023, 2025):
                rows.append({"record_id": f"{i}-{y}", "target_year": y, "district_group": f"D{i % 7}",
                             "label_posted": {2022: "2023-06-07", 2023: "2024-02-20", 2025: "2026-05-07"}[y]})
        tr, te = fc.spatio_temporal_split(rows, 2025, k=3, fold=1)
        self.assertTrue(te and tr)
        self.assertFalse({rows[i]["district_group"] for i in tr} & {rows[i]["district_group"] for i in te})


if __name__ == "__main__":
    unittest.main()
