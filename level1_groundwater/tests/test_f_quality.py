"""Test group F: data quality flags, identity rules, conflicts and mode separation (derived outputs only)."""
import unittest
from decimal import Decimal

from level1_groundwater.src import observations as ob

from .fakes import rec


def norm(r, i=0, **kw):
    return ob.normalise(r, window_id="w", page=0, attempt_uid="a", body_sha256="x", index=i, **kw)


class QualityFlagTests(unittest.TestCase):
    def test_non_finite_values(self):
        for v in ("NaN", "Infinity", "-Infinity", float("nan"), float("inf")):
            n = norm(rec("S1", "2024-01-01T00:00:00", v))
            self.assertIn("VALUE_NONFINITE", n["qc_flags"], v)
            self.assertEqual(n["value_numeric"], "")

    def test_non_numeric_value_kept_as_text(self):
        n = norm(rec("S1", "2024-01-01T00:00:00", "dry"))
        self.assertEqual((n["value_text"], n["value_numeric"]), ("dry", ""))
        self.assertIn("VALUE_NON_NUMERIC", n["qc_flags"])

    def test_negative_value_preserved_with_sign(self):
        n = norm(rec("S1", "2024-01-01T00:00:00", Decimal("-3.250")))
        self.assertEqual((n["value_text"], n["value_numeric"]), ("-3.250", "-3.250"))
        self.assertIn("VALUE_NEGATIVE", n["qc_flags"])
        self.assertNotIn("POSSIBLE_SENTINEL", n["qc_flags"])

    def test_sentinel_flagged_not_removed(self):
        for v in (Decimal("-9999"), Decimal("999"), Decimal("-999.0")):
            n = norm(rec("S1", "2024-01-01T00:00:00", v))
            self.assertIn("POSSIBLE_SENTINEL", n["qc_flags"], v)
            self.assertEqual(n["value_text"], str(v))
        self.assertNotIn("POSSIBLE_SENTINEL", norm(rec("S1", "2024-01-01T00:00:00", Decimal("-99.9")))["qc_flags"])

    def test_zero_is_a_value_not_missing(self):
        n = norm(rec("S1", "2024-01-01T00:00:00", 0))
        self.assertEqual(n["value_numeric"], "0")
        self.assertNotIn("VALUE_MISSING", n["qc_flags"])

    def test_coordinates(self):
        self.assertIn("COORD_MISSING", norm(rec("S1", "2024-01-01T00:00:00", 1, lat=None))["qc_flags"])
        self.assertIn("COORD_MISSING", norm(rec("S1", "2024-01-01T00:00:00", 1, lon=""))["qc_flags"])
        self.assertIn("COORD_ZERO", norm(rec("S1", "2024-01-01T00:00:00", 1, lat=0, lon=0))["qc_flags"])
        self.assertIn("COORD_OUT_OF_INDIA_BBOX", norm(rec("S1", "2024-01-01T00:00:00", 1, lat=51.5, lon=0.1))["qc_flags"])
        n = norm(rec("S1", "2024-01-01T00:00:00", 1, lat=None))
        self.assertEqual(n["latitude_text"], "")

    def test_invalid_and_missing_timestamps(self):
        self.assertIn("TIME_INVALID", norm(rec("S1", "2023-02-29T00:00:00", 1))["qc_flags"])
        self.assertIn("TIME_INVALID", norm(rec("S1", "31/01/2024 10:00", 1))["qc_flags"])
        self.assertIn("TIME_MISSING", norm(rec("S1", "", 1))["qc_flags"])
        n = norm(rec("S1", "31/01/2024 10:00", 1))
        self.assertEqual(n["data_time_original"], "31/01/2024 10:00")   # raw text kept

    def test_time_outside_requested_window(self):
        n = norm(rec("S1", "2024-02-01T00:00:00", 1), window_start="2024-01-01", window_end_inclusive="2024-01-31")
        self.assertIn("TIME_OUTSIDE_REQUESTED_WINDOW", n["qc_flags"])

    def test_mode_separation(self):
        rows = [norm(rec("S1", "2024-01-01T00:00:00", 5, mode="Manual", dtype="HGZ")),
                norm(rec("S2", "2024-01-01T00:00:00", -5, mode="Telemetric", dtype="GGZ")),
                norm(rec("S3", "2024-01-01T00:00:00", 5, mode="", dtype="X"))]
        self.assertEqual([r["mode_dataset"] for r in rows], ["manual", "telemetric", "unclassified"])
        self.assertIn("MODE_UNRECOGNISED", rows[2]["qc_flags"])


class IdentityAndDuplicateTests(unittest.TestCase):
    def test_same_name_different_codes_are_different_stations(self):
        a = norm(rec("S1", "2024-01-01T00:00:00", 1, name="Pollachi"))
        b = norm(rec("S2", "2024-01-01T00:00:00", 1, name="Pollachi"))
        self.assertNotEqual(a["obs_key"], b["obs_key"])
        out, st = ob.dedupe([a, b])
        self.assertEqual(len(out), 2)
        self.assertEqual(st.same_name_multiple_codes, {"CGWB|POLLACHI": ["S1", "S2"]})

    def test_name_alone_never_identifies_a_well(self):
        a = norm(rec("", "2024-01-01T00:00:00", 1, name="Well A", lat=11.0, lon=77.0))
        b = norm(rec("", "2024-01-01T00:00:00", 1, name="Well A", lat=11.5, lon=77.0))
        # M2 correction (Codex defect 9): was PROVISIONAL_NO_STATION_CODE; such rows are now unresolved
        self.assertEqual(a["identity_status"], "UNRESOLVED_NO_STATION_CODE")
        self.assertNotEqual(a["obs_key"], b["obs_key"])

    def test_modes_are_separate_identities(self):
        a = norm(rec("S1", "2024-01-01T00:00:00", 1, mode="Manual", dtype="HGZ"))
        b = norm(rec("S1", "2024-01-01T00:00:00", 1, mode="Telemetric", dtype="GGZ"))
        self.assertNotEqual(a["obs_key"], b["obs_key"])

    def test_same_day_multiple_readings_kept(self):
        rows = [norm(rec("S1", f"2024-01-01T{h:02d}:00:00", 1)) for h in (0, 6, 12, 18)]
        out, st = ob.dedupe(rows)
        self.assertEqual((len(out), st.exact_duplicates_dropped), (4, 0))

    def test_exact_duplicate_dropped_conflict_kept_and_flagged(self):
        a = norm(rec("S1", "2024-01-01T00:00:00", Decimal("-1.5")), 0)
        a2 = norm(rec("S1", "2024-01-01T00:00:00", Decimal("-1.5")), 1)
        c = norm(rec("S1", "2024-01-01T00:00:00", Decimal("-1.7")), 2)
        out, st = ob.dedupe([a, a2, c])
        self.assertEqual(st.exact_duplicates_dropped, 1)
        self.assertEqual((st.conflicting_keys, st.conflicting_rows), (1, 2))
        self.assertEqual(len(out), 2)
        self.assertTrue(all("DUPLICATE_KEY_CONFLICT" in r["qc_flags"] for r in out))
        self.assertEqual(sorted(r["value_text"] for r in out), ["-1.5", "-1.7"])


if __name__ == "__main__":
    unittest.main()
