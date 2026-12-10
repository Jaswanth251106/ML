"""Offline tests (small fixtures): urban-unit overlay, OCR workflow, forecasting timeline/eligibility/leakage."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from offline_followup import feature_eligibility as fe
from offline_followup import forecasting as fc
from offline_followup import ocr_workflow as ow
from offline_followup import run_ocr
from offline_followup import urban_units as uu


def ident(rid, name, year="2025", doc="RJ-2025", state="Rajasthan", district="KOTA", m7="BLOCK", printed="",
          link="", dup="PRIMARY", lgd="128"):
    return {"record_id": rid, "state": state, "assessment_year": year, "source_doc_id": doc,
            "source_page_or_table": "PDF page 1", "district_as_published": district, "district_lgd_code": lgd,
            "unit_name_as_published": name, "m7_unit_type": m7, "unit_type_printed": printed, "admin_link_id": link,
            "admin_link_type": "LGD_BLOCK" if link else "", "identity_status": "CANDIDATE", "duplicate_status": dup}


def text_root(pages: dict[tuple[str, int], str]) -> tempfile.TemporaryDirectory:
    d = tempfile.TemporaryDirectory()
    for (doc, pg), txt in pages.items():
        p = Path(d.name) / "data/interim/official_groundwater_assessments/text" / doc / f"page_{pg:04d}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return d


REG = [
    {"id": "U-OWN", "doc": "ST-2023", "page": 5, "year": "2023", "state": "Rajasthan", "kind": "URBAN_TABLE",
     "quote": "Urban Cities table", "units": "TABLE"},
    {"id": "U-25T", "doc": "ST-2025", "page": 9, "year": "2025", "state": "Rajasthan", "kind": "URBAN_TABLE",
     "quote": "Urban assessment units and SoE", "units": "TABLE"},
    {"id": "U-MISSING", "doc": "ST-2023", "page": 6, "year": "2023", "state": "Rajasthan", "kind": "COUNT_STATEMENT",
     "quote": "this sentence is not on the page", "units": []},
]
PAGES = {("ST-2023", 5): "Annexure Urban Cities table\n KOTA  KOTA_URBAN  119.2 overexploited\n",
         ("ST-2025", 9): "Table Urban assessment units and SoE\n 1 KOTA KOTA_URBAN 120.1 over_exploited\n",
         ("ST-2023", 6): "nothing relevant"}


class UrbanOverlay(unittest.TestCase):
    def setUp(self):
        self.tmp = text_root(PAGES)
        self.ver = uu.verify_evidence(Path(self.tmp.name), REG)
        uu.CONTRADICTING_ROW_TYPE.clear()
        uu.CONTRADICTING_ROW_TYPE["ST-2025"] = "annexure rows print BLOCK"

    def tearDown(self):
        self.tmp.cleanup()

    def test_quotes_are_checked_against_page_text(self):
        v = {e["id"]: e for e in self.ver}
        self.assertTrue(v["U-OWN"]["quote_found_in_text"])
        self.assertFalse(v["U-MISSING"]["quote_found_in_text"])
        self.assertEqual(v["U-OWN"]["units"], ["KOTA_URBAN"])

    def test_supported_urban_stays_urban_and_block_stays_block(self):
        recs = [ident("u", "KOTA_URBAN", year="2023", doc="ST-2023"), ident("b", "LADPURA", year="2023", doc="ST-2023")]
        ov = uu.build_overlay(recs, self.ver)
        self.assertEqual([o["record_id"] for o in ov], ["u"])                     # block rows get no overlay
        self.assertEqual((ov[0]["evidence_status"], ov[0]["proposed_unit_type"]),
                         ("CONFIRMED_UNIT_LEVEL_SAME_DOCUMENT", "URBAN_AREA"))
        eff = {r["record_id"]: r for r in uu.apply_overlay([dict(r, official_unit_type="BLOCK") for r in recs], ov)}
        self.assertEqual((eff["u"]["effective_unit_type"], eff["b"]["effective_unit_type"]), ("URBAN_AREA", "BLOCK"))

    def test_same_year_list_record_supported(self):
        o = uu.overlay_row(ident("c", "Kota_Urban", year="2023", doc="CGWB-BLOCK-2023"), self.ver)
        self.assertEqual(o["evidence_status"], "SUPPORTED_UNIT_LEVEL_SAME_YEAR")

    def test_suffix_alone_is_not_evidence(self):
        o = uu.overlay_row(ident("r", "Kota_Urban", year="2022", doc="CGWB-BLOCK-2022"), self.ver)
        self.assertEqual((o["evidence_status"], o["proposed_unit_type"]), ("REVIEW_REQUIRED", "UNRESOLVED_REVIEW"))
        self.assertEqual(o["proposed_identity_key"], "")

    def test_conflicting_official_evidence_is_quarantined(self):
        own = uu.overlay_row(ident("q", "KOTA_URBAN", printed="BLOCK", doc="ST-2025"), self.ver)
        lst = uu.overlay_row(ident("l", "KOTA_URBAN", doc="CGWB-BLOCK-2025"), self.ver)
        self.assertEqual({own["proposed_unit_type"], lst["proposed_unit_type"]}, {"QUARANTINED"})

    def test_originals_preserved_and_no_ids_invented(self):
        rec = ident("u", "KOTA_URBAN", year="2023", doc="ST-2023", link="637")
        o = uu.overlay_row(rec, self.ver)
        self.assertEqual((o["original_m7_unit_type"], o["original_official_unit_id"]), ("BLOCK", "637"))
        self.assertEqual(o["official_unit_id_assigned"], "")
        self.assertEqual(o["application_status"], "PROPOSED_NOT_APPLIED")
        self.assertEqual(rec["m7_unit_type"], "BLOCK")                               # input unchanged

    def test_idempotent_and_unknown_types_stay_unresolved(self):
        recs = [dict(ident("u", "KOTA_URBAN", year="2023", doc="ST-2023"), official_unit_type="BLOCK"),
                dict(ident("x", "SOMEWHERE"), official_unit_type="")]
        ov = uu.build_overlay(recs, self.ver)
        once = uu.apply_overlay(recs, ov)
        twice = uu.apply_overlay(once, ov)
        self.assertEqual([r["effective_unit_type"] for r in once], [r["effective_unit_type"] for r in twice])
        self.assertEqual(once[1]["effective_unit_type"], "UNRESOLVED")
        self.assertEqual(json.dumps(uu.build_overlay(recs, self.ver)), json.dumps(ov))          # deterministic

    def test_no_collisions_between_urban_and_block_of_same_city(self):
        recs = [dict(ident("u", "KOTA_URBAN", year="2023", doc="ST-2023"), official_unit_type="BLOCK"),
                dict(ident("b", "KOTA", year="2023", doc="ST-2023"), official_unit_type="BLOCK"),
                dict(ident("d", "KOTA_URBAN", year="2023", doc="ST-2023", dup="DUPLICATE_OF u"), official_unit_type="BLOCK")]
        eff = uu.apply_overlay(recs, uu.build_overlay(recs, self.ver))
        self.assertEqual(uu.collisions(eff), [])
        clash = eff + [dict(eff[1], record_id="b2")]
        self.assertEqual(len(uu.collisions(clash)), 1)

    def test_training_set_refuses_mixed_or_unusable_types(self):
        rows = [{"record_id": "a", "effective_unit_type": "BLOCK"}, {"record_id": "b", "effective_unit_type": "URBAN_AREA"}]
        self.assertTrue(any("mixed" in p for p in uu.training_unit_type_problems(rows)))
        self.assertTrue(uu.training_unit_type_problems([{"record_id": "q", "effective_unit_type": "QUARANTINED"}]))
        self.assertEqual(uu.training_unit_type_problems([rows[0]]), [])


TSV = "\n".join([
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
    "5\t1\t1\t1\t1\t1\t10\t100\t50\t10\t96\tKOTA", "5\t1\t1\t1\t1\t2\t70\t100\t50\t10\t95\tLADPURA",
    "5\t1\t1\t1\t1\t3\t130\t100\t50\t10\t91\t2533.7", "5\t1\t1\t1\t1\t4\t190\t100\t50\t10\t62\t1l9.2",
    "5\t1\t1\t1\t1\t5\t250\t100\t50\t10\t93\tOE",
    "5\t1\t1\t1\t2\t1\t10\t120\t50\t10\t97\tKOTA", "5\t1\t1\t1\t2\t2\t70\t120\t50\t10\t97\tSANGOD",
    "5\t1\t1\t1\t2\t3\t130\t120\t50\t10\t97\t65.10", "5\t1\t1\t1\t2\t4\t190\t120\t50\t10\t97\tsafe",
    "5\t1\t1\t1\t3\t1\t10\t140\t50\t10\t97\tPage", "5\t1\t1\t1\t3\t2\t70\t140\t50\t10\t97\t12",
])
DOC = {"doc_id": "RJ-2023", "coverage": "Rajasthan", "assessment_year": "2023", "sha256": "ab" * 32}


class OcrWorkflow(unittest.TestCase):
    def test_inventory_logic(self):
        self.assertEqual(ow._expand("2-4,9"), [2, 3, 4, 9])
        self.assertEqual(ow.likely_table_pages([10, 40, 41, 90], [42, 50]), [40, 41])
        self.assertEqual(ow.likely_table_pages([10], []), [])                     # unknown, not assumed
        row = {"doc_id": "OD-2025", "page_ranges_needing_ocr": "40-41", "coverage": "Odisha", "assessment_year": "2025",
               "kind": "state_report", "extraction_status": "NO_UNIT_TABLE_FOUND", "pages_needing_ocr": 2}
        m = ow.enrich_manifest([row], {"OD-2025": [42]}, {("Odisha", "2025"): {"national_list_rows": "314"}},
                               {"OD-2025": 0})[0]
        self.assertEqual((m["potentially_missing_records"], m["scanned_pages_adjacent_to_table_pages"]), (314, 2))

    def test_candidates_keep_provenance_and_flag_uncertainty(self):
        c = ow.extract_candidates(ow.parse_tsv(TSV), DOC, page=44, engine_version="5.x")
        self.assertEqual(len(c), 2)                                                    # 'Page 12' is not a row
        oe = c[0]
        self.assertEqual((oe["doc_id"], oe["page"], oe["line_no"], oe["source_sha256"]), ("RJ-2023", 44, 1, "ab" * 32))
        self.assertEqual((oe["unit_name_ocr"], oe["category_ocr"], oe["stage_ocr"]), ("LADPURA", "Over-Exploited", 119.2))
        self.assertIn("CONFUSABLE_CHARACTERS_IN_STAGE", oe["flags"])
        self.assertIn("LOW_CONFIDENCE_STAGE", oe["flags"])
        self.assertEqual((oe["review_status"], oe["approved_label"]), (ow.REVIEW_STATUS, "NO"))
        self.assertTrue(oe["extraction_method"].startswith("OCR"))
        self.assertIn("KOTA LADPURA", oe["ocr_line_text"])

    def test_duplicates_rejected_and_conflicts_flagged(self):
        c = ow.extract_candidates(ow.parse_tsv(TSV), DOC, page=44)
        labels = [{"record_id": "RJ-2023:p60:l1", "state": "Rajasthan", "assessment_year": "2023", "district": "KOTA",
                   "assessment_unit_name": "LADPURA", "official_category": "Over-Exploited"},
                  {"record_id": "RJ-2023:p60:l2", "state": "Rajasthan", "assessment_year": "2023", "district": "Kota",
                   "assessment_unit_name": "Sangod", "official_category": "Semi-Critical"}]
        res = {r["unit_name_ocr"]: r for r in ow.compare_with_labels(c + c[:1], labels)}
        self.assertEqual(res["LADPURA"]["comparison"], "DUPLICATE_WITHIN_OCR_REJECTED")     # last LADPURA is the repeat
        out = ow.compare_with_labels(c, labels)
        self.assertEqual(out[0]["comparison"], "MATCHES_EXISTING_LABEL_REJECTED")
        self.assertEqual(out[1]["comparison"], "CONFLICTS_WITH_EXISTING_LABEL_REVIEW")
        self.assertEqual(ow.compare_with_labels(c, [])[0]["insertable_after_review"], "ONLY_AFTER_MANUAL_VERIFICATION")

    def test_executor_gate_refuses_without_approval_or_tools(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            ok, probs, _ = run_ocr.gate(root, free_mib=8000)
            self.assertFalse(ok)
            self.assertTrue(any("approval" in p for p in probs))
            (root / "config").mkdir()
            outside = root / "elsewhere.exe"
            outside.write_text("x")
            (root / "config/ocr_approval.json").write_text(json.dumps(
                {"approved": True, "approved_by": "operator", "tesseract": str(outside), "pdftoppm": str(outside)}))
            ok, probs, _ = run_ocr.gate(root, free_mib=1000)
            self.assertFalse(ok)
            self.assertTrue(any("inside tools/ocr" in p for p in probs) and any("RAM" in p for p in probs))

    def test_commands_are_built_not_run(self):
        cmd = ow.render_command("pdftoppm.exe", Path("a.pdf"), 7, Path("out/pg"))
        self.assertEqual(cmd[1:5], ["-f", "7", "-l", "7"])
        self.assertEqual(ow.ocr_command("tesseract.exe", Path("i.png"), Path("o"))[-1], "tsv")


class ForecastTiming(unittest.TestCase):
    def test_timeline_is_not_assumed_annual(self):
        labels = [{"state": "Odisha", "assessment_year": y, "source_doc_id": d} for y, d in
                  (("2020", "N20"), ("2022", "N22"), ("2023", "OD23"), ("2023", "N23"))]
        t = fe.assessment_timeline(labels, {"N20": date(2023, 6, 7), "N22": date(2023, 6, 7), "OD23": date(2024, 2, 20),
                                            "N23": date(2025, 1, 10)})["Odisha"]
        self.assertEqual(t["missing_years_between"], [2021])
        self.assertEqual(t["by_year"][2023]["earliest_posting"], "2024-02-20")
        self.assertEqual(fe.next_assessment([2020, 2022, 2023], date(2020, 6, 1)), 2022)
        self.assertIsNone(fe.next_assessment([2020], date(2021, 1, 1)))

    def test_horizon_alternatives(self):
        alts = {a["alternative"]: a for a in fe.horizon_alternatives([2020, 2022, 2023, 2024, 2025])}
        self.assertEqual(alts["H12_RECOMMENDED"]["target_years_with_full_12m_window_after_2020_01_01"], [2022, 2023, 2024, 2025])
        self.assertEqual(alts["H24_STRICT"]["target_years_with_full_12m_window_after_2020_01_01"], [2023, 2024, 2025])

    def test_gwl_cutoff_reference_and_sign(self):
        cut, start = date(2023, 3, 31), date(2022, 4, 1)
        obs = [{"date": date(2022, 5, 1), "value": -8.0, "reference": "DEPTH_BELOW_GROUND_M", "unit": "m",
                "sign_convention": "NEGATIVE_DOWN"},
               {"date": date(2022, 11, 1), "value": -5.0, "reference": "DEPTH_BELOW_GROUND_M", "unit": "m",
                "sign_convention": "NEGATIVE_DOWN"},
               {"date": date(2023, 1, 1), "value": -6.0, "reference": "DEPTH_BELOW_GROUND_M", "unit": "m",
                "sign_convention": "NEGATIVE_DOWN"},
               {"date": date(2023, 3, 1), "value": -7.0, "reference": "DEPTH_BELOW_GROUND_M", "unit": "m",
                "sign_convention": "NEGATIVE_DOWN"}]
        r = fe.gwl_eligibility(obs, cut, start)
        self.assertTrue(r["eligible"])
        self.assertEqual(r["depths_m_positive_down"], [8.0, 5.0, 6.0, 7.0])
        self.assertTrue(r["features"]["seasonal_change"])
        with self.assertRaises(ValueError):
            fe.gwl_eligibility(obs + [dict(obs[0], date=date(2023, 4, 1))], cut, start)
        bad = [dict(o, reference="WATER_LEVEL_ELEVATION_M_AMSL") for o in obs]
        self.assertFalse(fe.gwl_eligibility(bad, cut, start)["eligible"])
        self.assertFalse(fe.gwl_eligibility([dict(o, sign_convention=None) for o in obs], cut, start)["eligible"])

    def test_missing_rainfall_days_are_not_zero(self):
        start, cut = date(2022, 4, 1), date(2023, 3, 31)
        daily = {start + timedelta(days=i): 2.0 for i in range(365)}
        full = fe.rainfall_features(daily, cut, start)
        self.assertEqual(full["window_total_mm"], 730.0)
        sparse = {d: v for i, (d, v) in enumerate(daily.items()) if i % 2 == 0}
        r = fe.rainfall_features(sparse, cut, start)
        self.assertIsNone(r["window_total_mm"])
        self.assertFalse(r["eligible"])
        self.assertFalse(fe.rainfall_features(daily, cut, start, source_kind="IMD_DAILY_NORMAL")["eligible"])
        with self.assertRaises(ValueError):
            fe.rainfall_features({**daily, date(2023, 4, 2): 1.0}, cut, start)
        self.assertFalse(fe.lagged_window_ok(date(2023, 6, 30), cut))

    def test_et_gate_closed_until_verified(self):
        self.assertFalse(fe.et_eligibility({"quantity_type": "ACTUAL", "unit": "mm"})["features_enabled"])
        ok = fe.et_eligibility({"quantity_type": "REFERENCE", "quantity_verified": True, "unit": "mm/day",
                                "unit_verified": True, "source": "x", "coverage_pct": 95})
        self.assertTrue(ok["features_enabled"])


class LeakageAndReadiness(unittest.TestCase):
    rows = [
        {"record_id": "a", "series_key": "u1", "target_year": 2022, "cutoff": "2021-03-31", "label_posted": "2023-06-07",
         "join_tier": "UNIT", "district_group": "1"},
        {"record_id": "b", "series_key": "u1", "target_year": 2023, "cutoff": "2022-03-31", "label_posted": "2024-02-20",
         "join_tier": "UNIT", "district_group": "1"},
        {"record_id": "c", "series_key": "u1", "target_year": 2025, "cutoff": "2024-03-31", "label_posted": "2026-05-07",
         "join_tier": "UNIT", "district_group": "1"}]

    def test_temporal_separation(self):
        self.assertEqual(fe.temporal_separation_problems(self.rows, [0, 1], [2]), [])
        late = [dict(self.rows[1], label_posted="2025-01-10")] + self.rows[2:]
        self.assertTrue(fe.temporal_separation_problems(late, [0], [1]))
        self.assertTrue(fe.temporal_separation_problems(self.rows, [2], [1]))

    def test_duplicate_targets_and_geography(self):
        self.assertEqual(fe.duplicate_targets(self.rows), [])
        self.assertEqual(fe.duplicate_targets(self.rows + [dict(self.rows[0], record_id="z")]), [("u1", 2022)])
        mixed = self.rows + [dict(self.rows[0], record_id="t", join_tier="DISTRICT_ONLY")]
        self.assertTrue(fe.geographic_identity_problems(mixed))

    def test_preprocessing_is_fitted_on_training_rows_only(self):
        train = [{"x": "1"}, {"x": "3"}]
        test = [{"x": "1000"}]
        m, _, tx = fe.fit_train_only(train, test, ["x"])
        self.assertEqual(m.med["x"], 2.0)                                              # test value did not move it
        self.assertGreater(tx[0]["x"], 100)

    def test_critical_support_and_intervals(self):
        s = fe.class_support_assessment({"Safe": 500, "Critical": 25})
        self.assertFalse(s["Critical"]["reliable"])
        self.assertIn("INSUFFICIENT_SUPPORT", s["Critical"]["statement"])
        self.assertTrue(s["Safe"]["reliable"])
        lo, hi = fe.wilson_interval(12, 25)
        self.assertEqual((lo, hi), (0.3003, 0.665))                 # 12/25: Wilson 95% interval, hand-checked

    def test_readiness_never_grants_operator_approval(self):
        ev = {g: {"state": "PASS", "why": "fixture"} for g in fe.gates.GATES}
        r = fe.readiness(ev)
        self.assertFalse(r["training_may_start"])
        self.assertEqual(r["blocking"], ["operator_training_approval"])

    def test_duplicate_targets_are_deduplicated_never_chosen_when_conflicting(self):
        base = {"eligible": "YES", "exclusion_reasons": "", "series_key": "BLOCK|LGD_BLOCK|637", "target_year": 2023}
        same = [dict(base, record_id="CGWB-BLOCK-2023:x", label="Safe", label_posted="2025-01-10"),
                dict(base, record_id="RJ-2023:y", label="Safe", label_posted="2024-02-20")]
        out = {r["record_id"]: r for r in fc.dedupe_targets(same)}
        self.assertEqual(out["RJ-2023:y"]["eligible"], "YES")                        # earliest posting kept
        self.assertTrue(out["CGWB-BLOCK-2023:x"]["exclusion_reasons"].startswith("DUPLICATE_TARGET"))
        diff = [dict(base, record_id="a", label="Safe", label_posted="2024-02-20"),
                dict(base, record_id="b", label="Over-Exploited", label_posted="2025-01-10")]
        self.assertEqual({r["exclusion_reasons"] for r in fc.dedupe_targets(diff)}, {"CONFLICTING_DUPLICATE_TARGET"})
        self.assertEqual(fe.duplicate_targets([r for r in fc.dedupe_targets(same) if r["eligible"] == "YES"]), [])

    def test_feature_rows_respect_cutoff(self):
        self.assertEqual(fc.feature_window(2025)[1], fc.cutoff(2025))


if __name__ == "__main__":
    unittest.main()
