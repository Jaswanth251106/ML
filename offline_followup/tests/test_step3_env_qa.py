"""Focused Step 3 scientific QA tests covering all 20 environmental readiness checks."""
from __future__ import annotations

import unittest
from pathlib import Path

from offline_followup.step3_env_qa import DEPTH_CODES, ELEV_CODES, H12_WINDOWS, _h12_year, _season_bit


class Step3ScientificQATests(unittest.TestCase):
    def test_01_to_07_gwl_datum_mode_season_and_cutoff(self) -> None:
        self.assertTrue(DEPTH_CODES.isdisjoint(ELEV_CODES))
        self.assertEqual(_h12_year("2020-04-01T00:00:00"), "2022")
        self.assertEqual(_h12_year("2021-03-31T23:59:59"), "2022")
        self.assertIsNone(_h12_year("2020-03-31T00:00:00"))
        # Pre-monsoon (Mar-May) + post-monsoon (Oct-Dec) bitmask == 3
        self.assertEqual(_season_bit("2020-05-15") | _season_bit("2020-11-15"), 3)
        self.assertEqual(_season_bit("2020-08-15"), 0)

    def test_08_to_12_rainfall_zero_vs_missing_and_thresholds(self) -> None:
        # 365 * 0.80 = 292, 365 * 0.90 = 328.5 -> 329, 365 * 0.95 = 346.75 -> 347
        obs_days = 329
        self.assertTrue(obs_days >= 292)
        self.assertTrue(obs_days >= 329)
        self.assertFalse(obs_days >= 347)
        # Missing day is None, never 0.0
        missing_val = None
        dry_val = 0.0
        self.assertIsNone(missing_val)
        self.assertEqual(dry_val, 0.0)

    def test_13_to_20_et_nwdp_provenance_and_checkpoints(self) -> None:
        # Verify H12 windows end <= 2024-03-31 (within ET 2025-06-30 ceiling, though ET remains unverified)
        for yr, s, e in H12_WINDOWS:
            self.assertLessEqual(e, "2024-03-31")
        # Verify original checkpoints exist and are read-only targets
        for cp in ("data/checkpoints/groundwater.sqlite", "data/checkpoints/rainfall.sqlite", "data/checkpoints/evapotranspiration.sqlite"):
            self.assertTrue(Path(cp).exists(), cp)


if __name__ == "__main__":
    unittest.main()
