"""The single-pass window tree must give exactly the results of the per-window recursive query."""
from __future__ import annotations

import sqlite3
import unittest

from level1_groundwater.src import m3_data as dat


class ScopeStatusTreeTests(unittest.TestCase):
    def test_matches_recursive_query_including_splits(self):
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE windows (window_id TEXT PRIMARY KEY, parent_window_id TEXT, status TEXT, "
                    "record_count INTEGER, last_error_category TEXT, last_error_detail TEXT, status_reason TEXT)")
        rows = [("a", None, "SPLIT", 0), ("a1", "a", "VERIFIED_COMPLETE", 5), ("a2", "a", "SPLIT", 0),
                ("a2x", "a2", "REVIEW_REQUIRED", 0), ("a2y", "a2", "PENDING", 0), ("b", None, "VERIFIED_EMPTY", 0),
                ("c", None, "FAILED", 0)]
        con.executemany("INSERT INTO windows VALUES (?,?,?,?,NULL,NULL,'r')", rows)
        tree = dat._window_tree(con)
        ids = ["a", "b", "c", "a2", "missing"]
        for i in ids:
            self.assertEqual(dat._tree_leaves(tree, i), dat._leaf_statuses(con, i), i)
        counts, problems, verified = dat._scope_status(con, ids)
        self.assertEqual(counts, {"FAILED": 1, "PENDING": 2, "REVIEW_REQUIRED": 2, "VERIFIED_COMPLETE": 1,
                                  "VERIFIED_EMPTY": 1})
        self.assertEqual(verified, 5)
        self.assertEqual([p["planned_window_id"] for p in problems], ["a", "c", "a2"])


if __name__ == "__main__":
    unittest.main()
