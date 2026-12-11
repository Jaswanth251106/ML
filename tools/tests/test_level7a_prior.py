"""Level 7A: ADR-0019 prior_published_category rule (tools/level7a_prior_category_coverage.py)."""
import unittest

from tools.level7a_prior_category_coverage import cutoff, prior


class PriorRuleTests(unittest.TestCase):
    def test_cutoff_is_31_march_of_previous_year(self):
        self.assertEqual(cutoff(2024), "2023-03-31")

    def test_latest_available_earlier_label_wins(self):
        idx = {"B1": [(2020, "Safe", "2022-01-31"), (2022, "Critical", "2022-11-09")]}
        self.assertEqual(prior(idx, "B1", 2024), ("Critical", "2022", ""))
        self.assertEqual(prior(idx, "B1", 2023), ("Safe", "2020", ""))  # 2022 label not public by 2022-03-31

    def test_label_published_after_cutoff_is_not_used(self):
        idx = {"B1": [(2022, "Safe", "2023-06-07")]}
        self.assertEqual(prior(idx, "B1", 2024)[0], "MISSING")

    def test_unknown_date_stays_missing(self):
        idx = {"B1": [(2017, "Over-Exploited", None), (2017, "Safe", "")]}
        self.assertEqual(prior(idx, "B1", 2022)[0], "MISSING")

    def test_same_or_later_year_is_never_a_prior(self):
        idx = {"B1": [(2024, "Safe", "2020-01-01")]}
        self.assertEqual(prior(idx, "B1", 2024)[0], "MISSING")

    def test_conflicting_same_year_labels_give_missing(self):
        idx = {"B1": [(2023, "Safe", "2024-02-20"), (2023, "Critical", "2024-02-20")]}
        self.assertEqual(prior(idx, "B1", 2025), ("MISSING", "2023", "CONFLICTING_SAME_YEAR_LABELS"))

    def test_other_units_are_ignored(self):
        idx = {"B2": [(2020, "Safe", "2022-01-31")]}
        self.assertEqual(prior(idx, "B1", 2023)[0], "MISSING")


if __name__ == "__main__":
    unittest.main()
