"""Level 7C tests: v2 dictionary contract, availability rule, trend and z-score helpers. Offline, no data needed.

    .venv_geo\\Scripts\\python.exe -m unittest discover -s level7c_features/tests -t . -v
"""
from __future__ import annotations

import unittest
from datetime import date

from level7c_features import checks
from tools.level7a_prior_category_coverage import prior


def _row(col, role="FEATURE", avail="OK_OBSERVATION_DATE_LE_CUTOFF"):
    return {"column": col, "role": role, "availability_status": avail, "allowed_as_predictor": role == "FEATURE"}


class TestCutoffAndVintage(unittest.TestCase):
    WC = [("2020", "2021-10-20"), ("2021", "2022-10-28")]

    def test_cutoff(self):
        self.assertEqual(checks.cutoff(2024), date(2023, 3, 31))

    def test_worldcover_vintage_by_year(self):
        self.assertIsNone(checks.latest_vintage(self.WC, 2022))      # C = 2021-03-31: nothing published
        self.assertEqual(checks.latest_vintage(self.WC, 2023), "2020")  # C = 2022-03-31
        self.assertEqual(checks.latest_vintage(self.WC, 2024), "2021")  # C = 2023-03-31
        self.assertEqual(checks.latest_vintage(self.WC, 2025), "2021")

    def test_publication_on_cutoff_day_is_allowed(self):
        self.assertEqual(checks.latest_vintage([("x", "2022-03-31")], 2023), "x")
        self.assertIsNone(checks.latest_vintage([("x", "2022-04-01")], 2023))

    def test_minor_irrigation_census_rule(self):
        # 6th MI census published Aug 2023: only T=2025 could use it (it is left out: no block-level table)
        mi6 = [("MI6", "2023-08-01")]
        self.assertIsNone(checks.latest_vintage(mi6, 2024))
        self.assertEqual(checks.latest_vintage(mi6, 2025), "MI6")


class TestNameRules(unittest.TestCase):
    def test_prior_allowlisted(self):
        self.assertEqual(checks.name_problems("prior_published_category"), [])

    def test_label_derived_blocked(self):
        for c in ("years_since_prior", "category_prev2", "prior2_category", "neighbour_category_share",
                  "district_category_mode", "transition_flag", "target_enc_block"):
            self.assertTrue(checks.name_problems(c), c)

    def test_step4_forbidden(self):
        for c in ("official_stage_pct", "recharge_mcm", "publication_lag", "source_page", "fit_eligible_heldout_2024",
                  "gwl_ms4_depth"):
            self.assertTrue(checks.name_problems(c), c)

    def test_new_names_clean(self):
        for c in ("gwl_manual_pre_monsoon_trend_m_per_yr", "imd_monsoon_jjas_total_mm", "worldcover_cropland_share",
                  "worldpop_density_per_km2", "state_categorical", "gwl_manual_fluctuation_m_state_year_z"):
            self.assertEqual(checks.name_problems(c), [], c)


class TestDictionaryContract(unittest.TestCase):
    def test_rejects_years_since_prior_as_predictor(self):
        self.assertTrue(checks.dictionary_problems([_row("years_since_prior")]))

    def test_rejects_pending_availability_predictor(self):
        p = checks.dictionary_problems([_row("imd_monsoon_jjas_total_mm", avail="UNKNOWN_PUBLICATION_DATE")])
        self.assertTrue(any("availability" in x for x in p))

    def test_rejects_feature_role_not_predictor(self):
        r = _row("gwl_manual_n_stations")
        r["allowed_as_predictor"] = False
        self.assertTrue(checks.dictionary_problems([r]))

    def test_quality_column_not_predictor_ok(self):
        self.assertEqual(checks.dictionary_problems([_row("gwl_manual_n_stations", role="QUALITY", avail="")]), [])

    def test_duplicates(self):
        self.assertTrue(checks.dictionary_problems([_row("a_x"), _row("a_x")]))

    def test_build_v2_dictionary_passes(self):
        try:
            from level7c_features import build_v2
        except ImportError as e:      # build_v2 imports Step 4 code that needs the project tree only
            self.skipTest(f"build_v2 not importable here: {e}")
        d = build_v2.dictionary()
        self.assertEqual(checks.dictionary_problems(d), [])
        by = {r["column"]: r for r in d}
        for m in ("manual", "telemetric"):
            self.assertEqual(by[f"gwl_{m}_n_stations"]["role"], "QUALITY")
            self.assertFalse(by[f"gwl_{m}_n_stations"]["allowed_as_predictor"])
        self.assertFalse(by["years_since_prior"]["allowed_as_predictor"])
        self.assertTrue(by["prior_published_category"]["allowed_as_predictor"])
        preds = [r for r in d if r["allowed_as_predictor"]]
        self.assertFalse([r["column"] for r in preds if r["column"].startswith("imd_")])
        for r in preds:   # every predictor documents source and availability; static ones carry a publication date
            self.assertTrue(r["source"] and r["availability_status"], r["column"])
            if r["availability_status"] == "OK_VINTAGE_PUBLISHED_LE_CUTOFF":
                self.assertTrue(r["publication_date"], r["column"])


class TestPriorRule(unittest.TestCase):
    IDX = {"B1": [(2020, "Safe", "2022-01-31"), (2022, "Critical", "2022-11-09"), (2017, "Over-Exploited", None)]}

    def test_gate(self):
        self.assertEqual(prior(self.IDX, "B1", 2022)[0], "MISSING")    # C = 2021-03-31; 2020 label out 2022-01-31
        self.assertEqual(prior(self.IDX, "B1", 2023), ("Safe", "2020", ""))   # 2022 label not yet published
        self.assertEqual(prior(self.IDX, "B1", 2024), ("Critical", "2022", ""))
        self.assertEqual(prior(self.IDX, "B9", 2024)[0], "MISSING")

    def test_unknown_date_never_used(self):
        self.assertEqual(prior({"B": [(2017, "Safe", None)]}, "B", 2025)[0], "MISSING")

    def test_conflict(self):
        idx = {"B": [(2020, "Safe", "2022-01-31"), (2020, "Critical", "2022-01-31")]}
        self.assertEqual(prior(idx, "B", 2023), ("MISSING", "2020", "CONFLICTING_SAME_YEAR_LABELS"))


class TestHelpers(unittest.TestCase):
    def test_sen_slope(self):
        self.assertAlmostEqual(checks.sen_slope([(2020, 1.0), (2021, 2.0), (2022, 3.0)]), 1.0)
        self.assertAlmostEqual(checks.sen_slope([(2020, 1.0), (2021, 2.0), (2022, 3.0), (2023, 4.0), (2024, 100.0)]), 1.0)  # outlier-robust
        self.assertIsNone(checks.sen_slope([(2020, 1.0)]))
        self.assertIsNone(checks.sen_slope([(2020, 1.0), (2020, 2.0)]))

    def test_zscores(self):
        self.assertEqual(checks.zscores([1.0, 2.0, None]), [None, None, None])
        z = checks.zscores([1.0, 2.0, 3.0, 4.0, 5.0, None])
        self.assertAlmostEqual(z[2], 0.0)
        self.assertIsNone(z[5])
        self.assertEqual(checks.zscores([2.0] * 6), [None] * 6)


if __name__ == "__main__":
    unittest.main()
