"""Focused offline tests for the versioned five-state groundwater export."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from level1_groundwater.src.m3_reconciled_export import export_reconciled_five_state


def _mk_cp(path: Path, windows: list[tuple], pages: list[tuple]) -> None:
    con = sqlite3.connect(str(path))
    con.execute("""CREATE TABLE windows (
        window_id TEXT PRIMARY KEY, state_name TEXT, district_name TEXT,
        agency_name TEXT, dataset_code TEXT, start_date TEXT, end_exclusive TEXT, status TEXT)""")
    con.execute("CREATE TABLE pages (window_id TEXT, page INT, body_rel TEXT)")
    con.executemany("INSERT INTO windows VALUES (?,?,?,?,?,?,?,?)", windows)
    con.executemany("INSERT INTO pages VALUES (?,?,?)", pages)
    con.commit()
    con.close()


class ReconciledExportTests(unittest.TestCase):
    def _build_fixture(self, root: Path) -> None:
        (root / "data/checkpoints").mkdir(parents=True)
        for d in [
            "data/raw/groundwater/collection/responses/data/w_m1",
            "data/raw/groundwater/collection/responses/data/w_m2",
            "data/raw/groundwater/collection/responses/data/w_gj",
            "data/raw/groundwater/revisit/R01/responses/data/w_r1",
            "data/raw/groundwater/revisit/R02/responses/data/w_r2_dup",
            "data/raw/groundwater/revisit/R02/responses/data/w_r2_new",
        ]:
            (root / d).mkdir(parents=True)

        _mk_cp(
            root / "data/checkpoints/groundwater.sqlite",
            [
                ("w_m1", "Madhya Pradesh", "Betul", "CGWB", "GWATERLVL", "2024-01-01", "2024-02-01", "VERIFIED_COMPLETE"),
                ("w_m2", "Madhya Pradesh", "BETUL", "CGWB", "GWATERLVL", "2024-01-01", "2024-02-01", "VERIFIED_COMPLETE"),
                ("w_gj", "Gujarat", "Kachchh", "CGWB", "GWATERLVL", "2024-01-01", "2024-02-01", "VERIFIED_COMPLETE"),
                ("w_unres", "Odisha", "CUTTACK", "Odisha", "GWATERLVL", "2024-01-01", "2024-02-01", "REVIEW_REQUIRED"),
            ],
            [
                ("w_m1", 0, "responses/data/w_m1/p0.body"),
                ("w_m2", 0, "responses/data/w_m2/p0.body"),
                ("w_gj", 0, "responses/data/w_gj/p0.body"),
            ],
        )
        _mk_cp(
            root / "data/checkpoints/groundwater_revisit_R01.sqlite",
            [("w_r1", "Kerala", "PALAKKAD", "Kerala Ground Water", "GWATERLVL", "2025-07-16", "2025-08-01", "VERIFIED_COMPLETE")],
            [("w_r1", 0, "responses/data/w_r1/p0.body")],
        )
        _mk_cp(
            root / "data/checkpoints/groundwater_revisit_R02.sqlite",
            [
                ("w_r2_dup", "Madhya Pradesh", "Betul", "CGWB", "GWATERLVL", "2024-01-01", "2024-02-01", "VERIFIED_COMPLETE"),
                ("w_r2_new", "Odisha", "PURI", "CGWB", "GWATERLVL", "2024-01-01", "2024-02-01", "VERIFIED_COMPLETE"),
            ],
            [
                ("w_r2_dup", 0, "responses/data/w_r2_dup/p0.body"),
                ("w_r2_new", 0, "responses/data/w_r2_new/p0.body"),
            ],
        )

        # w_m1: S1 (-5.0), S2 (-6.0), missing station ("")
        (root / "data/raw/groundwater/collection/responses/data/w_m1/p0.body").write_text(json.dumps({
            "data": [
                {"agencyName": "CGWB", "stationCode": "S1", "stationName": "A", "district": "Betul", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -5.0},
                {"agencyName": "CGWB", "stationCode": "S2", "stationName": "B", "district": "Betul", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -6.0},
                {"agencyName": "CGWB", "stationCode": "", "stationName": "C", "district": "Betul", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -1.0},
            ]
        }), encoding="utf-8")
        # w_m2: internal MAIN duplicate of S1 (-5.0) + conflict on S2 (-6.8)
        (root / "data/raw/groundwater/collection/responses/data/w_m2/p0.body").write_text(json.dumps({
            "data": [
                {"agencyName": "CGWB", "stationCode": "S1", "stationName": "A", "district": "BETUL", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -5.0},
                {"agencyName": "CGWB", "stationCode": "S2", "stationName": "B", "district": "BETUL", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -6.8},
            ]
        }), encoding="utf-8")
        # Gujarat excluded
        (root / "data/raw/groundwater/collection/responses/data/w_gj/p0.body").write_text(json.dumps({
            "data": [{"agencyName": "CGWB", "stationCode": "GJ1", "district": "Kachchh", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -2.0}]
        }), encoding="utf-8")
        # R01 Kerala
        (root / "data/raw/groundwater/revisit/R01/responses/data/w_r1/p0.body").write_text(json.dumps({
            "data": [{"agencyName": "Kerala Ground Water", "stationCode": "KL1", "district": "PALAKKAD", "dataTime": "2025-07-16T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -3.1}]
        }), encoding="utf-8")
        # R02 cross-checkpoint dup of S1 + new unit ft on S1
        (root / "data/raw/groundwater/revisit/R02/responses/data/w_r2_dup/p0.body").write_text(json.dumps({
            "data": [
                {"agencyName": "CGWB", "stationCode": "S1", "district": "Betul", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -5.0},
                {"agencyName": "CGWB", "stationCode": "S1", "district": "Betul", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "ft", "dataValue": -16.4},
            ]
        }), encoding="utf-8")
        # R02 new Odisha
        (root / "data/raw/groundwater/revisit/R02/responses/data/w_r2_new/p0.body").write_text(json.dumps({
            "data": [{"agencyName": "CGWB", "stationCode": "OD1", "district": "PURI", "dataTime": "2024-01-05T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -4.5}]
        }), encoding="utf-8")

    def test_sharded_export_dedup_quarantine_and_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build_fixture(root)
            cp_bytes = (root / "data/checkpoints/groundwater.sqlite").read_bytes()

            m1 = export_reconciled_five_state(root, run_tag="t1")
            m2 = export_reconciled_five_state(root, run_tag="t2")

            self.assertTrue(m1["checkpoints_unmodified"])
            self.assertTrue(m1["totals"]["accounting_check_passed"])
            self.assertEqual(m1["totals"]["main_input_readings"], 5)
            self.assertEqual(m1["totals"]["r01_input_readings"], 1)
            self.assertEqual(m1["totals"]["r02_input_readings"], 3)
            self.assertEqual(m1["totals"]["main_internal_duplicates"], 1)
            self.assertEqual(m1["totals"]["cross_checkpoint_duplicates"], 1)
            self.assertEqual(m1["totals"]["conflicting_observations"], 1)
            self.assertEqual(m1["totals"]["ambiguous_observations"], 1)
            self.assertEqual(m1["totals"]["final_accepted_observations"], 5)  # S1(m), S2(m), S1(ft), KL1, OD1
            self.assertEqual(m1["states"]["Madhya Pradesh"]["accepted_observations"], 3)
            self.assertEqual(m1["states"]["Kerala"]["accepted_observations"], 1)
            self.assertEqual(m1["states"]["Odisha"]["accepted_observations"], 1)
            self.assertEqual(m1["unresolved_preserved"]["Odisha"]["REVIEW_REQUIRED"], 1)
            self.assertEqual((root / "data/checkpoints/groundwater.sqlite").read_bytes(), cp_bytes)

            # Determinism across runs
            self.assertEqual(m1["totals"], m2["totals"])
            with self.assertRaises(FileExistsError):
                export_reconciled_five_state(root, run_tag="t1")


if __name__ == "__main__":
    unittest.main()
