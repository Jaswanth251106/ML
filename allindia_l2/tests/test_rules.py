import unittest
from datetime import date

from allindia_l2 import build, rules


class TierTests(unittest.TestCase):
    def test_tiers_only_move_down(self):
        self.assertEqual(rules.unit_tier("Bihar", "GEOMETRY_CERTIFIED", "", True), ("A", ""))
        self.assertEqual(rules.unit_tier("Bihar", "GEOMETRY_REVIEW", "", True)[0], "C")
        self.assertEqual(rules.unit_tier("Bihar", "GEOMETRY_CERTIFIED", "POLYGON_SHARED_BY_2_LABEL_ROWS", True)[0], "C")
        self.assertEqual(rules.unit_tier("Bihar", "GEOMETRY_CERTIFIED", "", False)[0], "B")
        self.assertEqual(rules.unit_tier("Sikkim", "GEOMETRY_CERTIFIED", "", False), ("B", ""))
        self.assertEqual(rules.unit_tier("Gujarat", "GEOMETRY_CERTIFIED", "", True), ("C", ""))

    def test_holdout(self):
        self.assertEqual(rules.holdout_status("Rajasthan", 2025), "SEEN_ONCE")
        self.assertEqual(rules.holdout_status("Kerala", 2025), "SEALED")
        self.assertEqual(rules.holdout_status("Kerala", 2024), "DEVELOPMENT")


class PriorTests(unittest.TestCase):
    def test_boundary_and_direction(self):
        self.assertAlmostEqual(rules.boundary_distance(85.0), -5.0)
        self.assertAlmostEqual(rules.boundary_distance(80.0), 10.0)      # tie 70/90 -> lower boundary
        self.assertTrue(rules.near_boundary(101.0))
        self.assertFalse(rules.near_boundary(40.0))
        self.assertFalse(rules.near_boundary(None))
        self.assertEqual(rules.direction("Safe", "Critical"), "worse")
        self.assertEqual(rules.direction("Over-Exploited", "Safe"), "better")
        self.assertEqual(rules.direction("Safe", "Saline"), "NA_SALINE")

    def test_prior_uses_only_labels_available_by_cutoff(self):
        h = [(2020, "Safe", None, "2022-01-31"), (2022, "Critical", 95.0, "2022-11-09"),
             (2023, "Over-Exploited", 104.0, "2025-01-10")]
        p = rules.prior_features(h, 2024)                 # C = 2023-03-31: 2023 label not yet out
        self.assertEqual((p["prior_published_category"], p["prior_assessment_year"]), ("Critical", 2022))
        self.assertIsNone(p["prior_soe_change_pct"])      # 2020 SoE unknown
        p = rules.prior_features(h + [(2024, "Safe", 60.0, "2025-01-10")], 2026)
        self.assertAlmostEqual(p["prior_soe_change_pct"], 60.0 - 104.0)
        self.assertEqual(rules.prior_features(h, 2022)["prior_published_category"], "MISSING")
        self.assertLessEqual(date.fromisoformat(rules.prior_features(h, 2025)["prior_availability"]),
                             rules.cutoff(2025))

    def test_name_guard(self):
        for c in rules.PRIOR_ALLOWLIST:
            self.assertEqual(rules.name_problems_v3(c), [])
        self.assertTrue(rules.name_problems_v3("soe_pct_next"))
        self.assertTrue(rules.name_problems_v3("years_since_prior"))
        self.assertTrue(rules.name_problems_v3("official_category"))
        self.assertTrue(rules.name_problems_v3("gwl_ms4_depth"))

    def test_v3_dictionary_passes_and_counts_are_quality(self):
        fd = build.dictionary()
        self.assertEqual(rules.dictionary_problems_v3(fd), [])
        pred = {r["column"] for r in fd if r["allowed_as_predictor"]}
        self.assertTrue(rules.PRIOR_ALLOWLIST <= pred)
        self.assertFalse({c for c in pred if "n_stations" in c or "aquifer" in c or "mi_wells" in c})


class GwlTests(unittest.TestCase):
    def test_collapse_days_drops_conflicts_keeps_duplicates(self):
        d1, d2 = date(2021, 5, 1), date(2021, 11, 1)
        kept, bad = build.collapse_days({d1: {3.5}, d2: {4.0, 4.2}})
        self.assertEqual((kept, bad), ({d1: 3.5}, 1))

    def test_merge_districts_contains_both(self):
        sq = lambda x: {"type": "Polygon", "coordinates": [[[x, 0], [x + 1, 0], [x + 1, 1], [x, 1], [x, 0]]]}
        lay = build.s4.PolygonLayer()
        lay.add("S", {"state": "S"}, build._merge([sq(70), sq(72)]))
        self.assertEqual(lay.containing(70.5, 0.5), ["S"])
        self.assertEqual(lay.containing(72.5, 0.5), ["S"])
        self.assertEqual(lay.containing(71.5, 0.5), [])


if __name__ == "__main__":
    unittest.main()
