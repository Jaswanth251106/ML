"""Level 2 report tool: persistence rule, statistics and PNG writer (synthetic rows; no live data)."""
from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from tools import level2_dataset_report as rep


def row(state="Rajasthan", t="2023", cat="Safe", prior="", **feats):
    r = {"state": state, "target_year": t, "official_category": cat, "baseline_persistence_prior_category": prior}
    r.update(feats)
    return r


class PersistenceTests(unittest.TestCase):
    def test_rate_excludes_rows_without_prior(self):
        rows = [row(cat="Safe", prior="Safe"), row(cat="Critical", prior="Over-Exploited"),
                row(cat="Safe", prior=""), row(state="Odisha", cat="Safe", prior="Safe")]
        p = rep.persistence(rows)
        self.assertEqual(p["overall"]["rows"], 4)
        self.assertEqual(p["overall"]["rows_with_prior"], 3)
        self.assertEqual(p["overall"]["same_as_prior"], 2)
        self.assertAlmostEqual(p["overall"]["persistence_rate"], 2 / 3)
        self.assertAlmostEqual(p["overall"]["prior_coverage"], 3 / 4)
        self.assertEqual(p["by_state"]["Rajasthan"]["rows_with_prior"], 2)
        self.assertEqual(p["by_class"]["Critical"]["persistence_rate"], 0.0)
        self.assertIsNone(p["by_state"]["Madhya Pradesh"]["persistence_rate"])

    def test_missing_and_medians_never_treat_blank_as_zero(self):
        rows = [row(cat="Safe", f="1.0"), row(cat="Safe", f=""), row(cat="Safe", f="3.0")]
        self.assertAlmostEqual(rep.missing_pct(rows, ["f"])["f"], 100 / 3)
        self.assertEqual(rep.class_medians(rows, ["f"])["f"]["Safe"], (2.0, 2))

    def test_correlation_needs_five_pairs(self):
        rows = [row(a=str(i), b=str(2 * i)) for i in range(4)]
        self.assertIsNone(rep.correlation(rows, ["a", "b"])[("a", "b")][0])
        rows.append(row(a="4", b="8"))
        self.assertAlmostEqual(rep.correlation(rows, ["a", "b"])[("a", "b")][0], 1.0)


class PngTests(unittest.TestCase):
    def test_png_is_valid(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.png"
            cv = rep.Canvas(40, 20)
            cv.text(1, 1, "AB 12%")
            cv.save(p)
            b = p.read_bytes()
            self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
            w, h = struct.unpack(">II", b[16:24])
            self.assertEqual((w, h), (40, 20))
            n = struct.unpack(">I", b[33:37])[0]
            raw = zlib.decompress(b[41:41 + n])
            self.assertEqual(len(raw), 20 * (1 + 40 * 3))

    def test_font_glyphs_are_5x7(self):
        self.assertTrue(all(len(v) == 35 for v in rep._FONT.values()))


if __name__ == "__main__":
    unittest.main()
