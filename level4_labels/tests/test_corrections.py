"""Offline tests for the M6 parser corrections (fixture text modelled on the RJ-2023, OD-2023 and MP-2023/24 pages)."""
from __future__ import annotations

import unittest

from level4_labels.src import assessment_extractor as ex
from level4_labels.src.label_normalizer import normalize_name

ROW = "  {a}  {b}  {c}  {d}  {soe}  {cat}"

# RJ-2023 p65/p66 layout: names wrap BELOW the row ('PEESANGAN_RUR' / 'AL'), except one that wraps ABOVE
# ('KHARCHI' above '(MARWAR', 'JUNCTION)' below)
RJ23 = """District        Block         Total Area   Recharge   Stage of Ground Water Extraction (%)   Category

AJMER           PEESANGAN_RUR  123991      110805     5115.2     155.51   OE

                AL

AJMER           SARWAR        39568        36403      1486.9     130.51   OE

PALI            JAITARAN      137741       124610     6289.7     169.51   OE

                KHARCHI

PALI            (MARWAR       140407       125288     2737.0     171.98   OE

                JUNCTION)

PALI            PALI          138703       127991     992.8      76.43    SC

SAWAI           BAMANWAS      72110        65655      5769.3     164.19   OE

MADHOPUR

SAWAI           CHAUTH KA     43900        40666      2676.5     130.60   OE

MADHOPUR        BARWARA

SIKAR           DHOND         91115        90400      4263.7     236.34   OE

BHILWARA        MANDAL        123420       115595     3826.4     164.47   OE
"""

OFFICIAL_RJ = {normalize_name(x) for x in ["Peesangan_Rural", "Sarwar", "Jaitaran", "Kharchi (Marwar Junction)", "Pali",
                                           "Sawai Madhopur", "Bamanwas", "Chauth Ka Barwara", "Sikar", "Dhond",
                                           "Ajmer", "Bhilwara", "Mandal"]}

# OD-2023 p313/p314: section heading '22 MAYURBHANJ' (serial) on the previous page; a bare 'GOPABANDHU' line is the
# first line of the next row's unit name 'GOPABANDHU NAGAR'
OD_P1 = """Sl  Assessment Unit   Recharge   Extraction   Stage of Ground Water Extraction (%)   Categorization
DISTRICT TOTAL     100.0      50.0        50.00
22 MAYURBHANJ
   1  BANGRIPOSI       4500.10    1500.20     33.34      safe
"""
OD_P2 = """Sl  Assessment Unit   Recharge   Extraction   Stage of Ground Water Extraction (%)   Categorization
      GOPABANDHU
   8  NAGAR            3337.92    1970.93     59.05      safe
   9  JAMDA            2717.30    1054.62     38.81      safe
"""

# MP-2024 p207/p208: '43 SHAHDOL' is the last line of p207; p208 continues with Shahdol's units
MP_P1 = """S  Assessment Unit Name  Irrigation  Domestic  Total Extraction  Stage of Ground Water Extraction (%)  Categorization
   DISTRICT TOTAL        1612.94     1579.21          7121.24     25.22
42 SEONI
   Barghat               6189.36     559.66           6750.40     64.56       safe
43 SHAHDOL
"""
MP_P2 = """S  Assessment Unit Name  Irrigation  Domestic  Total Extraction  Stage of Ground Water Extraction (%)  Categorization
   DISTRICT TOTAL        1612.94     1579.21          7121.24     25.22
   Beohari               4907.84     337.98           5245.82     71.05       semi_critical
   Burhar                5471.49     430.65           5902.15     76.28       semi_critical
"""


def doc(cov, **kw):
    d = {"doc_id": "T", "assessment_year": 2023, "coverage": cov, "kind": "state_report"}
    d.update(kw)
    return d


class WrappedNameTests(unittest.TestCase):
    def test_mixed_wrap_directions_resolved_by_official_names(self):
        d = doc("Rajasthan", wrapped_name_lines="below", wrapped_name_mode="word", _official_names=OFFICIAL_RJ)
        recs, _, _ = ex.parse_state_report([RJ23], d)
        got = [(r["district"], r["assessment_unit_name"]) for r in recs]
        self.assertEqual(got, [("AJMER", "PEESANGAN_RURAL"), ("AJMER", "SARWAR"), ("PALI", "JAITARAN"),
                               ("PALI", "KHARCHI (MARWAR JUNCTION)"), ("PALI", "PALI"),
                               ("SAWAI MADHOPUR", "BAMANWAS"), ("SAWAI MADHOPUR", "CHAUTH KA BARWARA"),
                               ("SIKAR", "DHOND"), ("BHILWARA", "MANDAL")])
        kh = recs[3]
        self.assertIn("NAME_SPACING_FROM_OFFICIAL_NAME", kh["flags"])
        self.assertIn("KHARCHI", kh["original_record"])                       # every source line kept
        self.assertIn("JUNCTION)", kh["original_record"])
        self.assertEqual([r["official_category"] for r in recs][:2], ["Over-Exploited", "Over-Exploited"])

    def test_without_official_names_the_configured_direction_is_used_and_flagged(self):
        d = doc("Rajasthan", wrapped_name_lines="below", wrapped_name_mode="word")
        recs, _, _ = ex.parse_state_report([RJ23], d)
        self.assertEqual(recs[0]["assessment_unit_name"], "PEESANGAN_RUR AL")   # never guessed
        self.assertIn("NAME_SPACING_UNVERIFIED", recs[0]["flags"])

    def test_type_word_is_unit_name_on_untyped_page(self):
        d = doc("Rajasthan", wrapped_name_lines="below", wrapped_name_mode="word", _official_names=OFFICIAL_RJ)
        recs, _, _ = ex.parse_state_report([RJ23], d)
        m = recs[-1]
        self.assertEqual((m["district"], m["assessment_unit_name"], m["assessment_unit_type"]),
                         ("BHILWARA", "MANDAL", None))
        self.assertIn("UNIT_TYPE_WORD_IS_UNIT_NAME", m["flags"])


class SectionDistrictTests(unittest.TestCase):
    def test_bare_line_above_row_is_unit_name_prefix_not_district(self):
        d = doc("Odisha", _official_names={normalize_name("Gopabandhu Nagar"), normalize_name("Mayurbhanj")})
        recs, _, _ = ex.parse_state_report([OD_P1, OD_P2], d)
        got = [(r["district"], r["assessment_unit_name"]) for r in recs]
        self.assertEqual(got, [("MAYURBHANJ", "BANGRIPOSI"), ("MAYURBHANJ", "GOPABANDHU NAGAR"),
                               ("MAYURBHANJ", "JAMDA")])
        self.assertIn("GOPABANDHU", recs[1]["original_record"])

    def test_section_district_survives_page_break(self):
        recs, _, _ = ex.parse_state_report([MP_P1, MP_P2], doc("Madhya Pradesh"))
        got = [(r["district"], r["assessment_unit_name"]) for r in recs]
        self.assertEqual(got, [("SEONI", "Barghat"), ("SHAHDOL", "Beohari"), ("SHAHDOL", "Burhar")])


class JoinTests(unittest.TestCase):
    def test_join_prefers_official_spelling_and_never_changes_letters(self):
        self.assertEqual(ex.join_wrapped(["SAWAI", "MADHOPU", "R"], "char", {normalize_name("Sawai Madhopur")}),
                         ("SAWAI MADHOPUR", "NAME_SPACING_FROM_OFFICIAL_NAME"))
        self.assertEqual(ex.join_wrapped(["AD", "GIRA"], "char", {normalize_name("Sawai Madhopur")}),
                         ("ADGIRA", "NAME_SPACING_UNVERIFIED"))


if __name__ == "__main__":
    unittest.main()
