from __future__ import annotations

import sqlite3
import unittest
from types import SimpleNamespace

from level2_rainfall.src.rainfall_collector import Collector as C


class PresplitTests(unittest.TestCase):
    def make(self, done_rows):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE windows (unit_id TEXT, start_date TEXT, end_date TEXT, status TEXT, records_saved INT)")
        if done_rows is not None:
            con.execute("INSERT INTO windows VALUES ('u','2020-01-01','2020-01-10','COMPLETE',?)", (done_rows,))
        c = C.__new__(C)
        c.cp = SimpleNamespace(conn=con)
        c.size, c.max_pages, c.min_days = 1000, 20, 1
        c.split = []
        c._split_or_review = lambda w, reason: c.split.append(reason)
        return c

    def window(self, **kw):
        return {"window_id": "w", "unit_id": "u", "start_date": "2021-01-01", "end_date": "2021-12-31",
                "pages_done": 0, "attempts": 0, "empty_confirmations": 0, **kw}

    def test_dense_unit_is_split_without_a_request(self):
        c = self.make(1000)                                 # 100 rows/day, 36,500 a year
        self.assertTrue(c._presplit(self.window()))
        self.assertEqual(len(c.split), 1)

    def test_unknown_one_page_started_and_minimum_windows_are_fetched(self):
        self.assertFalse(self.make(None)._presplit(self.window()))
        self.assertFalse(self.make(20)._presplit(self.window()))          # 730 rows a year: one page
        self.assertFalse(self.make(1000)._presplit(self.window(pages_done=3)))
        self.assertFalse(self.make(1000)._presplit(self.window(attempts=1)))
        self.assertFalse(self.make(10**7)._presplit(self.window(end_date="2021-01-01")))

    def test_later_empty_periods_lower_the_prediction(self):
        c = self.make(1000)
        for month in ("02", "03", "04"):
            c.cp.conn.execute("INSERT INTO windows VALUES ('u',?,?,'CONFIRMED_EMPTY',0)",
                              (f"2020-{month}-01", f"2020-{month}-28"))
        self.assertFalse(c._presplit(self.window()))

    def test_only_earlier_windows_of_the_same_unit_predict(self):
        self.assertFalse(self.make(1000)._presplit(self.window(unit_id="other")))
        self.assertFalse(self.make(1000)._presplit(self.window(start_date="2019-01-01", end_date="2019-12-31")))


if __name__ == "__main__":
    unittest.main()
