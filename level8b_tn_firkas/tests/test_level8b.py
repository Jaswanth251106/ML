"""Focused tests for Level 8B Tamil Nadu firka boundary source search."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_geography.src.georef_registry import GeoRegistry
from level4_geography.src.official_boundary_sources import AccessRefused, Fetcher
from level8b_tn_firkas.audit_summary import build_source_search_inventory
from level8b_tn_firkas.source_search import ALLOWED_HOSTS, build_net_config, probe_raw
from level8b_tn_firkas.tngis_tables import summarize_tngis_tables


class Level8BSourceSearchTests(unittest.TestCase):
    def test_allowlist_blocks_unauthorized_hosts(self) -> None:
        self.assertEqual(
            set(ALLOWED_HOSTS),
            {"mapservice.gov.in", "tngis.tn.gov.in", "www.cra.tn.gov.in", "letsencrypt.org", "cms.tn.gov.in"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            reg = GeoRegistry(tpath / "ckpt.sqlite")
            try:
                fetcher = Fetcher(build_net_config(), reg, tpath / "raw")
                for bad_url in (
                    "https://ingres.iith.ac.in/",
                    "https://bhuvan-vec1.nrsc.gov.in/",
                    "https://indiawris.gov.in/",
                ):
                    with self.assertRaises(AccessRefused):
                        probe_raw(fetcher, "TEST:bad", bad_url, "tamil_nadu/test.bin")
            finally:
                reg.con.close()

    def test_probe_raw_never_overwrites_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            raw = tpath / "raw"
            target = raw / "tamil_nadu" / "existing.txt"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"original-immutable-bytes")
            reg = GeoRegistry(tpath / "ckpt.sqlite")
            try:
                fetcher = Fetcher(build_net_config(), reg, raw)
                res = probe_raw(
                    fetcher,
                    "TNGIS:existing_test",
                    "https://tngis.tn.gov.in/",
                    "tamil_nadu/existing.txt",
                )
                self.assertEqual(res["status"], "EXISTING_FILE_PRESERVED")
                self.assertEqual(target.read_bytes(), b"original-immutable-bytes")
            finally:
                reg.con.close()

    def test_archived_source_search_inventory(self) -> None:
        inv = build_source_search_inventory(ROOT)
        self.assertEqual(
            inv["gate_decision"],
            "STOPPED_AT_STEP_1_NO_LEGAL_DOWNLOADABLE_VILLAGE_OR_FIRKA_LAYER",
        )
        self.assertEqual(inv["cra"]["pdf_http_status"], 404)
        self.assertEqual(inv["cra"]["cra_homepage_reported_counts"].get("firkas"), 1197)
        self.assertEqual(inv["cra"]["cra_homepage_reported_counts"].get("villages"), 16744)
        self.assertEqual(inv["tngis"]["geoserver_wfs_http_status"], 404)
        self.assertEqual(inv["tngis"]["total_vector_layers_listed"], 128)
        self.assertEqual(inv["tngis"]["firka_polygon_layers_listed"], [])
        self.assertTrue(inv["tngis"]["login_captcha_otp_required_for_download"])
        self.assertEqual(inv["bharat_maps"]["panchayat_admingp_layer3_tn_count"], 14456)
        self.assertFalse(inv["bharat_maps"]["has_tn_revenue_village_polygons"])
        self.assertFalse(inv["bharat_maps"]["has_tn_firka_polygons"])
        self.assertEqual(inv["offline_tn_labels_waiting_for_boundaries"]["total_rows_2022_2025"], 4509)

    def test_tngis_public_excel_tables_summary(self) -> None:
        s = summarize_tngis_tables(ROOT)
        fm = s["files"]["firka_master.xlsx"]
        self.assertEqual(fm["data_rows"], 17312)
        self.assertEqual(fm["unique_districts"], 38)
        self.assertEqual(fm["unique_taluks"], 302)
        self.assertEqual(fm["unique_firkas_by_taluk_code"], 1155)
        self.assertEqual(fm["unique_village_lgd_codes"], 17276)
        self.assertEqual(fm["empty_firka_name_rows"], 0)
        self.assertFalse(fm["has_polygon_geometry"])
        self.assertEqual(s["files"]["Taluk.xlsx"]["data_rows"], 315)
        self.assertEqual(s["files"]["revenue_village.xlsx"]["sheet1_data_rows"], 17277)
        self.assertEqual(s["taluk_comparison"]["in_taluk_xlsx_missing_from_firka_master_count"], 14)


if __name__ == "__main__":
    unittest.main(verbosity=2)
