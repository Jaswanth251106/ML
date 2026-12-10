"""Tests of the label re-verification (level4_labels/verification). Synthetic fixtures plus read-only regression checks
of the produced audit files when present. Run:
    .venv\\Scripts\\python.exe -m unittest level4_labels.tests.test_independent_verification -v
"""
from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from level4_labels.nationwide.states import lgd_states, match_state
from level4_labels.verification import checks as C
from level4_labels.verification.official_tables import key, parse_district_tables, parse_named_annexure

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / C.OUT


def rec(**kw):
    base = {k: "" for k in C.KEEP}
    base.update(kw)
    return base


ANNEX_P1 = """          National Compilation on Dynamic Ground Water Resources of India,  2025
                    CATEGORIZATION of ASSESSMENT UNITS, 2025
                                     RAJASTHAN
S. No  Name of District  S. No  Name of Semi-Critical  S. No      Name of Critical  S. No  Name of Over-Exploited
                                Assessment Units                  Assessment Units         Assessment Units
22     Jodhpur           1      Jodhpur_Urban          1          Luni              1      Shekhala
                                                                                    2      Tiwari
23     Sri               1      Sri  Hargobindpur
       Ganganagar
"""
ANNEX_P2 = """          National Compilation on Dynamic Ground Water Resources of India,  2025
                    CATEGORIZATION of ASSESSMENT UNITS, 2025
                                     RAJASTHAN
S. No  Name of District  S. No  Name of Semi-Critical  S. No      Name of Critical  S. No  Name of Over-Exploited
                                Assessment Units                  Assessment Units         Assessment Units
                                                                                    2      Purasawalkam -  Perambur-I
                                                               ABSTRACT
"""
DIST_PAGE = """           National Compilation on Dynamic Ground Water Resources of India, 2025
                    DYNAMIC GROUND WATER RESOURCES OF INDIA, 2025
                                     Assam
S.No  Name of District  Total No.       Safe         Semi-Critical       Critical      Over-Exploited       Saline
                        of         No.        %      No.       %    No.            %   No.  %          No.          %
15    Kamrup            14         14         100
16    Kamrup (M)        4          3          75     1    25.00
      Total             18         17         94.44  1    5.56
"""


class StateIdentity(unittest.TestCase):
    def test_all_36_states_and_uts(self):
        names = lgd_states()
        self.assertEqual(len(names), 36)
        for n in names:
            self.assertEqual(match_state(n)["name"], n)

    def test_spelling_variants(self):
        for s, n in (("JAMMU & KASHMIR", "Jammu And Kashmir"), ("Chhatisgarh", "Chhattisgarh"),
                     ("DADRA & NAGAR HAVELI AND DAMAN & DIU", "The Dadra And Nagar Haveli And Daman And Diu")):
            self.assertEqual(match_state(s)["name"], n)


class Categories(unittest.TestCase):
    def test_two_word_and_glued_forms(self):
        self.assertEqual(C.cat_in_line("1  AGRA   ACHHNERA   81.57  Semi Critical"), ["Semi-Critical"])
        self.assertEqual(C.cat_in_line("x  Over Exploited"), ["Over-Exploited"])
        self.assertEqual(C.cat_in_line("3775  Odisha  Bhadrak  Chandbali  Salinity"), ["Saline"])
        self.assertEqual(C.cat_in_line("863  Assam  Kamrup (M)  Guwahati  Semi_Critical"), ["Semi-Critical"])

    def test_gec_thresholds(self):
        self.assertEqual(C.gec_category("70"), "Safe")
        self.assertEqual(C.gec_category("70.01"), "Semi-Critical")
        self.assertEqual(C.gec_category("100"), "Critical")
        self.assertEqual(C.gec_category("339.37"), "Over-Exploited")
        self.assertIsNone(C.gec_category(""))


class OfficialTables(unittest.TestCase):
    def test_annexure_columns_wraps_and_page_break(self):
        rows, probs = parse_named_annexure([ANNEX_P1, ANNEX_P2], match_state)
        got = {(r["district"], r["unit_name"], r["category"]) for r in rows}
        self.assertIn(("Jodhpur", "Jodhpur_Urban", "Semi-Critical"), got)
        self.assertIn(("Jodhpur", "Luni", "Critical"), got)
        self.assertIn(("Jodhpur", "Tiwari", "Over-Exploited"), got)
        self.assertIn(("Sri Ganganagar", "Sri Hargobindpur", "Semi-Critical"), got)      # split cell, wrapped district
        self.assertIn(("Sri Ganganagar", "Purasawalkam - Perambur-I", "Over-Exploited"), got)  # carried over page break
        self.assertEqual(probs, [])

    def test_district_table_counts(self):
        rows, _ = parse_district_tables([DIST_PAGE], match_state)
        k = {r["district"]: r for r in rows}
        self.assertEqual((k["Kamrup (M)"]["count_Safe"], k["Kamrup (M)"]["count_Semi-Critical"]), (3, 1))
        self.assertEqual(k["__TOTAL__"]["total"], 18)
        self.assertEqual(k["Kamrup"]["flags"], "")


class NameVariants(unittest.TestCase):
    def test_variants(self):
        self.assertTrue(C.name_variant("Ludhiana-2", "Ludhiana - II"))
        self.assertTrue(C.name_variant("PURASAWALKAM - PERA-II", "Purasawalkam - Perambur-II"))
        self.assertTrue(C.name_variant("Kot Ise Khan At Dharamkot", "Dharamkot Kot Isa Khan"))
        self.assertTrue(C.name_variant("SONKATCH", "Sonkutch"))

    def test_numeral_blocks_variant(self):
        self.assertFalse(C.name_variant("Ludhiana-1", "Ludhiana - II"))


class DuplicatePrimaries(unittest.TestCase):
    def test_spelling_variant_duplicate_is_found_and_unique_units_kept(self):
        summ = {("Madhya Pradesh", 2025): {"total": 3}}
        R = [rec(record_id="SR:p1:l1", assessment_year="2025", state_name="Madhya Pradesh", district_name="DEWAS",
                 assessment_unit_name_original="Sonkutch", category_normalized="Over-Exploited", primary_record="YES",
                 source_family="STATE_GWRA_REPORT", source_document_id="SR", duplicate_group_id="G1"),
             rec(record_id="SR:p1:l2", assessment_year="2025", state_name="Madhya Pradesh", district_name="DEWAS",
                 assessment_unit_name_original="Khategaon", category_normalized="Safe", primary_record="YES",
                 source_family="STATE_GWRA_REPORT", source_document_id="SR", duplicate_group_id="G2"),
             rec(record_id="SR:p1:l3", assessment_year="2025", state_name="Madhya Pradesh", district_name="DEWAS",
                 assessment_unit_name_original="Dewas", category_normalized="Over-Exploited", primary_record="YES",
                 source_family="STATE_GWRA_REPORT", source_document_id="SR", duplicate_group_id="G3"),
             rec(record_id="L:p1:l9", assessment_year="2025", state_name="Madhya Pradesh", district_name="DEWAS",
                 assessment_unit_name_original="SONKATCH", category_normalized="Over-Exploited", primary_record="YES",
                 source_family="CGWB_NATIONAL_LIST", source_document_id="L", duplicate_group_id="G9")]
        dup, pair, rows = C.duplicate_primaries(R, summ)
        self.assertEqual(dup, {"L:p1:l9": "DUPLICATE_PRIMARY_SPELLING_VARIANT"})
        self.assertEqual(pair["SR:p1:l1"]["record_id"], "L:p1:l9")

    def test_no_excess_no_duplicates(self):
        summ = {("Assam", 2025): {"total": 1}}
        R = [rec(record_id="L:p1:l1", assessment_year="2025", state_name="Assam", district_name="X",
                 assessment_unit_name_original="A", category_normalized="Safe", primary_record="YES",
                 source_family="CGWB_NATIONAL_LIST", source_document_id="L", duplicate_group_id="G")]
        self.assertEqual(C.duplicate_primaries(R, summ)[0], {})


class SummaryRows(unittest.TestCase):
    def test_two_rows_of_one_state_are_summed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root / C.NAT / "statewise_official_summaries.csv"
            p.parent.mkdir(parents=True)
            with open(p, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["doc_id", "assessment_year", "page", "line_no", "state_original", "state",
                            "total_assessed_units"] + [f"count_{c}" for c in C.ALL_CATS] + ["flags", "original_record"])
                w.writerow(["D", "2020", "1", "1", "DNH", "S", "1", "1", "0", "0", "0", "0", "", ""])
                w.writerow(["D", "2020", "1", "2", "DD", "S", "2", "1", "0", "0", "1", "0", "", ""])
            td = root / C.TEXT_DIRS[0] / "D"
            td.mkdir(parents=True)
            (td / "_source.json").write_text('{"pages": 1}', encoding="utf-8")
            (td / "page_0001.txt").write_text("32  Dadra & Nagar Haveli   1   1  100.00\n   Daman & Diu   2   1  50.00   1  50.00\n",
                                              encoding="utf-8")
            s = C.summary_rows(root, C.TextCache(root))
            self.assertEqual((s[("S", 2020)]["total"], s[("S", 2020)]["Over-Exploited"]), (3, 1))
            self.assertTrue(s[("S", 2020)]["line_confirmed"])


class Isolation(unittest.TestCase):
    def test_no_collector_checkpoint_is_referenced(self):
        for p in (ROOT / "level4_labels" / "verification").glob("*.py"):
            t = p.read_text(encoding="utf-8")
            for forbidden in ("groundwater.sqlite", "rainfall.sqlite", "et.sqlite", "nwdp", "labels_nationwide.sqlite"):
                self.assertNotIn(forbidden, t, f"{p.name} references {forbidden}")

    def test_ram_guard_refuses_below_threshold(self):
        g = C.RamGuard(start_mib=10 ** 9, abort_mib=10 ** 9)
        if g.available() is None:
            self.skipTest("RAM not measurable here")
        with self.assertRaises(MemoryError):
            g.check("test", start=True)


@unittest.skipUnless((OUT / "verified_label_eligibility.csv").is_file(), "verification outputs not built")
class RealOutputs(unittest.TestCase):
    """Regression checks on the produced audit (read only)."""

    @classmethod
    def setUpClass(cls):
        with open(OUT / "verified_label_eligibility.csv", encoding="utf-8") as f:
            cls.el = list(csv.DictReader(f))

    def test_assam_2025_only_golaghat_west_quarantined(self):
        a = [r for r in self.el if r["state"] == "Assam" and r["assessment_year"] == "2025"]
        q = [r for r in a if r["verified_eligibility"].startswith("QUARANTINED")]
        self.assertEqual([key(r["assessment_unit"]) for r in q], ["GOLAGHATWEST"])
        self.assertEqual(sum(r["verified_eligibility"] == "VERIFIED_FOUR_CLASS" for r in a), 244)

    def test_rajasthan_2023_conflicts_not_primary_and_awaiting_decision(self):
        r = [x for x in self.el if x["verified_eligibility"] == "CONFLICT_RESOLVABLE_LIST_CORROBORATED_AWAITING_DECISION"]
        self.assertEqual(len(r), 5)
        self.assertTrue(all(x["state"] == "Rajasthan" and x["assessment_year"] == "2023" for x in r))

    def test_historical_2017_not_in_recent_eligibility(self):
        self.assertFalse(any(r["assessment_year"] == "2017" for r in self.el))

    def test_saline_never_four_class(self):
        self.assertFalse(any(r["category"] == "Saline" and "FOUR_CLASS" in r["verified_eligibility"] for r in self.el))

    def test_record_ids_unique(self):
        ids = [r["record_id"] for r in self.el]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
