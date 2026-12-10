"""Comprehensive offline tests for groundwater unresolved reconciliation & deduplication (Part 5)."""
from __future__ import annotations

import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from level1_groundwater.src.m3_unresolved_reconcile import (
    _obs_identity,
    _read_auth_state,
    _values_agree,
    build_reconciliation,
    normalize_district,
    run_deduplication_dry_run,
    write_manifests,
)


def _create_base_root(root: Path) -> None:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "data/checkpoints").mkdir(parents=True, exist_ok=True)
    (root / "data/audit/m3/recovery").mkdir(parents=True, exist_ok=True)
    (root / "data/raw/groundwater/collection/responses/data/w_main_d").mkdir(parents=True, exist_ok=True)
    (root / "data/raw/groundwater/revisit/R01/responses/data/w_kl").mkdir(parents=True, exist_ok=True)
    (root / "data/raw/groundwater/revisit/R02/responses/data/w_r2_d").mkdir(parents=True, exist_ok=True)
    (root / "data/raw/groundwater/revisit/R02/responses/data/w_mp_ok").mkdir(parents=True, exist_ok=True)

    (root / "config/m3_authorizations.json").write_text(json.dumps({
        "records": [
            {"authorization_id": "M3-D-R02-REVIEW", "status": "ACTIVE", "max_requests": 1500, "phase": "D"},
        ]
    }), encoding="utf-8")

    con = sqlite3.connect(str(root / "data/checkpoints/groundwater.sqlite"))
    con.execute("""CREATE TABLE windows (
        window_id TEXT PRIMARY KEY, parent_window_id TEXT, depth INT, dataset_code TEXT,
        state_name TEXT, district_name TEXT, agency_name TEXT, start_date TEXT, end_exclusive TEXT,
        api_startdate TEXT, api_enddate TEXT, page_size INT, open_ended INT, status TEXT,
        attempt_count INT, page_count INT, record_count INT, records_outside_window INT,
        status_reason TEXT, last_error_category TEXT, last_error_detail TEXT,
        created_utc TEXT, updated_utc TEXT, completed_utc TEXT)""")
    con.execute("""CREATE TABLE attempts (
        attempt_id INTEGER PRIMARY KEY, window_id TEXT, http_status INT,
        classification TEXT, api_message TEXT, record_count INT)""")
    con.execute("""CREATE TABLE pages (
        window_id TEXT, page INT, body_rel TEXT, PRIMARY KEY (window_id, page))""")
    con.commit()
    con.close()


class UnresolvedReconciliationSuite(unittest.TestCase):
    def test_01_02_five_state_filtering_and_gujarat_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _create_base_root(root)
            c1 = sqlite3.connect(str(root / "data/checkpoints/groundwater_revisit_R01.sqlite"))
            c1.execute("CREATE TABLE windows (window_id TEXT PRIMARY KEY, state_name TEXT, status TEXT, record_count INT)")
            c1.execute("INSERT INTO windows VALUES ('k1', 'Kerala', 'VERIFIED_COMPLETE', 100)")
            c1.execute("INSERT INTO windows VALUES ('g1', 'Gujarat', 'VERIFIED_COMPLETE', 999)")
            c1.commit(); c1.close()

            res = build_reconciliation(root)
            self.assertEqual(res["observation_reconciliation"]["revisit_r01_five_states_verified"], 100)
            self.assertEqual(res["observation_reconciliation"]["revisit_r01_other_states_verified"], 999)

    def test_03_04_logical_parent_vs_leaf_and_split_windows(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _create_base_root(root)
            con = sqlite3.connect(str(root / "data/checkpoints/groundwater.sqlite"))
            con.executemany("INSERT INTO windows VALUES (" + ",".join("?" * 24) + ")", [
                ("p1", None, 0, "GWATERLVL", "Odisha", "CUTTACK", "CGWB", "2024-01-01", "2024-02-01",
                 "2024-01-01", "2024-01-31", 1000, 0, "SPLIT", 1, 0, 0, 0, "split", None, None, "", "", None),
                ("c1", "p1", 1, "GWATERLVL", "Odisha", "CUTTACK", "CGWB", "2024-01-01", "2024-01-16",
                 "2024-01-01", "2024-01-15", 1000, 0, "REVIEW_REQUIRED", 1, 0, 0, 0, "err", None, None, "", "", None),
                # A parent wrongly marked REVIEW_REQUIRED that also has a child should be excluded by leaf filter
                ("p_bad", None, 0, "GWATERLVL", "Odisha", "PURI", "CGWB", "2024-01-01", "2024-02-01",
                 "2024-01-01", "2024-01-31", 1000, 0, "REVIEW_REQUIRED", 1, 0, 0, 0, "err", None, None, "", "", None),
                ("c_bad", "p_bad", 1, "GWATERLVL", "Odisha", "PURI", "CGWB", "2024-01-01", "2024-01-16",
                 "2024-01-01", "2024-01-15", 1000, 0, "VERIFIED_COMPLETE", 1, 1, 50, 0, "ok", None, None, "", "", ""),
            ])
            con.commit(); con.close()
            res = build_reconciliation(root)
            self.assertEqual(res["totals"]["main_unresolved_five_states"], 1)
            self.assertEqual(res["totals"]["main_split_parents_all_states"], 1)
            self.assertEqual(res["totals"]["main_original_logical_unresolved"], 1)

    def test_05_06_case_insensitive_district_and_no_false_equivalence(self):
        self.assertEqual(normalize_district("  DINDORI "), normalize_district("Dindori"))
        self.assertEqual(normalize_district("AJMER"), normalize_district("Ajmer"))
        self.assertNotEqual(normalize_district("Jalore"), normalize_district("Jhalawar"))
        self.assertNotEqual(normalize_district("Dhar"), normalize_district("Dharmapuri"))

    def test_07_to_12_dedup_station_conflicts_missing_units_and_r01_r02_overlap(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _create_base_root(root)
            con = sqlite3.connect(str(root / "data/checkpoints/groundwater.sqlite"))
            con.execute("INSERT INTO windows VALUES (" + ",".join("?" * 24) + ")", (
                "w_main_d", None, 0, "GWATERLVL", "Madhya Pradesh", "Dindori", "CGWB", "2024-08-01", "2024-09-01",
                "2024-08-01", "2024-08-31", 1000, 0, "VERIFIED_COMPLETE", 1, 1, 2, 0, "ok", None, None, "", "", ""
            ))
            con.execute("INSERT INTO pages VALUES ('w_main_d', 0, 'responses/data/w_main_d/p0.body')")
            con.commit(); con.close()
            (root / "data/raw/groundwater/collection/responses/data/w_main_d/p0.body").write_text(json.dumps({
                "data": [
                    {"agencyName": "CGWB", "stationCode": "S1", "dataTime": "2024-08-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -5.0},
                    {"agencyName": "CGWB", "stationCode": "S2", "dataTime": "2024-08-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -6.0},
                ]
            }), encoding="utf-8")

            c1 = sqlite3.connect(str(root / "data/checkpoints/groundwater_revisit_R01.sqlite"))
            c1.execute("CREATE TABLE windows (window_id TEXT PRIMARY KEY, state_name TEXT, district_name TEXT, agency_name TEXT, dataset_code TEXT, start_date TEXT, end_exclusive TEXT, status TEXT, record_count INT)")
            c1.execute("CREATE TABLE pages (window_id TEXT, page INT, body_rel TEXT)")
            c1.execute("INSERT INTO windows VALUES ('w_kl', 'Kerala', 'PALAKKAD', 'Kerala Ground Water', 'GWATERLVL', '2025-07-16', '2025-08-01', 'VERIFIED_COMPLETE', 1)")
            c1.execute("INSERT INTO pages VALUES ('w_kl', 0, 'responses/data/w_kl/p0.body')")
            c1.commit(); c1.close()
            (root / "data/raw/groundwater/revisit/R01/responses/data/w_kl/p0.body").write_text(json.dumps({
                "data": [{"agencyName": "Kerala Ground Water", "stationCode": "KL1", "dataTime": "2025-07-16T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -3.1}]
            }), encoding="utf-8")

            c2 = sqlite3.connect(str(root / "data/checkpoints/groundwater_revisit_R02.sqlite"))
            c2.execute("CREATE TABLE windows (window_id TEXT PRIMARY KEY, state_name TEXT, district_name TEXT, agency_name TEXT, dataset_code TEXT, start_date TEXT, end_exclusive TEXT, status TEXT, record_count INT)")
            c2.execute("CREATE TABLE pages (window_id TEXT, page INT, body_rel TEXT)")
            c2.executemany("INSERT INTO windows VALUES (?,?,?,?,?,?,?,?,?)", [
                ("w_r2_d", "Madhya Pradesh", "DINDORI", "CGWB", "GWATERLVL", "2024-08-01", "2024-09-01", "VERIFIED_COMPLETE", 4),
                ("w_mp_ok", "Madhya Pradesh", "BHOPAL", "CGWB", "GWATERLVL", "2024-01-01", "2024-02-01", "VERIFIED_COMPLETE", 1),
            ])
            c2.executemany("INSERT INTO pages VALUES (?,?,?)", [
                ("w_r2_d", 0, "responses/data/w_r2_d/p0.body"),
                ("w_mp_ok", 0, "responses/data/w_mp_ok/p0.body"),
            ])
            c2.commit(); c2.close()
            (root / "data/raw/groundwater/revisit/R02/responses/data/w_r2_d/p0.body").write_text(json.dumps({
                "data": [
                    {"agencyName": "CGWB", "stationCode": "S1", "dataTime": "2024-08-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -5.0},   # exact dup
                    {"agencyName": "CGWB", "stationCode": "S2", "dataTime": "2024-08-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -6.5},   # conflict
                    {"agencyName": "CGWB", "stationCode": "S2", "dataTime": "2024-08-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "ft", "dataValue": -6.0},  # diff unit -> kept separate
                    {"agencyName": "CGWB", "stationCode": "", "dataTime": "2024-08-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m", "dataValue": -1.0},     # missing station -> ambiguous
                ]
            }), encoding="utf-8")
            (root / "data/raw/groundwater/revisit/R02/responses/data/w_mp_ok/p0.body").write_text(json.dumps({
                "data": [{"agencyName": "CGWB", "stationCode": "B1", "dataTime": "2024-01-01T00:00:00", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m", "dataValue": -4.2}]
            }), encoding="utf-8")

            dry = run_deduplication_dry_run(root)
            self.assertEqual(dry["windows_already_in_main"], 1)
            self.assertEqual(dry["new_verified_windows_eligible"], 2)
            self.assertEqual(dry["exact_duplicates_with_main"], 1)
            self.assertEqual(dry["conflicting_observations"], 1)
            self.assertEqual(dry["ambiguous_identities"], 1)
            self.assertEqual(dry["r01_only_observations"], 1)
            self.assertEqual(dry["r02_only_observations"], 2)  # diff unit + w_mp_ok B1

            # Test 08 & 11 unit/mode key separation directly
            k_m, _ = _obs_identity({"agencyName": "CGWB", "stationCode": "S1", "dataTime": "t1", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m"})
            k_t, _ = _obs_identity({"agencyName": "CGWB", "stationCode": "S1", "dataTime": "t1", "datatypeCode": "GGZ", "dataAcquisitionMode": "Telemetric", "unit": "m"})
            k_s2, _ = _obs_identity({"agencyName": "CGWB", "stationCode": "S2", "dataTime": "t1", "datatypeCode": "GGZ", "dataAcquisitionMode": "Manual", "unit": "m"})
            self.assertNotEqual(k_m, k_t)
            self.assertNotEqual(k_m, k_s2)
            self.assertTrue(_values_agree(-5.0, "-5.0"))

    def test_13_to_20_auth_idempotency_churu_ram_empties_and_readonly(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _create_base_root(root)
            c2 = sqlite3.connect(str(root / "data/checkpoints/groundwater_revisit_R02.sqlite"))
            c2.execute("CREATE TABLE windows (window_id TEXT PRIMARY KEY, state_name TEXT, status TEXT, record_count INT)")
            c2.execute("CREATE TABLE attempts (attempt_id INTEGER PRIMARY KEY, window_id TEXT, http_status INT, classification TEXT, api_message TEXT, record_count INT)")
            c2.executemany("INSERT INTO attempts VALUES (?,?,?,?,?,?)", [(i, "w", 200, "OK", "ok", 1) for i in range(1500)])
            c2.commit(); c2.close()

            # 14 & 15: Auth loaded dynamically & exhausted R02 budget -> inactive R03
            c2_ro = sqlite3.connect(f"file:{(root / 'data/checkpoints/groundwater_revisit_R02.sqlite').as_posix()}?mode=ro", uri=True)
            auth = _read_auth_state(root, c2_ro)
            c2_ro.close()
            self.assertFalse(auth["authorization_active"])
            self.assertEqual(auth["r02_budget_used"], 1500)
            self.assertEqual(auth["r02_budget_remaining"], 0)

            # 16: Missing auth file fails closed
            (root / "config/m3_authorizations.json").unlink()
            auth_missing = _read_auth_state(root, None)
            self.assertFalse(auth_missing["authorization_active"])
            self.assertEqual(auth_missing["authorization_evidence"], "MISSING_AUTH_FILE")

            # 17, 18, 19, 20: Contradictory empty, Churu, Ramanathapuram, idempotency, readonly
            con = sqlite3.connect(str(root / "data/checkpoints/groundwater.sqlite"))
            con.executemany("INSERT INTO windows VALUES (" + ",".join("?" * 24) + ")", [
                ("w_ch", None, 0, "GWATERLVL", "Rajasthan", "CHURU", "CGWB", "2026-03-01", "2026-04-01",
                 "2026-03-01", "2026-03-31", 1000, 0, "REVIEW_REQUIRED", 2, 0, 0, 0, "empty_then_ok", None, None, "", "", None),
                ("w_rm", None, 0, "GWATERLVL", "Tamil Nadu", "Ramanathapuram", "CGWB", "2024-02-01", "2024-03-01",
                 "2024-02-01", "2024-02-29", 1000, 0, "REVIEW_REQUIRED", 2, 0, 0, 0, "empty_then_ok", None, None, "", "", None),
                ("w_e85", None, 0, "GWATERLVL", "Rajasthan", "Jalore", "CGWB", "2024-01-01", "2024-02-01",
                 "2024-01-01", "2024-01-31", 1000, 0, "REVIEW_REQUIRED", 2, 0, 0, 0, "empty_then_ok", None, None, "", "", None),
            ])
            con.commit(); con.close()
            with (root / "data/audit/m3/recovery/groundwater_R02_final_by_window.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["window_id", "state", "district", "agency", "start", "end_inclusive", "original_issue",
                            "recovery_status", "verified_readings", "leaf_status_counts", "remaining_issues",
                            "empty_after_earlier_readings"])
                w.writerow(["w_ch", "Rajasthan", "CHURU", "CGWB", "2026-03-01", "2026-03-31", "EMPTY_INCONSISTENT", "unresolved", "0", "{}", "{'EMPTY_INCONSISTENT': 1}", "False"])
                w.writerow(["w_rm", "Tamil Nadu", "Ramanathapuram", "CGWB", "2024-02-01", "2024-02-29", "EMPTY_INCONSISTENT", "unresolved", "0", "{}", "{'EMPTY_INCONSISTENT': 1}", "False"])
                w.writerow(["w_e85", "Rajasthan", "Jalore", "CGWB", "2024-01-01", "2024-01-31", "EMPTY_INCONSISTENT", "returned_empty", "0", "{}", "{}", "True"])

            cp_before = (root / "data/checkpoints/groundwater.sqlite").read_bytes()
            r1 = build_reconciliation(root)
            write_manifests(root, r1)
            r2 = build_reconciliation(root)
            self.assertEqual(r1["inventory"], r2["inventory"])
            self.assertEqual(r1["totals"]["contradictory_empty_85"], 1)
            self.assertEqual(r1["r03_plan"]["minimum_additional_requests"], 4)
            self.assertEqual((root / "data/checkpoints/groundwater.sqlite").read_bytes(), cp_before)


if __name__ == "__main__":
    unittest.main()
