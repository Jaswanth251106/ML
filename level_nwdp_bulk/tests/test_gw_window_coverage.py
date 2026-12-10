from __future__ import annotations

import unittest
from pathlib import Path

from level_nwdp_bulk import gw_window_coverage as g
from level_nwdp_bulk.geo import Districts


def row(agency="CGWB", day="2024-03-05", unit="m", district="Cuttack", mode="Manual", value="1.2"):
    return {"agency": agency, "district_label": district, "district_lgd": "", "obs_date": day, "unit": unit,
            "mode": mode, "value": value}


class WindowCoverageTests(unittest.TestCase):
    def index(self, rows):
        idx: dict = {}
        wanted = {("Odisha", "name:cuttack", "2024-03")}
        g.index_rows(rows, "Odisha", Districts(Path("absent.csv")), wanted, idx)
        return idx.get(("Odisha", "name:cuttack", "2024-03"))

    def cls(self, rows, agency="CGWB", start="2024-03-01", end="2024-04-01"):
        return g.classify(self.index(rows), agency, start, end)["evidence_class"]

    def test_classes(self):
        self.assertEqual(self.cls([row()]), g.SAME_AGENCY_M)
        self.assertEqual(self.cls([row(unit="UNKNOWN")]), g.SAME_AGENCY_NOUNIT)
        self.assertEqual(self.cls([row(agency="Odisha GW")]), g.OTHER_AGENCY)
        self.assertEqual(self.cls([row(district="Puri")]), g.NO_ROWS)
        self.assertEqual(self.cls([row(value="")]), g.NO_ROWS)

    def test_split_window_counts_only_its_days(self):
        self.assertEqual(self.cls([row(day="2024-03-05")], start="2024-03-16"), g.NO_ROWS)
        self.assertEqual(self.cls([row(day="2024-03-16")], start="2024-03-01", end="2024-03-16"), g.NO_ROWS)


if __name__ == "__main__":
    unittest.main()
