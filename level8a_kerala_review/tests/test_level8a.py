"""Offline unit tests for Level 8A Kerala label review, urban-unit audit, and 1-to-1 polygon check."""
from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path

from level8a_kerala_review.kerala_label_audit import (
    _extract_pnm1288_table6,
    _pnm1622_has_semi_above,
)

ROOT = Path(__file__).resolve().parents[2]


class Level8AKeralaReviewTests(unittest.TestCase):
    def test_pnm1288_table6_extracts_all_94_urban_habitations(self) -> None:
        rows = _extract_pnm1288_table6(ROOT)
        self.assertEqual(len(rows), 94)
        types = {r["habitation_type"] for r in rows}
        self.assertEqual(types, {"Municipal Corporation", "Municipality", "Township"})
        self.assertEqual(sum(1 for r in rows if r["habitation_type"] == "Municipal Corporation"), 6)
        self.assertEqual(sum(1 for r in rows if r["habitation_type"] == "Municipality"), 87)
        self.assertEqual(sum(1 for r in rows if r["habitation_type"] == "Township"), 1)
        self.assertTrue(all(r["training_unit_type_ruling"] == "BLOCK" for r in rows))

    def test_pnm1622_semi_wrap_detection(self) -> None:
        self.assertTrue(_pnm1622_has_semi_above(ROOT, "PNM1622:p80:l53"))
        self.assertFalse(_pnm1622_has_semi_above(ROOT, "PNM1622:p79:l31"))

    def test_audit_summary_and_1to1_polygons(self) -> None:
        s_path = ROOT / "data/audit/level8a_kerala/level8a_review_summary.json"
        if not s_path.exists():
            self.skipTest("level8a_review_summary.json not present")
        s = json.loads(s_path.read_text(encoding="utf-8"))
        self.assertEqual(s["true_label_conflicts"], 0)
        self.assertEqual(s["non_four_class_labels"], 0)
        self.assertEqual(s["duplicate_units_within_year"], 0)
        self.assertEqual(s["cross_year_renames_or_missing"], 0)
        self.assertEqual(s["separate_urban_assessment_units_in_kerala"], 0)
        self.assertEqual(s["candidate_rows_total"], 608)
        self.assertEqual(s["candidate_rows_certified_eligible"], 416)
        self.assertEqual(s["candidate_rows_excluded"], 192)
        self.assertEqual(s["certified_blocks_count"], 104)
        self.assertEqual(s["certified_blocks_exact_1to1_polygon"], 104)

    def test_exclusion_manifest_has_reason_for_every_row(self) -> None:
        p = ROOT / "data/audit/level8a_kerala/kerala_exclusion_manifest.csv"
        if not p.exists():
            self.skipTest("kerala_exclusion_manifest.csv not present")
        with p.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 192)
        self.assertTrue(all(r["exclusion_reason"] and r["detail_reason"] for r in rows))

    def test_main_without_and_with_kerala_datasets_flag_and_totals(self) -> None:
        import gzip
        m_path = ROOT / "data/processed/h12/level8a_20261211/level8a_datasets_manifest.json"
        if not m_path.exists():
            self.skipTest("level8a_datasets_manifest.json not built")
        man = json.loads(m_path.read_text(encoding="utf-8"))
        self.assertTrue(man["inputs_unchanged"])
        self.assertEqual(man["step4_gwl_only_reproduction_diffs"], 0)
        self.assertTrue(man["no_model_trained"])
        p_wo = ROOT / "data/processed/h12/level8a_20261211/MAIN_WITHOUT_KERALA/GWL_ONLY/level8a_gwl_only.csv.gz"
        p_wi = ROOT / "data/processed/h12/level8a_20261211/MAIN_WITH_KERALA/GWL_ONLY/level8a_gwl_only.csv.gz"
        with gzip.open(p_wo, "rt", encoding="utf-8", newline="") as f:
            r_wo = list(csv.DictReader(f))
        with gzip.open(p_wi, "rt", encoding="utf-8", newline="") as f:
            r_wi = list(csv.DictReader(f))
        self.assertEqual(len(r_wo), 1165)
        self.assertEqual(len(r_wi), 1462)
        self.assertTrue(all(r["state"] != "Kerala" and r["is_kerala"] == "False" for r in r_wo))
        self.assertEqual(sum(1 for r in r_wi if r["state"] == "Kerala" and r["is_kerala"] == "True"), 297)


if __name__ == "__main__":
    unittest.main()
