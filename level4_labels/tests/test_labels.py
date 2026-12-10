"""Offline tests for M6 label acquisition (fixture text modelled on the CGWB layouts; no network, no PDF)."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from level4_labels.src import assessment_extractor as ex
from level4_labels.src import official_sources as src
from level4_labels.src.label_normalizer import normalize_category, parse_number, project_band
from level4_labels.src.label_registry import Registry

LIST_PAGE = """
Sl. No  State              District       Assessment Unit Name  Categorization

4088    Tamil Nadu  Chennai       AMBATTUR                Over-Exploited

4089    Tamil Nadu  Chennai       EGMORE -                Over-Exploited

                                  NUNGAMBAKKA-I

4090    Madhya  Pradesh  Agar Malwa  BAROD                Semi_Critical

4091    Kerala      Idukki        ADIMALI                 Safe

4092    Tamil Nadu  Ramanathapuram  MUDUKULATHUR          Salinity
"""

TN_ANNEX_I = """STATE-WISE GROUND WATER RESOURCES OF INDIA, 2024   Annexure - I
Sl.  No  State   District   Assessment Unit Name   Assessment Unit Type   ...   Stage of Ground Water Extraction (%)
     1   TAMIL  NADU  ARIYALUR      ANDIMADAM     FIRKA     13526.49       13522.36   1062.14  396.41   19.80   316.44   1794.79  179.47   1615.32   966.90   0.80   182.70   1150.40   182.70   464.92   71.22  Semi Critical
     2   TAMIL  NADU  ARIYALUR      ARIYALUR      FIRKA     19017.84       19017.84   1477.39  555.75   67.71   153.87   2254.72  225.47   2029.25   1248.80  16.80  93.80    1359.41   94.50    669.14   66.99  Safe
     3   TAMIL  NADU  ARIYALUR      ELAKKURICHI   FIRKA     10008.27       9895.90    965.87   2398.72  40.02   117.84   3522.45  352.25   3170.20   1154.40  0.00   75.88    1230.28   75.88    1939.92  38.81  Safe
     4   TAMIL  NADU  NAGAPATTINAM  KANGALANCHERY FIRKA     5186.66        5186.66    0.00     0.00     0.00    0.00     0.00     0.00     0.00      0.00     0.00   0.00     0.00      0.00     0.00   salinity
"""

MP_PAGE = """          Dynamic Ground Water Resources of Madhya Pradesh - 2024
S  Assessment Unit Name  Irrigation  Industrial  Domestic  Total Extraction  Allocation  Net  Stage of Ground Water Extraction (%)  Categorization
   DISTRICT TOTAL        1612.94     3929.08     1579.21          7121.24     1623.03     21073.35      25.22
4  ASHOKNAGAR
   Ashoknagar            6189.36     1.37        559.66           6750.40     584.87      3680.65       64.56       safe
   Chanderi              4907.84     0.00        337.98           5245.82     353.54      2121.87       71.05       semi_critical
   Isagarh               5471.49     0.00        430.65           5902.15     446.58      1819.38       76.28       semi_critical
1     ANUPPUR            Kotma        7.31         safe         79.05        semi_critical
"""

RJ_PAGE = """Assessment Unit  Block
                     SARDARSH
RAJASTHAN  CHURU     AHAR      BLOCK  386080  386080  5003  0     665  108   5776   289   5487  2885   0   951   3836   951   1651   70   safe
                     SUJANGAR
RAJASTHAN  CHURU     H         BLOCK  152883  152883  928   4     77   39    1049   105   944   1389   1   346   1736   346   0     184  over_exploited
RAJASTHAN  DAUSA     LAWAN     BLOCK  16065   16065   1132  4     0    103   1239   124   1115  2071   0   537   2608   537   0     234  over_exploited
DUNGARPUR     DOVRA      30706  20569  675.7  1.8  0.0  607.8  1285.4  128.5  1156.8  865.4  0.0  91.73  957.1  91.7  199.68  82.74  SC
"""

DISTRICT_TABLE = """Sl No   District   Annual Extractable   Irrigation  Industrial  Domestic  Total  Stage of Ground Water Extraction (%)  Categorization
20     KORAPUT           51369.72      8144.13     687.31      4600.13    13431.59     4827.2     37711.07      26.15       safe
21     MALKANGIRI        33667.6       4681.76     0           2132.11    6813.88     2256.78     26729.07      20.24       safe
"""


def doc(doc_id="T", year=2024, coverage="Tamil Nadu", kind="state_report"):
    return {"doc_id": doc_id, "assessment_year": year, "coverage": coverage, "kind": kind}


class NormalizerTests(unittest.TestCase):
    def test_categories_kept_and_normalized(self):
        for text, want in [("Over-Exploited", "Over-Exploited"), ("over exploited", "Over-Exploited"),
                           ("Semi Critical", "Semi-Critical"), ("critical", "Critical"), ("Safe", "Safe"),
                           ("Saline", "Saline"), ("Poor quality", None)]:
            self.assertEqual(normalize_category(text), want, text)
        self.assertEqual(ex.norm_category("Semi_Critical"), "Semi-Critical")
        self.assertEqual(ex.norm_category("salinity"), "Saline")
        self.assertEqual(ex.norm_category("OE"), "Over-Exploited")

    def test_numbers_are_printed_text_and_bands_only_flag(self):
        self.assertEqual(parse_number("1,615.30"), "1615.30")       # trailing zero preserved
        self.assertIsNone(parse_number("n.a."))
        self.assertEqual(project_band("70"), "Safe")
        self.assertEqual(project_band("70.01"), "Semi-Critical")
        self.assertEqual(project_band("100"), "Critical")
        self.assertEqual(project_band("100.01"), "Over-Exploited")


class ListLayoutTests(unittest.TestCase):
    def test_four_states_only_wrapped_names_and_double_spaced_state(self):
        recs, unres = ex.parse_list_page(LIST_PAGE, 104, doc("L", 2020, "India", "national_blockwise_categorization"))
        names = [(r["state"], r["assessment_unit_name"], r["official_category"]) for r in recs]
        self.assertIn(("Tamil Nadu", "EGMORE - NUNGAMBAKKA-I", "Over-Exploited"), names)
        self.assertIn(("Madhya Pradesh", "BAROD", "Semi-Critical"), names)
        self.assertIn(("Tamil Nadu", "MUDUKULATHUR", "Saline"), names)
        self.assertFalse(any(r["state"] not in ex.STATE_RX for r in recs))       # Kerala row not taken
        r = next(r for r in recs if r["assessment_unit_name"] == "BAROD")
        self.assertEqual(r["category_original"], "Semi_Critical")                 # original text preserved
        self.assertEqual((r["page"], r["record_id"].split(":")[0]), (104, "L"))
        self.assertEqual(unres, [])


class StateReportTests(unittest.TestCase):
    def test_annexure_i_columns_discovered_from_identities(self):
        recs, unres, info = ex.parse_state_report([TN_ANNEX_I], doc())
        self.assertEqual(len(recs), 4)
        r = recs[0]
        self.assertEqual((r["district"], r["assessment_unit_name"], r["assessment_unit_type"]),
                         ("ARIYALUR", "ANDIMADAM", "FIRKA"))
        self.assertEqual(r["official_category"], "Semi-Critical")
        self.assertEqual(r["stage_of_extraction_pct"], "71.22")
        self.assertEqual(r["annual_groundwater_extraction"], "1150.40")
        self.assertEqual(r["annual_extractable_resource"], "1615.32")
        self.assertEqual(r["annual_groundwater_recharge"], "1794.79")
        saline = recs[3]
        self.assertEqual(saline["official_category"], "Saline")
        self.assertIsNone(saline["stage_of_extraction_pct"])                      # never invented
        self.assertIn("NUMERIC_CELLS_IRREGULAR_VALUES_NOT_ASSIGNED", saline["flags"])

    def test_sectioned_table_comparison_rows_and_totals(self):
        recs, unres, info = ex.parse_state_report([MP_PAGE], doc(coverage="Madhya Pradesh"))
        self.assertEqual([r["assessment_unit_name"] for r in recs], ["Ashoknagar", "Chanderi", "Isagarh"])
        self.assertTrue(all(r["district"] == "ASHOKNAGAR" for r in recs))
        self.assertEqual(recs[1]["stage_of_extraction_pct"], "71.05")
        self.assertIn("SOE_BY_HEADER_POSITION_NOT_CROSS_CHECKED", recs[0]["flags"])
        self.assertEqual(info.get("comparison_rows_skipped"), 1)
        self.assertEqual(info.get("total_rows_skipped"), None)                    # 'DISTRICT TOTAL' has no category

    def test_wrapped_fragments_and_category_codes(self):
        recs, _, _ = ex.parse_state_report([RJ_PAGE], doc(coverage="Rajasthan"))
        names = [r["assessment_unit_name"] for r in recs]
        self.assertEqual(names[:3], ["SARDARSHAHAR", "SUJANGARH", "LAWAN"])
        self.assertIn("NAME_JOINED_FROM_WRAPPED_LINE", recs[0]["flags"])
        self.assertIn("SARDARSH", recs[0]["original_record"])                     # both source lines kept
        self.assertEqual(recs[3]["official_category"], "Semi-Critical")
        self.assertIn("CATEGORY_PRINTED_AS_CODE", recs[3]["flags"])

    def test_district_tables_are_not_unit_labels(self):
        recs, _, info = ex.parse_state_report([DISTRICT_TABLE], doc(coverage="Odisha"))
        self.assertEqual(recs, [])
        self.assertEqual(info["district_level_rows_skipped"], 2)


class RegistryAndDownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="m6_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_reextraction_replaces_instead_of_appending(self):
        reg = Registry(self.tmp / "cp.sqlite")
        recs, _, _ = ex.parse_state_report([TN_ANNEX_I], doc())
        reg.upsert_document("T", title="t")
        reg.replace_records("T", recs, [])
        reg.replace_records("T", recs, [])
        self.assertEqual(reg.con.execute("SELECT COUNT(*) FROM records").fetchone()[0], 4)
        reg.close()

    def test_unchanged_file_is_not_requested_again(self):
        reg = Registry(self.tmp / "cp.sqlite")
        f = self.tmp / "raw" / "D1" / "a.pdf"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"%PDF-1.4 test")
        reg.upsert_document("D1", file_path=str(f), sha256=src.sha256_file(f))

        class NoNetwork:
            def get(self, url):
                raise AssertionError("network used")
        self.assertEqual(src.download_document({"doc_id": "D1", "pnm_id": 1, "title": "x", "assessment_year": 2024,
                                                "coverage": "Odisha", "kind": "state_report"},
                                               self.tmp / "raw", NoNetwork(), reg, {}), "PRESENT_UNCHANGED")
        reg.close()

    def test_refused_access_is_recorded_not_bypassed(self):
        reg = Registry(self.tmp / "cp.sqlite")

        class Refuse:
            calls = []

            def get(self, url):
                self.calls.append(url)
                return 403, {}, b"", url
        f = Refuse()
        st = src.download_document({"doc_id": "D2", "pnm_id": 9, "url": "https://cgwb.gov.in/x.pdf", "title": "x",
                                    "assessment_year": 2025, "coverage": "India", "kind": "national_report"},
                                   self.tmp / "raw", f, reg, {})
        self.assertEqual(st, "ACCESS_REFUSED")
        self.assertEqual(len(f.calls), 2)                                          # direct URL, then repository route
        self.assertEqual(reg.document("D2")["download_status"], "ACCESS_REFUSED")
        reg.close()


if __name__ == "__main__":
    unittest.main()
