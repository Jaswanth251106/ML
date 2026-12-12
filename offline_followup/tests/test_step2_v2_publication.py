"""Step 2 v2 publication-date correction tests (document dates, earlier witnesses, chronological availability)."""
from __future__ import annotations

import csv
import json
import unittest
from collections import Counter
from pathlib import Path

from offline_followup import step2_v2_publication as s2

VERIFIED = {
    "CGWB-BLOCK-2022": "2023-06-07", "CGWB-BLOCK-2023": "2025-01-10", "CGWB-BLOCK-2024": "2025-01-10",
    "CGWB-BLOCK-2025": "2026-01-02", "MP-2023": "2024-02-20", "OD-2023": "2024-02-20", "RJ-2023": "2024-02-20",
    "MP-2024": "2025-04-02", "OD-2024": "2025-04-02", "TN-2024": "2025-05-26", "MP-2025": "2026-05-07",
    "RJ-2025": "2026-05-07", "TN-2025": "2026-05-07",
}
ROOT = Path(".")
OUT_LABELS = ROOT / s2.PROC_DIR / "step2_v2_label_candidates.csv"
OUT_AUDIT = ROOT / s2.AUDIT_DIR


def _rows(p: Path) -> list[dict[str, str]]:
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class PureLogicTests(unittest.TestCase):
    def test_portal_date_parsing(self) -> None:
        self.assertEqual(s2.parse_portal_date("10 Jan,2025"), "2025-01-10")
        self.assertEqual(s2.parse_portal_date("07 May, 2026"), "2026-05-07")
        with self.assertRaises(ValueError):
            s2.parse_portal_date("sometime 2025")

    def test_cutoff_is_31_march_previous_year(self) -> None:
        self.assertEqual(s2.cutoff(2025), "2024-03-31")
        self.assertEqual(s2.cutoff(2022), "2021-03-31")

    def test_unknown_date_is_never_timely(self) -> None:
        self.assertFalse(s2.is_available("", "2099-12-31"))
        self.assertTrue(s2.is_available("2024-03-31", "2024-03-31"))
        self.assertFalse(s2.is_available("2024-04-01", "2024-03-31"))


@unittest.skipUnless(Path(s2.DOC_INVENTORY).exists(), "official document inventory not present")
class DocumentDateTests(unittest.TestCase):
    def test_document_level_dates_from_inventory(self) -> None:
        docs = s2.load_document_dates(ROOT)
        for doc, d in VERIFIED.items():
            self.assertEqual(docs[doc]["posted"], d, doc)
            self.assertEqual(len(docs[doc]["sha256"]), 64, doc)


@unittest.skipUnless(OUT_LABELS.exists(), "Step 2 v2 release not built")
class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = _rows(OUT_LABELS)
        cls.v1 = _rows(ROOT / s2.V1_LABELS)
        cls.summary = json.loads((OUT_AUDIT / "step2_v2_summary.json").read_text(encoding="utf-8"))
        cls.avail = _rows(OUT_AUDIT / "chronological_availability.csv")
        cls.witness = _rows(OUT_AUDIT / "earlier_witness_manifest.csv")

    def test_cited_dates_match_cited_document(self) -> None:
        for r in self.rows:
            if r["official_report"] in VERIFIED:
                self.assertEqual(r["label_publication_date"], VERIFIED[r["official_report"]], r["source_record_id"])

    def test_national_document_not_backdated(self) -> None:
        for r in self.rows:
            if r["official_report"] == "CGWB-BLOCK-2023":
                self.assertEqual(r["label_publication_date"], "2025-01-10")
                self.assertGreaterEqual(r["label_publication_date"], r["earliest_verified_availability"])

    def test_targets_preserved(self) -> None:
        self.assertEqual(len(self.rows), len(self.v1))
        for a, b in zip(self.rows, self.v1):
            for k in ("source_record_id", "official_report", "official_category", "training_eligibility",
                      "state", "district", "unit_name", "unit_type", "assessment_year", "source_page"):
                self.assertEqual(a[k], b[k], k)
            self.assertEqual(a["label_publication_date_v1"], b["label_publication_date"])

    def test_no_duplicate_unit_year_targets(self) -> None:
        keys = Counter((r["state"], r["unit_identity"], r["assessment_year"])
                       for r in self.rows if r["training_eligibility"] == "YES")
        self.assertEqual(max(keys.values()), 1)

    def test_accepted_witnesses_are_earlier_same_category_not_conflicted(self) -> None:
        by_id = {r["source_record_id"]: r for r in self.rows}
        for w in self.witness:
            if w["accepted"] != "YES":
                continue
            t = by_id[w["target_record_id"]]
            self.assertLess(w["witness_posted"], t["label_publication_date"])
            self.assertEqual(w["witness_category"], t["official_category"])
            self.assertNotIn("CONFLICT", w["rejection_reason"])

    def test_excluded_conflicts_not_promoted(self) -> None:
        excluded = {r["source_record_id"] for r in self.rows if r["training_eligibility"] == "NO"}
        self.assertFalse(excluded & {a["source_record_id"] for a in self.avail})
        for rid in ("CGWB-BLOCK-2025:p44:l109", "CGWB-BLOCK-2025:p46:l107"):
            self.assertIn(rid, excluded)

    def test_rajasthan_2023_witnesses(self) -> None:
        a25 = [a for a in self.avail if a["heldout_target_year"] == "2025"]
        rj = [a for a in a25 if a["state"] == "Rajasthan" and a["assessment_year"] == "2023"]
        self.assertTrue(all(a["available_by_cited_document"] == "NO" for a in rj))
        wit = [a for a in rj if a["availability_basis"] == "EARLIER_WITNESS"]
        self.assertEqual(len(wit), 87)
        by_id = {r["source_record_id"]: r for r in self.rows}
        self.assertTrue(all(by_id[a["source_record_id"]]["earliest_witness_document"] == "RJ-2023" for a in wit))

    def test_chronological_availability(self) -> None:
        for a in self.avail:
            self.assertLess(int(a["assessment_year"]), int(a["heldout_target_year"]))
            if a["availability_basis"] == "CITED_DOCUMENT":
                self.assertLessEqual(a["label_publication_date"], a["cutoff"])
            elif a["availability_basis"] == "EARLIER_WITNESS":
                self.assertGreater(a["label_publication_date"], a["cutoff"])
                self.assertLessEqual(a["earliest_verified_availability"], a["cutoff"])
            else:
                self.assertFalse(a["earliest_verified_availability"] and
                                 a["earliest_verified_availability"] <= a["cutoff"])

    def test_2025_fitting_counts(self) -> None:
        f = self.summary["heldout_2025_fitting_eligibility"]
        self.assertEqual((f["timely_by_cited_document"], f["timely_by_earlier_witness"], f["total_rows"]),
                         (1003, 87, 1090))
        self.assertEqual((f["distinct_units"], f["distinct_districts_lgd"]), (546, 98))
        self.assertEqual(f["by_class"], {"Safe": 776, "Semi-Critical": 105, "Critical": 22, "Over-Exploited": 187})

    def test_discrepancy_counts(self) -> None:
        self.assertEqual(self.summary["rows_with_changed_date"], 4408)
        self.assertEqual(self.summary["eligible_rows_with_changed_date"], 881)

    def test_pilot_rows_are_block_tier_a_only(self) -> None:
        for r in self.rows:
            if r["training_eligibility"] == "YES":
                self.assertEqual(r["unit_type"], "BLOCK")
                self.assertEqual(r["unit_identity_system"], "LGD_BLOCK")
                self.assertEqual(r["polygon_vintage"], "2017")

    # The nationwide crosswalk was rebuilt in ALL-INDIA Level 0 (2026-12-12 11:34 IST: Karnataka TALUK polygons, 43,407
    # rows; docs/handoffs/ALLINDIA_L0_DATA.md), after Step 2 v2 pinned it. The post-L0 file is pinned by the ALL-INDIA
    # Level 2 release manifest, which every later level uses; Step 2 v2's own outputs below are still checked unchanged.
    REPINNED_AFTER_LEVEL0 = {
        "data/processed/geography/nationwide/label_geography_crosswalk.csv":
            ("f35323f26285de8304a98bc2c482e21b9d835fb4c4f4f33c91630e862825f35d",
             "data/processed/allindia/level2_20261212/manifest.json"),
    }

    def test_source_immutability(self) -> None:
        for path, digest in self.summary["input_sha256"].items():
            if path in self.REPINNED_AFTER_LEVEL0:
                old, manifest = self.REPINNED_AFTER_LEVEL0[path]
                self.assertEqual(digest, old, path)                         # Step 2 v2 pinned the pre-L0 file
                new = json.loads((ROOT / manifest).read_text(encoding="utf-8"))["inputs_sha256"][path]
                self.assertEqual(s2.sha256(ROOT / path), new, path)         # today's file = the L2 release pin
                continue
            self.assertEqual(s2.sha256(ROOT / path), digest, path)
        for path, digest in self.summary["output_sha256"].items():
            self.assertEqual(s2.sha256(ROOT / path), digest, path)


if __name__ == "__main__":
    unittest.main()
