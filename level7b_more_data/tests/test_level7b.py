"""Level 7B unit tests (offline). The geometry tests need shapely (.venv_geo) and are skipped without it."""
import calendar
import tempfile
import unittest
from pathlib import Path

import numpy as np

from level7b_more_data import imd_download as dl

try:
    import shapely.geometry as sg
    from level7b_more_data import imd_block_rainfall as br
    from level7b_more_data import h12_extension as ext
except ImportError:                                     # .venv has no shapely
    sg = br = ext = None


class DownloadFormatTests(unittest.TestCase):
    def test_expected_bytes(self):
        self.assertEqual(dl.expected_bytes(2022), 135 * 129 * 4 * 365)
        self.assertEqual(dl.expected_bytes(2024), 135 * 129 * 4 * 366)

    def _write(self, d: Path, year: int, fill) -> Path:
        nd = 366 if calendar.isleap(year) else 365
        g = np.full((nd, dl.NLAT, dl.NLON), dl.MISSING, dtype="<f4")
        fill(g)
        p = d / dl.file_name(year)
        g.tofile(p)
        return p

    def test_orientation_probes_pass_for_correct_layout(self):
        with tempfile.TemporaryDirectory() as t:
            def fill(g):
                j, i = round((23 - dl.LAT0) / dl.STEP), round((78 - dl.LON0) / dl.STEP)
                g[:, j, i] = 5.0
            v = dl.validate_values(self._write(Path(t), 2022, fill), 2022)
            self.assertEqual(v["problems"], [])
            self.assertEqual(v["cells_with_any_value"], 1)

    def test_orientation_probes_fail_for_flipped_layout(self):
        with tempfile.TemporaryDirectory() as t:
            def fill(g):                                  # land written north-to-south by mistake
                j, i = round((23 - dl.LAT0) / dl.STEP), round((78 - dl.LON0) / dl.STEP)
                g[:, dl.NLAT - 1 - j, i] = 5.0
            v = dl.validate_values(self._write(Path(t), 2022, fill), 2022)
            self.assertIn("orientation probes failed", v["problems"])

    def test_negative_values_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            def fill(g):
                j, i = round((23 - dl.LAT0) / dl.STEP), round((78 - dl.LON0) / dl.STEP)
                g[:, j, i] = 5.0
                g[0, j, i] = -3.0
            v = dl.validate_values(self._write(Path(t), 2022, fill), 2022)
            self.assertIn("negative non-missing values", v["problems"])

    def test_years_outside_authorization_refused(self):
        with self.assertRaises(RuntimeError):
            dl.run([2017])


@unittest.skipIf(sg is None, "needs shapely (.venv_geo)")
class CellWeightTests(unittest.TestCase):
    def test_polygon_equal_to_one_cell(self):
        c = sg.box(78 - 0.125, 23 - 0.125, 78 + 0.125, 23 + 0.125)
        w = br.cell_weights(c)
        self.assertEqual(len(w), 1)
        j, i, _, frac = w[0]
        self.assertEqual((j, i), (round((23 - 6.5) / 0.25), round((78 - 66.5) / 0.25)))
        self.assertAlmostEqual(frac, 1.0, places=9)

    def test_polygon_straddling_two_cells_splits_by_area(self):
        p = sg.box(78.0, 23 - 0.1, 78.25, 23 + 0.1)          # half in cell 78.0, half in 78.25
        w = br.cell_weights(p)
        self.assertEqual(len(w), 2)
        a, b = (x[2] for x in w)
        self.assertAlmostEqual(a / (a + b), 0.5, places=9)

    def test_latitude_factor(self):
        p = sg.box(78 - 0.125, 23.0, 78 + 0.125, 23.25)       # half in the 23.0 row, half in 23.25
        w = sorted(br.cell_weights(p))
        self.assertLess(w[1][2], w[0][2])                    # the northern half weighs slightly less


@unittest.skipIf(ext is None, "needs shapely (.venv_geo)")
class KeralaLiftTests(unittest.TestCase):
    BASE = {"state": "Kerala", "unit_type": "BLOCK", "unit_identity_system": "LGD_BLOCK", "unit_identity": "6010",
            "polygon_vintage": "2017 (LGD 2017 block boundaries)", "training_eligibility": "NO",
            "source_record_id": "X"}

    def test_scope_only_row_becomes_eligible(self):
        r = ext.lift_kerala(dict(self.BASE, exclusion_reason="OUTSIDE_PILOT_SCOPE(Kerala)"))
        self.assertEqual((r["training_eligibility"], r["exclusion_reason"], r["polygon_vintage"]), ("YES", "", "2017"))
        self.assertEqual(r["polygon_vintage_step2_v2"], "2017 (LGD 2017 block boundaries)")

    def test_other_reasons_keep_row_ineligible(self):
        r = ext.lift_kerala(dict(self.BASE, exclusion_reason="OUTSIDE_PILOT_SCOPE(Kerala);"
                                 "BOUNDARY_NOT_VINTAGE_VERIFIED(UNIT_IDENTITY_CONFLICT)"))
        self.assertEqual(r["training_eligibility"], "NO")
        self.assertEqual(r["exclusion_reason"], "BOUNDARY_NOT_VINTAGE_VERIFIED(UNIT_IDENTITY_CONFLICT)")

    def test_other_states_unchanged(self):
        row = {"state": "Rajasthan", "exclusion_reason": "", "training_eligibility": "YES", "polygon_vintage": "2017"}
        r = ext.lift_kerala(dict(row))
        self.assertEqual({k: r[k] for k in row}, row)
        self.assertEqual(r["level7b_change"], "")

    def test_scope_only_row_without_lgd_identity_refused(self):
        with self.assertRaises(RuntimeError):
            ext.lift_kerala(dict(self.BASE, unit_identity="", exclusion_reason="OUTSIDE_PILOT_SCOPE(Kerala)"))

    def test_kerala_row_without_scope_token_refused(self):
        with self.assertRaises(RuntimeError):
            ext.lift_kerala(dict(self.BASE, exclusion_reason=""))


if __name__ == "__main__":
    unittest.main()
