import unittest

from tools import allindia_l1_label_availability as la

APPROVED = {"2017": {"availability_date": None, "status": "UNKNOWN", "note": "x"},
            "2020": {"availability_date": "2022-01-31", "status": "OK", "source": "ES"},
            "2022": {"availability_date": "2022-11-09", "status": "OK", "source": "PIB"}}
INV = {"CGWB-BLOCK-2023": "2025-01-10", "FULL": "2024-02-20", "PART": "2023-12-01"}


def get(recs, y, s):
    return next(r for r in recs if r["assessment_year"] == y and r["state"] == s)


class StateYearDates(unittest.TestCase):
    def test_rule(self):
        rows = [(2023, "A", "CGWB-BLOCK-2023", u) for u in ("u1", "u2")] + \
               [(2023, "A", "FULL", u) for u in ("u1", "u2", "u3")] + \
               [(2023, "B", "CGWB-BLOCK-2023", u) for u in ("v1", "v2")] + [(2023, "B", "PART", "v1")] + \
               [(2023, "C", "FULL", "w1")]
        recs = la.state_year_dates(rows, INV, APPROVED)
        self.assertEqual(get(recs, 2023, "A")["availability_date"], "2024-02-20")      # complete state document
        self.assertEqual(get(recs, 2023, "B")["availability_date"], "2025-01-10")      # partial doc never sets it
        self.assertEqual(get(recs, 2023, "C")["status"], "UNKNOWN_NOT_IN_NATIONAL_BLOCKWISE")
        self.assertEqual(get(recs, 2017, "A")["status"], "UNKNOWN")
        self.assertEqual(get(recs, 2021, "A")["status"], "NO_NATIONAL_ASSESSMENT")
        self.assertEqual(get(recs, 2022, "B")["availability_date"], "2022-11-09")

    def test_posting_parse(self):
        self.assertEqual(la.posting("catalogue posting date 06 Jun,2023"), "2023-06-06")
        self.assertIsNone(la.posting(""))


if __name__ == "__main__":
    unittest.main()
