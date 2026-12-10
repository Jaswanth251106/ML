"""Focused Step 2 regression tests covering all 20 M6/M7/temporal/scope checks."""
from __future__ import annotations

import csv
import unittest
from pathlib import Path

from level4_labels.nationwide.list_parser import parse_list_page
from offline_followup.step2_build import (
    LABEL_POSTED_BY_DOC,
    PILOT_STATES,
    boundary_status_for_row,
)


class Step2WrappedNameTests(unittest.TestCase):
    def test_01_wrapped_name_correction_above_mode(self) -> None:
        sample = (
            "   Sl.No   State            District               Assessment Unit Name   Categorization\n"
            "     17    Andhra Pradesh   Alluri Sitharama Raju  Gangaraju Madugula     Safe\n"
            "                                                   Gangavaram (East\n"
            "     18    Andhra Pradesh   Alluri Sitharama Raju  Godavari)              Safe\n"
        )
        recs, unres = parse_list_page(sample, 1, {"doc_id": "CGWB-BLOCK-2023"})
        self.assertEqual(unres, [])
        self.assertEqual([r["assessment_unit_name"] for r in recs], [
            "Gangaraju Madugula",
            "Gangavaram (East Godavari)",
        ])

    def test_02_preservation_of_original_record_text(self) -> None:
        sample = (
            "   Sl.No   State            District    Assessment Unit Name   Categorization\n"
            "     36    Andhra Pradesh   Anakapalli  Chodavaram             Safe\n"
            "                                        Devarapalle\n"
            "     37    Andhra Pradesh   Anakapalli  (Visakhapatnam)        Safe\n"
        )
        recs, _ = parse_list_page(sample, 1, {"doc_id": "CGWB-BLOCK-2023"})
        self.assertIn("(Visakhapatnam)", recs[1]["original_record"])
        self.assertEqual(recs[1]["assessment_unit_name"], "Devarapalle (Visakhapatnam)")


class Step2LabelConflictAndQuarantineTests(unittest.TestCase):
    def test_03_04_05_06_08_rj2023_and_evidence_favours_excluded(self) -> None:
        p = Path("data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv")
        if not p.exists():
            self.skipTest("step2_label_candidates.csv not built")
        with p.open(newline="", encoding="utf-8") as f:
            eligible_rj23 = {
                (r["district"].upper(), r["unit_name"].upper())
                for r in csv.DictReader(f)
                if r["state"] == "Rajasthan" and r["assessment_year"] == "2023" and r["training_eligibility"] == "YES"
            }
        for pair in (
            ("BUNDI", "KESHORAI PATAN"),
            ("JALOR", "SAYLA"),
            ("JHUNJHUNU", "UDAIPURWATI"),
            ("KOTA", "KOTA_URBAN"),
            ("SIROHI", "REODAR"),
        ):
            self.assertNotIn(pair, eligible_rj23)

    def test_07_mp2025_shahgarh_chachoda_excluded(self) -> None:
        p = Path("data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv")
        if not p.exists():
            self.skipTest("step2_label_candidates.csv not built")
        with p.open(newline="", encoding="utf-8") as f:
            rows = {r["source_record_id"]: r for r in csv.DictReader(f)}
        for rid in ("CGWB-BLOCK-2025:p44:l109", "CGWB-BLOCK-2025:p46:l107", "MP-2025:p219:l21", "MP-2025:p227:l59"):
            self.assertEqual(rows[rid]["training_eligibility"], "NO")


class Step2UrbanAndGeographyTests(unittest.TestCase):
    def test_09_10_urban_excluded_from_block_pilot(self) -> None:
        p = Path("data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv")
        if not p.exists():
            self.skipTest("step2_label_candidates.csv not built")
        with p.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["training_eligibility"] == "YES":
                    self.assertEqual(r["unit_type"], "BLOCK")
                    self.assertNotIn("URBAN", r["conflict_status"])

    def test_11_12_polygon_vintage_uncertainty_and_splits(self) -> None:
        self.assertEqual(
            boundary_status_for_row({"geometry_status": "GEOMETRY_CERTIFIED", "geometry_temporal_risk": "LOW"}),
            ("VINTAGE_VERIFIED", "YES"),
        )
        self.assertEqual(
            boundary_status_for_row({"geometry_status": "GEOMETRY_REVIEW", "geometry_temporal_risk": "MEDIUM"}),
            ("IDENTITY_VERIFIED_BOUNDARY_UNCERTAIN", "NO"),
        )
        self.assertEqual(
            boundary_status_for_row({"geometry_status": "GEOMETRY_UNAVAILABLE", "identity_status": "CONFLICT"}),
            ("UNIT_IDENTITY_CONFLICT", "NO"),
        )

    def test_13_14_tn_and_kerala_deferred_from_pilot(self) -> None:
        p = Path("data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv")
        if not p.exists():
            self.skipTest("step2_label_candidates.csv not built")
        with p.open(newline="", encoding="utf-8") as f:
            elig_states = {r["state"] for r in csv.DictReader(f) if r["training_eligibility"] == "YES"}
        self.assertEqual(elig_states, PILOT_STATES)


class Step2TemporalAndScopeTests(unittest.TestCase):
    def test_15_16_17_18_19_20_temporal_publication_and_provenance(self) -> None:
        # Corrected 2026-12-10 (Step 2 v2): dates come from the official document inventory, not the v1 table.
        # The old assertion that CGWB-BLOCK-2023 was posted before 31 March 2024 was false: it was posted
        # 10 Jan 2025 (the v1 table had borrowed the 20 Feb 2024 date of the 2023 state reports).
        from offline_followup.step2_v2_publication import load_document_dates
        if not Path("data/audit/labels_nationwide/official_document_inventory.csv").exists():
            self.skipTest("official document inventory not present")
        posted = {k: v["posted"] for k, v in load_document_dates(Path(".")).items()}
        # 2022 posted 2023-06-07 is NOT available at C(2023)=2022-03-31, IS available at C(2025)=2024-03-31
        self.assertGreater(posted["CGWB-BLOCK-2022"], "2022-03-31")
        self.assertLessEqual(posted["CGWB-BLOCK-2022"], "2024-03-31")
        self.assertEqual(posted["CGWB-BLOCK-2023"], "2025-01-10")
        self.assertGreater(posted["CGWB-BLOCK-2023"], "2024-03-31")
        self.assertGreater(posted["CGWB-BLOCK-2024"], "2024-03-31")
        # The v1 table is kept only to reproduce the v1 release; it is known to be wrong for CGWB-BLOCK-2023.
        self.assertNotEqual(LABEL_POSTED_BY_DOC["CGWB-BLOCK-2023"], posted["CGWB-BLOCK-2023"])


if __name__ == "__main__":
    unittest.main()
