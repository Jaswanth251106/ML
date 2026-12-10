"""Offline tests: catalogue, guarded URLs, resumable verified downloads, normalization, coverage, comparison,
pipeline bookkeeping and write isolation. Run:

    .venv\\Scripts\\python.exe -m unittest discover -s level_nwdp_bulk/tests -t . -v
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import sqlite3
import unittest
from argparse import Namespace
from datetime import date
from pathlib import Path

from level_nwdp_bulk import catalogue, checkpoint as ck, download as dlm, normalize as nz, pipeline
from level_nwdp_bulk import coverage as cov, reconcile as rc, settings
from level_nwdp_bulk.geo import Districts, StatePolygons
from level_nwdp_bulk.tests import fixtures as fx

GW_VALUE = "Groundwater Level Quarterly Manual (meter)"
RAIN_VALUE = "Manual Daily Rainfall (mm)"
TODAY = date(2026, 12, 4)


def gw_package(rid="gw-od-1", rows=None, md5=True, rname="Ground Water Level CGWB Odisha (2021 - 2025) Manual Quarterly"):
    body = fx.csv_bytes(fx.NWDP_GW_HEADER + [GW_VALUE], rows or [
        fx.gw_row(1, "Bhubaneswar", "Odisha", "Khordha", "20.10000", "85.10000", "10-01-2021 00:00", "5.25"),
        fx.gw_row(2, "Bhubaneswar", "Odisha", "Khordha", "20.10000", "85.10000", "10-05-2021 00:00", "7.50")])
    res = fx.resource(rid, rname, body, md5=md5)
    pkg = fx.package("ground-water-level-manual-quarterly-cgwb-odisha", "GWL CGWB Odisha", [res], Unit="m",
                     Frequency="Quarterly", Mode_of_Acquisition="Manual")
    return pkg, res, body


def rain_package(rid="rf-od-1"):
    body = fx.csv_bytes(fx.NWDP_RAIN_HEADER + [RAIN_VALUE], [
        fx.rain_row(1, "Puri", "Odisha", "Puri", "19.80000", "85.80000", "01-07-2021 08:30", "12.5", dlgd="346")])
    res = fx.resource(rid, "Rainfall CWC Odisha (2021 - 2025) Manual Daily", body)
    return fx.package("rainfall-manual-daily-cwc-odisha", "Rainfall CWC Odisha", [res], Unit="mm",
                      Frequency="Daily", Mode_of_Acquisition="Manual"), res, body


class Base(unittest.TestCase):
    def setUp(self):
        self.tp = fx.TempProject()
        self.cfg = self.tp.cfg
        self.cps = []

    def tearDown(self):
        for c in self.cps:
            c.close()
        self.tp.close()

    def catalogue(self, packages):
        cp = fx.load_catalogue(self.tp, packages)
        self.cps.append(cp)
        return cp

    def res_row(self, cp, rid):
        return cp.con.execute("SELECT * FROM resources WHERE resource_id=?", (rid,)).fetchone()


# =========================================================================================== catalogue
class CatalogueTests(Base):
    def test_pilot_groundwater_is_priority_1_and_mode_from_resource_name(self):
        pkg, res, _ = gw_package()
        c = catalogue.classify(pkg, res, self.cfg)
        self.assertEqual((c["dataset_kind"], c["pilot_state"], c["priority"], c["selected"]),
                         ("groundwater", "Odisha", 1, 1))
        self.assertEqual(c["observation_type"], "GWL_MANUAL")
        # package metadata says Manual/Daily but the resource itself says Telemetry Six Hourly
        pkg2 = fx.package("ground-water-level-telemetry-daily-x", "t", [], Unit="m", Frequency="Daily",
                          Mode_of_Acquisition="Manual")
        r2 = fx.resource("r2", "Ground Water Level X Odisha (2026 - 2030) Telemetry Six Hourly", b"x")
        c2 = catalogue.classify(pkg2, r2, self.cfg)
        self.assertEqual((c2["mode"], c2["frequency"], c2["observation_type"]),
                         ("Telemetry", "Six Hourly", "GWL_TELEMETRY"))
        self.assertIn("package metadata says 'Manual'", c2["selection_reason"])

    def test_exclusions(self):
        wind = fx.resource("w", "Wind Speed Odisha (2021 - 2025) Telemetry Hourly", b"x")
        pkg = fx.package("ground-water-telemetry-x", "t", [wind], Unit="m/s")
        self.assertEqual(catalogue.classify(pkg, wind, self.cfg)["selected"], 0)
        old = fx.resource("o", "Rainfall CWC Odisha (1991 - 2019) Manual Daily", b"x")
        c = catalogue.classify(fx.package("rainfall-cwc", "t", [old], Unit="mm"), old, self.cfg)
        self.assertEqual(c["selected"], 0)
        self.assertIn("ends before 2020", c["selection_reason"])
        flow = fx.resource("f", "Rainfall CWC Odisha (2021 - 2025)", b"x")
        self.assertEqual(catalogue.classify(fx.package("rainfall-x", "t", [flow], Unit="m3/s"), flow,
                                            self.cfg)["selected"], 0)

    def test_imd_district_file_is_an_aggregate_with_priority_1(self):
        r = fx.resource("imd", "DistrictWise", b"x")
        c = catalogue.classify(fx.package("rainfall-daily-imd", "IMD", [r], Unit="mm"), r, self.cfg)
        self.assertEqual((c["observation_type"], c["aggregation"], c["priority"]),
                         ("RAINFALL_DISTRICT_IMD", "DISTRICT_AGGREGATE_IMD", 1))

    def test_snapshot_is_content_addressed_and_upsert_is_idempotent(self):
        pkg, _, _ = gw_package()
        cp = self.catalogue([pkg])
        blob = json.dumps([pkg]).encode()
        catalogue.store_snapshot(cp, self.cfg, [pkg], blob, "u")
        snaps = list(self.cfg.p("raw_dir").joinpath("catalogue").glob("package_search_*.json"))
        self.assertEqual(len(snaps), 1)
        self.assertEqual(cp.one("SELECT COUNT(*) FROM resources"), 1)
        self.assertEqual(cp.one("SELECT COUNT(*) FROM catalogue_snapshots"), 2)


# =========================================================================================== guards
class GuardTests(Base):
    def test_only_https_nwdp_urls(self):
        for bad in ("http://nwdp.nwic.gov.in/x.csv", "https://example.org/x.csv", "https://nwdp.nwic.gov.in:8443/x",
                    "https://u:p@nwdp.nwic.gov.in/x", "https://nwdp.nwic.gov.in.evil.org/x"):
            with self.assertRaises(dlm.DestinationRefused):
                dlm.check_url(bad, ["nwdp.nwic.gov.in"])
        dlm.check_url("https://nwdp.nwic.gov.in/dataset/a/resource/b/download/c.csv", ["nwdp.nwic.gov.in"])

    def test_real_fetcher_refuses_before_any_network_use(self):
        fetch = dlm.urllib_fetch(self.cfg)
        with self.assertRaises(dlm.DestinationRefused):
            fetch("https://example.org/data.csv", {})

    def test_config_rejects_other_hosts_and_concurrency(self):
        for mut in (lambda r: r["source"].__setitem__("allowed_hosts", ["nwdp.nwic.gov.in", "mirror.org"]),
                    lambda r: r["download"].__setitem__("max_concurrent_downloads", 4)):
            raw = json.loads(json.dumps(fx.BASE_CFG))
            mut(raw)
            p = self.tp.path("bad.json")
            p.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(settings.ConfigError):
                settings.load(p, self.tp.root)

    def test_preflight_blocks_on_disk_and_memory(self):
        pkg, res, body = gw_package()
        cp = self.catalogue([pkg])
        srv = fx.FakeServer()
        srv.add(res["url"], body)
        dl = fx.make_downloader(self.tp, cp, srv, free=10 * 1024 ** 3)       # 10 GiB < 25 GiB reserve
        self.assertTrue(dl.download(self.res_row(cp, res["id"])).startswith("BLOCKED_PREFLIGHT: disk"))
        dl = fx.make_downloader(self.tp, cp, srv, ram=100)
        self.assertIn("memory", dl.download(self.res_row(cp, res["id"])))
        self.assertEqual(srv.calls, [])


# =========================================================================================== downloads
class DownloadTests(Base):
    def setUp(self):
        super().setUp()
        self.pkg, self.res, self.body = gw_package()
        self.cp = self.catalogue([self.pkg])
        self.srv = fx.FakeServer()
        self.srv.add(self.res["url"], self.body)
        self.clock = fx.Clock()

    def dl(self):
        return fx.make_downloader(self.tp, self.cp, self.srv, self.clock)

    def row(self):
        return self.cp.con.execute("SELECT * FROM downloads WHERE resource_id=?", (self.res["id"],)).fetchone()

    def test_complete_download_is_verified_read_only_and_described(self):
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "COMPLETE")
        d = self.row()
        self.assertEqual(d["integrity"], "PUBLISHER_MD5_MATCH")
        raw = self.tp.root / d["raw_rel"]
        self.assertEqual(raw.read_bytes(), self.body)
        self.assertFalse(os.access(raw, os.W_OK))
        side = json.loads(raw.with_name(raw.name + ".meta.json").read_text(encoding="utf-8"))
        self.assertEqual(side["sha256"], d["sha256"])
        self.assertEqual(side["url"], self.res["url"])
        self.assertEqual(list(self.cfg.p("raw_dir").joinpath("_partial").glob("*")), [])

    def test_interrupted_transfer_resumes_with_range_and_if_range(self):
        self.srv.script[self.res["url"]] = [("drop", 100)]
        out = self.dl().download(self.res_row(self.cp, self.res["id"]))
        self.assertEqual(out, "TRANSFER_ERROR")
        d = self.row()
        self.assertEqual((d["state"], d["retry_eligible"]), ("FAILED", 1))
        part = self.tp.root / d["part_rel"]
        self.assertEqual(part.stat().st_size, 100)
        self.assertTrue(self.dl().download(self.res_row(self.cp, self.res["id"])).startswith("DEFERRED"))
        self.clock.advance(3600)
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "COMPLETE")
        last = self.srv.calls[-1][1]
        self.assertEqual(last.get("Range"), "bytes=100-")
        self.assertEqual(last.get("If-Range"), self.srv.etags[self.res["url"]])
        self.assertEqual((self.tp.root / self.row()["raw_rel"]).read_bytes(), self.body)
        self.assertFalse(part.exists())

    def test_changed_etag_restarts_from_zero(self):
        self.srv.script[self.res["url"]] = [("drop", 100)]
        self.dl().download(self.res_row(self.cp, self.res["id"]))
        self.srv.etags[self.res["url"]] = '"changed"'                        # server answers 200, full body
        self.clock.advance(3600)
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "COMPLETE")
        self.assertEqual((self.tp.root / self.row()["raw_rel"]).read_bytes(), self.body)

    def test_process_restart_recovers_in_progress_rows(self):
        d = dlm.ensure_download_row(self.cp, self.res_row(self.cp, self.res["id"]))
        with self.cp.tx() as c:
            c.execute("UPDATE downloads SET state='IN_PROGRESS' WHERE download_id=?", (d["download_id"],))
            c.execute("INSERT INTO attempts (download_id, started_utc, range_start) VALUES (?, 'x', 0)",
                      (d["download_id"],))
        self.assertEqual(dlm.recover_in_progress(self.cp), 1)
        self.assertEqual(self.row()["state"], "PENDING")
        self.assertEqual(self.cp.one("SELECT outcome FROM attempts"), "INTERRUPTED")

    def test_no_duplicate_download_of_an_unchanged_version(self):
        out = dlm.run(self.cfg, self.cp, self.srv, ["groundwater"], sleep=lambda s: None, progress=lambda m: None,
                      downloader=self.dl())
        self.assertEqual(out["outcomes"], {"COMPLETE": 1})
        n = len(self.srv.calls)
        out = dlm.run(self.cfg, self.cp, self.srv, ["groundwater"], sleep=lambda s: None, progress=lambda m: None,
                      downloader=self.dl())
        self.assertEqual(out["outcomes"], {"SKIPPED_UNCHANGED": 1})
        self.assertEqual(len(self.srv.calls), n)
        self.assertEqual(self.cp.one("SELECT COUNT(*) FROM downloads"), 1)

    def test_html_instead_of_csv_is_rejected_not_stored(self):
        self.srv.script[self.res["url"]] = [("html",)]
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "REJECTED_HTML")
        self.assertEqual(self.row()["state"], "REJECTED")
        self.assertEqual(list(self.cfg.p("raw_dir").joinpath("groundwater").rglob("*.csv")), [])

    def test_md5_mismatch_downloads_again_and_reports_a_reproducible_mismatch(self):
        with self.cp.tx() as c:
            c.execute("UPDATE resources SET md5_declared='0123456789abcdef0123456789abcdef'")
        r = self.res_row(self.cp, self.res["id"])
        self.assertEqual(self.dl().download(r), "MD5_MISMATCH")
        self.clock.advance(3600)
        self.assertEqual(self.dl().download(r), "COMPLETE")
        self.assertEqual(self.row()["integrity"], "PUBLISHER_MD5_MISMATCH_REPRODUCIBLE")

    def test_access_restriction_is_reported_and_never_retried(self):
        self.srv.script[self.res["url"]] = [("status", 403)]
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "HTTP_403")
        self.assertEqual(self.row()["retry_eligible"], 0)
        self.clock.advance(10 ** 6)
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "SKIPPED_NOT_RETRYABLE")
        self.assertEqual(len(self.srv.calls), 1)

    def test_server_busy_is_retried_after_backoff(self):
        self.srv.script[self.res["url"]] = [("status", 503)]
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "HTTP_503")
        self.assertEqual(self.row()["retry_eligible"], 1)
        self.clock.advance(3600)
        self.assertEqual(self.dl().download(self.res_row(self.cp, self.res["id"])), "COMPLETE")

    def test_state_filter_keeps_the_national_imd_file(self):
        imd = fx.resource("imd", "DistrictWise", b"State,District,Date,Daily Actual,Daily Normal\n")
        tn = fx.resource("tn", "Rainfall CWC Tamil Nadu (2021 - 2025) Manual Daily", b"x")
        pk = [self.pkg, fx.package("rainfall-daily-imd", "IMD", [imd], Unit="mm"),
              fx.package("rainfall-cwc-tn", "TN", [tn], Unit="mm")]
        catalogue.store_snapshot(self.cp, self.cfg, pk, json.dumps(pk).encode(), "u")
        cp = self.cp
        ids = {r["resource_id"] for r in dlm.candidates(cp, ["rainfall", "groundwater"], None, ["Odisha"])}
        self.assertEqual(ids, {"imd", "gw-od-1"})


# =========================================================================================== normalization
class NormalizeTests(Base):
    def write(self, name: str, data: bytes) -> Path:
        p = self.tp.path(f"in/{name}")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def norm(self, p, res):
        return nz.normalize_file(p, res, "a" * 64, self.cfg.p("processed_dir"), date(2020, 1, 1), TODAY,
                                 ["utf-8-sig", "cp1252"], 2)

    @staticmethod
    def rows(parts):
        out = []
        for p in parts:
            with gzip.open(p["path"], "rt", encoding="utf-8", newline="") as fh:
                out.extend(csv.DictReader(fh))
        return out

    def gw_res(self, rid="r1", mode="Manual", freq="Quarterly", name="Ground Water Level CGWB Odisha"):
        return {"dataset_kind": "groundwater", "resource_id": rid, "package_name": "p", "unit": "m",
                "observation_type": f"GWL_{mode.upper()}", "aggregation": "STATION", "mode": mode,
                "frequency": freq, "resource_name": name}

    def test_station_file_rules(self):
        rows = [
            fx.gw_row(1, "A", "Odisha", "Khordha", "20.1", "85.1", "10-01-2019 00:00", "4.0"),     # before 2020
            fx.gw_row(2, "A", "Odisha", "Khordha", "20.1", "85.1", "10-01-2021 00:00", "5.25"),
            fx.gw_row(3, "A", "Odisha", "Khordha", "20.1", "85.1", "10-01-2021 00:00", "5.25"),    # exact repeat
            fx.gw_row(4, "A", "Odisha", "Khordha", "20.1", "85.1", "10-05-2021 00:00", "6.0"),
            fx.gw_row(5, "A", "Odisha", "Khordha", "20.1", "85.1", "10-05-2021 00:00", "6.9"),     # conflict
            fx.gw_row(6, "A", "Odisha", "Khordha", "20.1", "85.1", "10-08-2021 00:00", ""),        # missing
            fx.gw_row(7, "B", "Odisha", "Puri", "0", "0", "10-01-2030 00:00", "3.0"),              # future
            fx.gw_row(8, "B", "Odisha", "Puri", "0", "0", "10-01-2022 00:00", "-3.5"),             # sign kept
            fx.gw_row(9, "B", "Odisha", "Puri", "0", "0", "99-99-2022", "1.0"),                    # bad date
        ]
        # 60 valid rows of another station, so one bad date stays under the 2 % detection tolerance
        rows += [fx.gw_row(10 + i, "C", "Odisha", "Puri", "19.6", "85.6", f"{1 + i % 5:02d}-{1 + i // 5:02d}-2023 00:00",
                           "2.0") for i in range(60)]
        p = self.write("gw.csv", fx.csv_bytes(fx.NWDP_GW_HEADER + [GW_VALUE], rows))
        r = self.norm(p, self.gw_res())
        self.assertEqual(r["state"], "NORMALIZED")
        self.assertEqual((r["rows_total"], r["rows_before_target"], r["rows_normalized"], r["rows_exact_duplicate"]),
                         (69, 1, 62, 1))
        self.assertEqual(r["quarantine_reasons"], {"CONFLICTING_DUPLICATE": 2, "VALUE_MISSING": 1, "FUTURE_DATE": 1,
                                                   "DATE_UNPARSEABLE": 1})
        out = [x for x in self.rows(r["partitions"]) if x["station_name"] != "C"]
        self.assertEqual(sorted(x["value_raw"] for x in out), ["-3.5", "5.25"])       # no sign flip
        b = next(x for x in out if x["station_name"] == "B")
        self.assertEqual((b["coord_flag"], b["unit"], b["unit_source"]), ("ZERO", "m", "value_header"))
        self.assertEqual((b["station_name"], b["district_label"], b["district_lgd"]), ("B", "Puri", "345"))
        self.assertEqual((b["station_id"], b["station_id_source"]), ("B@0,0", "published_name_with_coordinates"))
        self.assertTrue(any("mixed value signs" in f for f in r["findings"]))
        with gzip.open(r["quarantine_path"], "rt", encoding="utf-8") as fh:
            self.assertEqual(sum(1 for _ in fh) - 1, 5)

    def test_mode_and_frequency_come_from_the_value_header(self):
        hdr = fx.NWDP_GW_HEADER + ["Groundwater Level Telemetry 6 Hourly (meter)"]
        p = self.write("t.csv", fx.csv_bytes(hdr, [fx.gw_row(1, "A", "Odisha", "Khordha", "20.1", "85.1",
                                                            "01-12-2026 06:00", "-14.0")]))
        r = self.norm(p, self.gw_res(mode="Manual", freq="Daily"))
        self.assertEqual((r["observation_type"], r["mode"], r["frequency"], r["mode_source"]),
                         ("GWL_TELEMETRY", "Telemetry", "Six Hourly", "value_header"))
        row = self.rows(r["partitions"])[0]
        self.assertEqual((row["mode"], row["observation_type"], row["value"]), ("Telemetry", "GWL_TELEMETRY", "-14.0"))

    def test_imd_actual_is_the_value_and_normal_is_kept_apart(self):
        hdr = ["State", "District", "Date", "Daily Actual", "Daily Normal", "Weekly Actual"]
        p = self.write("imd.csv", fx.csv_bytes(hdr, [["ODISHA", "PURI", "2021-07-01", "12.4", "9.8", "50"],
                                                     ["ODISHA", "PURI", "2021-07-02", "", "9.9", "50"]]))
        r = self.norm(p, {"dataset_kind": "rainfall", "resource_id": "imd", "package_name": "rainfall-daily-imd",
                          "unit": "mm", "observation_type": "RAINFALL_DISTRICT_IMD",
                          "aggregation": "DISTRICT_AGGREGATE_IMD", "mode": "", "frequency": "Daily",
                          "resource_name": "DistrictWise"})
        self.assertEqual(r["schema_family"], "IMD_DISTRICT_DAILY")
        out = self.rows(r["partitions"])
        self.assertEqual(len(out), 1)                       # the missing actual is not filled from the normal
        self.assertEqual((out[0]["value_raw"], out[0]["normal_value"], out[0]["aggregation"]),
                         ("12.4", "9.8", "DISTRICT_AGGREGATE_IMD"))
        self.assertEqual(r["quarantine_reasons"], {"VALUE_MISSING": 1})

    def test_header_only_unknown_layout_negative_rain_and_encoding(self):
        p = self.write("h.csv", fx.csv_bytes(fx.NWDP_RAIN_HEADER + [RAIN_VALUE], []))
        res = {"dataset_kind": "rainfall", "resource_id": "h", "package_name": "p", "unit": "mm",
               "observation_type": "RAINFALL_STATION_MANUAL", "aggregation": "STATION", "mode": "Manual",
               "frequency": "Daily", "resource_name": "r"}
        self.assertEqual(self.norm(p, res)["state"], "NO_DATA_ROWS")
        p = self.write("u.csv", b"foo,bar\n1,2\n")
        self.assertEqual(self.norm(p, {**res, "resource_id": "u"})["state"], "UNSUPPORTED_SCHEMA")
        rows = [fx.rain_row(1, "Bhadraké", "Odisha", "Puri", "19.8", "85.8", "01-07-2021 08:30", "-1"),
                fx.rain_row(2, "Bhadraké", "Odisha", "Puri", "19.8", "85.8", "02-07-2021 08:30", "3.0")]
        p = self.write("e.csv", fx.csv_bytes(fx.NWDP_RAIN_HEADER + [RAIN_VALUE], rows, encoding="cp1252"))
        r = self.norm(p, {**res, "resource_id": "e"})
        self.assertEqual(r["encoding"], "cp1252")
        self.assertEqual(r["quarantine_reasons"], {"NEGATIVE_RAINFALL": 1})
        self.assertEqual(self.rows(r["partitions"])[0]["station_name"], "Bhadraké")

    def test_wells_sharing_a_name_are_separated_by_coordinates_and_elevation(self):
        rows = [fx.gw_row(1, "Benibari", "Odisha", "Khordha", "20.1", "85.1", "27-11-2026 00:00", "-13.2"),
                fx.gw_row(2, "Benibari", "Odisha", "Khordha", "20.2", "85.2", "27-11-2026 00:00", "-19.3"),
                fx.gw_row(3, "Benibari", "Odisha", "Khordha", "20.1", "85.1", "27-11-2026 00:00", "-4.6")]
        rows[2][18] = "250"                                                    # other RL_MSL: a co-located well
        p = self.write("same.csv", fx.csv_bytes(fx.NWDP_GW_HEADER + [GW_VALUE], rows))
        r = self.norm(p, self.gw_res(rid="same"))
        self.assertEqual((r["rows_normalized"], r["rows_quarantined"]), (3, 0))
        self.assertEqual(sorted({x["station_id"] for x in self.rows(r["partitions"])}),
                         ["Benibari@20.1,85.1", "Benibari@20.2,85.2"])
        # the same well (name, coordinates, elevation) with two values at one time is still a conflict
        rows.insert(2, fx.gw_row(4, "Benibari", "Odisha", "Khordha", "20.2", "85.2", "27-11-2026 00:00", "-1.0"))
        p = self.write("same2.csv", fx.csv_bytes(fx.NWDP_GW_HEADER + [GW_VALUE], rows))
        self.assertEqual(self.norm(p, self.gw_res(rid="same2"))["quarantine_reasons"], {"CONFLICTING_DUPLICATE": 2})

    def test_file_without_station_column_keys_wells_by_village_and_coordinates(self):
        hdr = ["STATE", "District", "Block", "Village ", "Latitude", "Longitude", "Agency", "Date", "Water Level"]
        rows = [["RAJASTHAN", "Bharatpur", "KAMAN", "NAWGAON", "27.78", "77.26", "GWD", "30-05-2020", "6.75"],
                ["RAJASTHAN", "Bharatpur", "KAMAN", "LOHAGARH", "27.74", "77.31", "GWD", "30-05-2020", "3.65"]]
        p = self.write("rj.csv", fx.csv_bytes(hdr, rows))
        r = self.norm(p, self.gw_res(rid="rj", name="Ground Water Level Manual Monthly Rajasthan"))
        self.assertEqual((r["rows_normalized"], r["rows_quarantined"]), (2, 0))        # two wells, no false conflict
        out = self.rows(r["partitions"])
        self.assertEqual({x["station_id_source"] for x in out}, {"derived_village_coordinates"})
        self.assertEqual(sorted(x["station_id"] for x in out), ["LOHAGARH@27.74,77.31", "NAWGAON@27.78,77.26"])
        self.assertEqual({x["station_name"] for x in out}, {""})                       # no invented name

    def test_reprocessing_replaces_outputs_and_failure_leaves_none(self):
        p = self.write("g.csv", gw_package()[2])
        r1 = self.norm(p, self.gw_res())
        r2 = self.norm(p, self.gw_res())
        self.assertEqual([x["path"] for x in r1["partitions"]], [x["path"] for x in r2["partitions"]])
        self.assertEqual(len(list(self.cfg.p("processed_dir").rglob("*.csv.gz"))), 1)
        self.assertEqual(list(self.cfg.p("processed_dir").rglob("*.tmp")), [])


# =========================================================================================== coverage / compare
class CoverageCompareTests(Base):
    def make_parts(self, rows, rid="r1", mode="Manual"):
        p = self.tp.path(f"in/{rid}.csv")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(fx.csv_bytes(fx.NWDP_GW_HEADER + [GW_VALUE], rows))
        r = nz.normalize_file(p, {"dataset_kind": "groundwater", "resource_id": rid, "package_name": "p", "unit": "m",
                                  "observation_type": f"GWL_{mode.upper()}", "aggregation": "STATION", "mode": mode,
                                  "frequency": "Quarterly", "resource_name": "x"}, rid * 8,
                              self.cfg.p("processed_dir"), date(2020, 1, 1), TODAY, ["utf-8-sig"], 2)
        return [Path(x["path"]) for x in r["partitions"]]

    def test_coverage_counts_and_identity_checks(self):
        parts = self.make_parts([
            fx.gw_row(1, "A", "Odisha", "Khordha", "20.1", "85.1", "10-01-2021 00:00", "5.0"),
            fx.gw_row(2, "A", "Odisha", "Khordha", "20.1", "85.1", "10-05-2022 00:00", "6.0"),
            fx.gw_row(3, "Z", "Odisha", "Khurda", "10.0", "78.0", "10-05-2022 00:00", "2.0", dlgd=""),  # in TN box
        ])
        res = cov.coverage("groundwater", parts, date(2020, 1, 1), TODAY, StatePolygons(self.cfg.p("state_boundaries")),
                           Districts(self.cfg.p("lgd_districts")))
        row = res["rows"][0]
        self.assertEqual((row["canonical_state"], row["rows"], row["stations"], row["months_with_data"]),
                         ("Odisha", 3, 2, 2))
        self.assertEqual(row["lgd_districts_resolved"], 1)              # Khurda is an official alternate name
        self.assertEqual(row["lgd_districts_missing"], "Puri")
        self.assertEqual(len(res["coordinate_mismatches"]), 1)
        self.assertEqual(res["coordinate_mismatches"][0]["located_in_pilot_state"], "Tamil Nadu")
        st = {s["state_or_ut"]: s["status"] for s in res["states"]}
        self.assertEqual(st["Odisha"], "OBSERVATIONS_PRESENT")
        self.assertEqual(st["Kerala"], "NO_OBSERVATIONS_IN_PROCESSED_FILES")

    def test_cross_resource_identical_records_are_reported(self):
        row = fx.gw_row(1, "A", "Odisha", "Khordha", "20.1", "85.1", "10-01-2021 00:00", "5.0")
        p1 = self.make_parts([row], "r1")
        p2 = self.make_parts([row], "r2")
        dups = cov.cross_resource_duplicates(sorted({p.parent for p in p1 + p2}), set(p1 + p2))
        self.assertEqual([d["identical_records"] for d in dups], [1])

    def test_co_located_wells_pair_by_name_not_by_order(self):
        def st(key, name):
            return rc.Station(key, name, "Khordha", "345", "MANUAL", 22.2356, 75.0933, "CGWB", "", "m")
        wris = {("CGWB", "w1"): st(("CGWB", "w1"), "Manawar1"), ("CGWB", "w2"): st(("CGWB", "w2"), "Manawar(D)")}
        nwdp = {("n", "a"): st(("n", "a"), "Manawar(D)"), ("n", "b"): st(("n", "b"), "Manawar1")}
        pairs = rc.pair_stations(wris, nwdp)
        self.assertEqual(pairs[("CGWB", "w1")][0], ("n", "b"))
        self.assertEqual(pairs[("CGWB", "w2")][0], ("n", "a"))

    def test_four_state_comparison_pairs_by_coordinates_and_mode(self):
        parts = self.make_parts([
            fx.gw_row(1, "A", "Odisha", "Khordha", "20.10000", "85.10000", "10-01-2021 00:00", "5.0"),
            fx.gw_row(2, "A", "Odisha", "Khordha", "20.10000", "85.10000", "10-05-2021 00:00", "6.0"),
            fx.gw_row(3, "C", "Odisha", "Puri", "19.50000", "85.50000", "10-05-2021 00:00", "1.0", dlgd="346")])
        rec = {"stationCode": "W1", "stationName": "A-renamed", "latitude": "20.1003", "longitude": "85.0998",
               "agencyName": "CGWB", "state": "Odisha", "district": "Khordha", "dataAcquisitionMode": "Manual",
               "datatypeCode": "GGZ", "unit": "m", "description": "x"}
        tele = {**rec, "stationCode": "W2", "dataAcquisitionMode": "Telemetric"}        # same site, other mode
        fx.wris_gw_page(self.tp, "win1", "Odisha", "2021-01-01", "2021-12-31", [
            {**rec, "dataValue": 5.0, "dataTime": "2021-01-10T00:00:00"},
            {**rec, "dataValue": 4.0, "dataTime": "2021-03-10T00:00:00"},
            {**tele, "dataValue": -5.0, "dataTime": "2021-01-10T00:00:00"}])
        idx = rc.wris_index(self.tp.root, "groundwater", ["Odisha"])
        by_year = {2021: [p for p in parts if "year=2021" in p.as_posix()]}
        res = rc.compare_state("groundwater", "Odisha", idx["Odisha"], by_year, Districts(self.cfg.p("lgd_districts")),
                               date(2020, 1, 1), TODAY)
        self.assertEqual(res["pairs"], {"COORD": 1})
        rows = {(r["district"], r["mode"]): r for r in res["rows"]}
        k = rows[("Khordha", "MANUAL")]
        self.assertEqual((k["both_station_days"], k["wris_only_station_days"], k["nwdp_only_station_days"]), (1, 1, 1))
        self.assertEqual((k["same_timestamp_same_value"], k["same_timestamp_different_value"]), (1, 0))
        self.assertEqual(rows[("Khordha", "TELEMETRIC")]["wris_only_station_days"], 1)     # never paired across modes
        self.assertEqual(rows[("Puri", "MANUAL")]["nwdp_only_station_days"], 1)


# =========================================================================================== pipeline
class PipelineTests(Base):
    def setUp(self):
        super().setUp()
        self.pkg, self.res, self.body = gw_package()
        rpkg, self.rres, rbody = rain_package()
        cp = self.catalogue([self.pkg, rpkg])
        srv = fx.FakeServer()
        srv.add(self.res["url"], self.body)
        srv.add(self.rres["url"], rbody)
        dlm.run(self.cfg, cp, srv, ["groundwater", "rainfall"], sleep=lambda s: None, progress=lambda m: None,
                downloader=fx.make_downloader(self.tp, cp, srv))
        cp.close()
        self.cps.remove(cp)
        self.args = Namespace(datasets=["groundwater", "rainfall"], states=None, priority=None, resource_ids=None)

    def test_process_is_recorded_relative_and_skips_unchanged(self):
        out = pipeline.process(self.cfg, self.args)
        self.assertEqual((out["processed"], out["failed"]), (2, 0))
        with ck.NwdpCheckpoint(self.cfg.p("processing_checkpoint"), readonly=True) as pc:
            for r in pc.rows("SELECT partitions_json FROM processing"):
                for p in json.loads(r["partitions_json"]):
                    self.assertFalse(Path(p["path"]).is_absolute())
                    self.assertTrue((self.tp.root / p["path"]).is_file())
        self.assertEqual(pipeline.process(self.cfg, self.args)["skipped_unchanged"], 2)

    def test_tampered_raw_file_is_not_processed_and_fails_verification(self):
        self.assertEqual(pipeline.verify(self.cfg)["result"], "PASS")
        with ck.NwdpCheckpoint(self.cfg.p("checkpoint"), readonly=True) as cp:
            rel = cp.one("SELECT raw_rel FROM downloads WHERE resource_id=?", (self.res["id"],))
        raw = self.tp.root / rel
        raw.chmod(0o666)
        raw.write_bytes(self.body + b"x")
        v = pipeline.verify(self.cfg)
        self.assertEqual(v["result"], "FAIL")
        self.assertIn("sha256 differs from the checkpoint", v["problems"][0]["problems"])
        out = pipeline.process(self.cfg, self.args)
        self.assertEqual(out["failed"], 1)

    def test_reports_coverage_and_comparison_write_only_their_own_outputs(self):
        fx.wris_checkpoints(self.tp)
        fx.wris_gw_page(self.tp, "win1", "Odisha", "2021-01-01", "2021-12-31", [])
        before = self.tp.files()
        pipeline.process(self.cfg, self.args)
        pipeline.run_coverage(self.cfg)
        cmp = pipeline.run_compare(self.cfg, ["Odisha"])
        rep = pipeline.reports(self.cfg)
        after = self.tp.files()
        for k, v in before.items():
            self.assertEqual(after.get(k), v, f"pre-existing file changed or removed: {k}")
        allowed = ("data/processed/nwdp/", "data/audit/nwdp/", "data/checkpoints/nwdp_", "logs/nwdp_collection/")
        for k in set(after) - set(before):
            self.assertTrue(k.startswith(allowed), f"unexpected write: {k}")
        self.assertEqual(cmp["india_wris_window_status"]["groundwater"]["Odisha"],
                         {"VERIFIED_COMPLETE": 1, "PENDING": 1})
        self.assertEqual(list(self.tp.path("logs/nwdp_collection/wris_snapshots").glob("*.sqlite")), [])
        audit = self.cfg.p("audit_dir")
        for name in ("dataset_inventory.csv", "download_manifest.csv", "nationwide_groundwater_coverage.csv",
                     "nationwide_rainfall_coverage.csv", "four_state_groundwater_comparison.csv",
                     "four_state_rainfall_comparison.csv", "source_gap_analysis.json", "bulk_collection_summary.json"):
            self.assertTrue((audit / name).is_file(), name)
        self.assertEqual(rep["summary"]["verification"], "PASS")
        with open(audit / "four_state_rainfall_comparison.csv", encoding="utf-8") as fh:
            r = next(csv.DictReader(fh))
        self.assertEqual((r["nwdp_station_days"], r["wris_station_days"]), ("1", "0"))
        gap = json.loads((audit / "source_gap_analysis.json").read_text(encoding="utf-8"))
        self.assertTrue(all("operator" in s["india_wris_collector_still_needed"] or
                            s["india_wris_collector_still_needed"].startswith("YES") for s in gap["source_selection"]))


if __name__ == "__main__":
    unittest.main()
