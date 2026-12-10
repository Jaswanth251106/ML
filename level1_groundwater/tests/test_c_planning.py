"""Test group C: request planning."""
import unittest
from datetime import date

from level1_groundwater.src import collector as col
from level1_groundwater.src import request_planner as rp

from .helpers import PAIR, CollectorMixin

TODAY = date(2026, 12, 2)
P = rp.Pair("Tamil Nadu", "COIMBATORE", "CGWB")


class ReplanOverlapTests(CollectorMixin, unittest.TestCase):
    """Re-planning never creates a second request for days that are already planned (M2 remediation)."""

    def spans(self):
        return sorted((w["api_startdate"], w["api_enddate"]) for w in self.windows() if w["status"] != "SPLIT")

    def test_later_end_date_plans_only_the_new_days(self):
        self.make()
        self.plan(end="2024-01-15")
        res = self.plan(end="2024-01-31")
        self.assertEqual(res["windows_new"], 1)
        self.assertEqual(len(res["windows_overlap_adjusted"]), 1)
        self.assertEqual(self.spans(), [("2024-01-01", "2024-01-15"), ("2024-01-16", "2024-01-31")])

    def test_open_ended_window_then_next_day(self):
        self.make()
        self.ctx.today = date(2026, 12, 2)
        col.cmd_plan(self.ctx, [], [], [], [PAIR], "2026-12-01", None, True, False)
        self.assertEqual([w["open_ended"] for w in self.windows()], [1])
        self.ctx.today = date(2026, 12, 5)
        res = col.cmd_plan(self.ctx, [], [], [], [PAIR], "2026-12-01", None, True, False)
        self.assertEqual(res["windows_new"], 1)
        self.assertEqual(self.spans(), [("2026-12-01", "2026-12-02"), ("2026-12-03", "2026-12-05")])

    def test_fully_covered_and_identical_replans_add_nothing(self):
        self.make()
        self.plan(start="2024-01-01", end="2024-03-31")
        self.assertEqual(self.plan(start="2024-01-01", end="2024-03-31")["windows_new"], 0)
        res = self.plan(start="2024-02-10", end="2024-02-20")
        self.assertEqual(res["windows_new"], 0)
        self.assertEqual(len(self.spans()), 3)

    def test_case_variant_of_existing_window_with_other_bounds_is_not_requested_twice(self):
        self.make()
        self.plan(end="2024-01-15")
        res = self.plan(end="2024-01-31", pair="Tamil Nadu|Coimbatore|CGWB")
        self.assertEqual(res["windows_new"], 1)
        self.assertEqual(self.spans(), [("2024-01-01", "2024-01-15"), ("2024-01-16", "2024-01-31")])


class PlannerTests(unittest.TestCase):
    def test_starts_2020_01_01_monthly_half_open(self):
        ws = rp.plan([P], "GWATERLVL", date(2020, 1, 1), date(2020, 3, 31), 1, 1000, TODAY)
        self.assertEqual([(w.start_date, w.end_exclusive, w.api_startdate, w.api_enddate) for w in ws], [
            ("2020-01-01", "2020-02-01", "2020-01-01", "2020-01-31"),
            ("2020-02-01", "2020-03-01", "2020-02-01", "2020-02-29"),    # leap year
            ("2020-03-01", "2020-04-01", "2020-03-01", "2020-03-31")])

    def test_non_leap_february_and_year_boundary(self):
        ws = rp.plan([P], "GWATERLVL", date(2020, 12, 1), date(2021, 2, 28), 1, 1000, TODAY)
        self.assertEqual([(w.api_startdate, w.api_enddate) for w in ws],
                         [("2020-12-01", "2020-12-31"), ("2021-01-01", "2021-01-31"), ("2021-02-01", "2021-02-28")])

    def test_mid_month_start_and_multi_month_windows(self):
        ws = rp.plan([P], "GWATERLVL", date(2020, 1, 15), date(2020, 6, 30), 3, 1000, TODAY)
        self.assertEqual([(w.api_startdate, w.api_enddate) for w in ws],
                         [("2020-01-15", "2020-03-31"), ("2020-04-01", "2020-06-30")])

    def test_dynamic_current_date_limit_and_open_window(self):
        ws = rp.plan([P], "GWATERLVL", date(2026, 11, 1), date(2027, 6, 30), 1, 1000, TODAY)
        self.assertEqual([(w.api_startdate, w.api_enddate, w.open_ended) for w in ws],
                         [("2026-11-01", "2026-11-30", 0), ("2026-12-01", "2026-12-02", 1)])

    def test_future_requests_refused(self):
        with self.assertRaises(rp.PlanError):
            rp.make_window("GWATERLVL", "TN", "X", "CGWB", date(2026, 12, 3), date(2026, 12, 4), 1000, TODAY)
        with self.assertRaises(rp.PlanError):
            rp.plan([P], "GWATERLVL", date(2019, 12, 1), date(2020, 1, 31), 1, 1000, TODAY)

    def test_stable_ids_and_duplicate_prevention(self):
        a = rp.plan([P, P], "GWATERLVL", date(2020, 1, 1), date(2020, 12, 31), 1, 1000, TODAY)
        b = rp.plan([P], "GWATERLVL", date(2020, 1, 1), date(2020, 12, 31), 1, 1000, TODAY)
        self.assertEqual(len(a), 12)
        self.assertEqual([w.window_id for w in a], [w.window_id for w in b])
        self.assertEqual(len({w.window_id for w in a}), 12)
        c = rp.plan([P], "GWATERLVL", date(2020, 1, 1), date(2020, 12, 31), 1, 500, TODAY)
        self.assertNotEqual(a[0].window_id, c[0].window_id)

    def test_split_tiles_parent(self):
        w = rp.make_window("GWATERLVL", "TN", "X", "CGWB", date(2020, 2, 1), date(2020, 3, 1), 1000, TODAY)
        kids = rp.split_window(w, 1, TODAY)
        self.assertEqual([(k.start_date, k.end_exclusive) for k in kids],
                         [("2020-02-01", "2020-02-15"), ("2020-02-15", "2020-03-01")])
        self.assertTrue(all(k.parent_window_id == w.window_id and k.depth == 1 for k in kids))
        one_day = rp.make_window("GWATERLVL", "TN", "X", "CGWB", date(2020, 2, 1), date(2020, 2, 2), 1000, TODAY)
        self.assertIsNone(rp.split_window(one_day, 1, TODAY))

    def test_same_day_window(self):
        w = rp.make_window("GWATERLVL", "TN", "X", "CGWB", date(2024, 2, 17), date(2024, 2, 18), 1000, TODAY)
        self.assertEqual((w.api_startdate, w.api_enddate), ("2024-02-17", "2024-02-17"))

    def test_plan_validation_detects_gaps(self):
        ws = rp.plan([P], "GWATERLVL", date(2020, 1, 1), date(2020, 3, 31), 1, 1000, TODAY)
        with self.assertRaises(rp.PlanError):
            rp.validate_plan([ws[0], ws[2]], date(2020, 1, 1), date(2020, 3, 31))

    def test_filters(self):
        pairs = [P, rp.Pair("Rajasthan", "JAIPUR", "CGWB"), rp.Pair("Rajasthan", "JAIPUR", "Rajasthan GW")]
        self.assertEqual(rp.filter_pairs(pairs, states=["rajasthan"]), pairs[1:])
        self.assertEqual(rp.filter_pairs(pairs, agencies=["cgwb"]), [pairs[0], pairs[1]])
        self.assertEqual(rp.filter_pairs(pairs, districts=["coimbatore"]), [P])

    def test_case_variants_are_one_request(self):
        pairs = [rp.Pair("Rajasthan", "Jaipur", "CGWB"), rp.Pair("Rajasthan", "JAIPUR", "CGWB"),
                 rp.Pair("Rajasthan", "JAIPUR", "Rajasthan GW"), P]
        kept, dropped = rp.casefold_variants(pairs)
        self.assertEqual(kept, [rp.Pair("Rajasthan", "JAIPUR", "CGWB"), rp.Pair("Rajasthan", "JAIPUR", "Rajasthan GW"), P])
        self.assertEqual(dropped, [(rp.Pair("Rajasthan", "Jaipur", "CGWB"), rp.Pair("Rajasthan", "JAIPUR", "CGWB"))])
        self.assertEqual(set(rp.casefold_variants(list(reversed(pairs)))[0]), set(kept))   # order-independent choice


if __name__ == "__main__":
    unittest.main()
