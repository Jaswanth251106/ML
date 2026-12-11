"""Offline tests for the M1 audit tools (tools/m1_audit, tools/verify_m1.py).

Synthetic inputs are tiny files created in a temporary folder under logs/; they are test
fixtures, not datasets. The last test class checks the real deliverables when present.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import runpy
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools import verify_m1 as vm1
from tools.m1_audit import common as c
from tools.m1_audit import overlap as ov
from tools.m1_audit import profilers as pf
from tools.m1_audit import reports as rp

ROOT = Path(__file__).resolve().parents[2]
NWDP_HEADER = ["SlNo", "Station", "Agency", "State LGD Code", "State", "District LGD Code", "District", "Tehsil",
               "Block", "Village", "River", "Basin", "Tributary", "Subtributary", "SubSubtributary", "Local River",
               "Latitude", "Longitude", "RL_MSL", "Data Acquisition Time", "Groundwater Level Telemetry 6 Hourly (meter)"]


class TempDirMixin:
    def tmp(self) -> Path:
        t = tempfile.TemporaryDirectory(prefix="m1test_", dir=ROOT / "logs")
        self.addCleanup(t.cleanup)
        return Path(t.name)


def nwdp_row(i, station, ts, value, district="Salem", lgd="584", lat="11.48", lon="78.63"):
    return [str(i), station, "Tamil Nadu SW GW", "33", "Tamil Nadu", lgd, district, "-", "-", "-", "-", "-", "-", "-",
            "-", "-", lat, lon, "", ts, value]


def write_nwdp(path: Path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(NWDP_HEADER)
        w.writerows(rows)


class ParsingTests(unittest.TestCase):
    def test_legacy_retry_after_requires_modification(self):
        components = json.loads((ROOT / "config/m1_collector_components.json").read_text(encoding="utf-8"))
        component = next(c for c in components["components"] if c["id"] == "C03")
        path = c.legacy_roots(c.load_config())[component["root"]] / component["file"]
        if not path.is_file():
            # Level 7A: C03 lives in the Recycle Bin copy of E:\classification model ($RKM3CNG), which vanished on
            # 2026-12-11 from outside the project. verify_m1 reports that root as missing (one clear FAIL).
            self.skipTest(f"legacy source vanished: {path}")
        # Exercise only the delay calculation. No HTTP client, sleep, or collector entry point.
        policy = runpy.run_path(str(path))
        delay = policy["compute_backoff_delay"](0, policy["RetryConfig"](), "600")
        self.assertEqual(delay, 180)
        self.assertLess(delay, 600)
        self.assertEqual(component["classification"], "REUSABLE WITH MODIFICATION")
        matrix = c.read_csv(c.OUTPUT_DIR / "collector_component_reuse_matrix.csv")
        self.assertEqual(next(r for r in matrix if r["component_id"] == "C03")["classification"],
                         component["classification"])

    def test_date_formats(self):
        self.assertEqual(c.parse_date("24-08-2020 16:55"), "2020-08-24")
        self.assertEqual(c.parse_date("2024-02-24T00:00:00"), "2024-02-24")
        self.assertEqual(c.parse_date("2021-01-01"), "2021-01-01")
        self.assertEqual(c.parse_date("20140101"), "2014-01-01")
        self.assertIsNone(c.parse_date("garbage"))
        self.assertIsNone(c.parse_date(None))

    def test_value_classification(self):
        self.assertEqual(c.classify_value("-23.47"), (-23.47, "finite"))
        self.assertEqual(c.classify_value(1.5), (1.5, "finite"))
        self.assertEqual(c.classify_value("")[1], "missing")
        self.assertEqual(c.classify_value("-")[1], "missing")
        self.assertEqual(c.classify_value(None)[1], "missing")
        self.assertEqual(c.classify_value("abc")[1], "non_numeric")
        self.assertEqual(c.classify_value("nan")[1], "non_finite")
        self.assertEqual(c.classify_value(float("inf"))[1], "non_finite")

    def test_coordinates(self):
        self.assertEqual(c.coord_status("11.0", "78.0"), "ok")
        self.assertEqual(c.coord_status("0", "0"), "zero")
        self.assertEqual(c.coord_status("", "78"), "missing")
        self.assertEqual(c.coord_status("51.5", "0.1"), "out_of_india_bbox")


class ChecksumTests(TempDirMixin, unittest.TestCase):
    def test_sha256_matches_hashlib_and_is_reproducible(self):
        d = self.tmp()
        p = d / "f.bin"
        data = os.urandom(5 * 1024 * 1024 + 17)  # spans more than one read chunk
        p.write_bytes(data)
        self.assertEqual(c.sha256_file(p), hashlib.sha256(data).hexdigest())
        self.assertEqual(c.sha256_file(p), c.sha256_file(p))

    def test_tree_digest_is_order_independent_and_content_sensitive(self):
        a = [("x/1.json", "aa"), ("x/2.json", "bb")]
        self.assertEqual(c.tree_digest(a), c.tree_digest(list(reversed(a))))
        self.assertNotEqual(c.tree_digest(a), c.tree_digest([("x/1.json", "aa"), ("x/2.json", "bc")]))

    def test_token_count_across_chunk_boundary(self):
        d = self.tmp()
        p = d / "big.json"
        token = b'"stationCode"'
        filler = b"x" * (8 * 1024 * 1024 - 5)  # token straddles the 8 MiB read boundary
        p.write_bytes(filler + token + b":1," + token + b":2")
        self.assertEqual(pf.count_token(p), 2)


class SafetyTests(TempDirMixin, unittest.TestCase):
    def test_refuses_writes_outside_project_or_into_legacy_roots(self):
        cfg = c.load_config()
        legacy = list(c.legacy_roots(cfg).values())
        with self.assertRaises(c.UnsafeWriteError):
            c.ensure_output_path(Path("E:/Aqua/x.csv"), legacy)
        with self.assertRaises(c.UnsafeWriteError):
            c.ensure_output_path(Path("D:/AquaViz_Data/x.csv"), legacy)
        with self.assertRaises(c.UnsafeWriteError):
            c.write_csv(Path("E:/MODEL/x.csv"), ["a"], [], legacy)
        ok = c.ensure_output_path(ROOT / "data/audit/m1/x.csv", legacy)
        self.assertEqual(ok, ROOT / "data/audit/m1/x.csv")

    def test_legacy_root_inside_project_is_still_refused(self):
        d = self.tmp()
        with self.assertRaises(c.UnsafeWriteError):
            c.ensure_output_path(d / "sub" / "f.csv", [d])

    def test_sqlite_copy_never_touches_the_original(self):
        d = self.tmp()
        src_dir = d / "legacy"
        src_dir.mkdir()
        db = src_dir / "checkpoint.sqlite"
        con = sqlite3.connect(db)
        con.execute("create table t(x)")
        con.execute("insert into t values (1)")
        con.commit()
        con.close()
        before = (c.sha256_file(db), db.stat().st_mtime_ns, sorted(p.name for p in src_dir.iterdir()))
        with c.SqliteCopy(db, temp_root=d / "tmpcopies") as sc:
            self.assertEqual(sc.con.execute("select count(*) from t").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                sc.con.execute("insert into t values (2)")  # read-only connection
            self.assertTrue(sc.unchanged)
        after = (c.sha256_file(db), db.stat().st_mtime_ns, sorted(p.name for p in src_dir.iterdir()))
        self.assertEqual(before, after)  # no -wal/-shm/-journal created next to the original
        self.assertEqual(list((d / "tmpcopies").iterdir()), [])  # temporary copy removed

    def test_missing_source_is_reported_not_raised(self):
        cfg = c.load_config()
        from tools import run_m1_audit as run
        asset = {"id": "TX01", "root": "AQUA", "path": "does/not/exist.csv", "kind": "file", "profiler": "nwdp_csv"}
        self.assertEqual(run.run_profiler(cfg, asset), {"asset_id": "TX01", "error": "no files found"})


class ProfileTests(TempDirMixin, unittest.TestCase):
    def test_counts_date_filter_and_duplicates(self):
        d = self.tmp()
        p = d / "gw.csv"
        write_nwdp(p, [
            nwdp_row(1, "A", "31-12-2019 23:00", "-1.0"),      # before window start
            nwdp_row(2, "A", "01-01-2020 00:00", "-1.1"),      # first in-scope day
            nwdp_row(3, "A", "01-01-2020 00:00", "-1.1"),      # exact duplicate (only SlNo differs)
            nwdp_row(4, "A", "02-01-2020 00:00", "-1.2"),
            nwdp_row(5, "A", "02-01-2020 00:00", "-9.9"),      # same key, conflicting value
            nwdp_row(6, "B", "03-01-2021 06:00", ""),          # missing value
            nwdp_row(7, "B", "04-01-2021 06:00", "-", lat="0", lon="0"),
        ])
        prof = pf.ObsProfile("T", dedup="contiguous")
        s = pf.profile_nwdp_csv(p, prof, "Telemetric")
        self.assertEqual(s["records_total"], 7)
        self.assertEqual(s["records_since_2020"], 6)
        self.assertEqual(s["earliest_date"], "2019-12-31")
        self.assertEqual(s["earliest_date_since_2020"], "2020-01-01")
        self.assertEqual(s["finite_values"], 5)
        self.assertEqual(s["finite_values_since_2020"], 4)
        self.assertEqual(s["nonfinite_values"], {"missing": 2})
        self.assertEqual(s["exact_duplicate_rows"], 1)
        self.assertEqual(s["duplicate_key_rows"], 2)
        self.assertEqual(s["conflicting_duplicate_key_rows"], 1)
        self.assertEqual(s["station_count"], 2)
        self.assertEqual(s["coordinate_status"], {"ok": 6, "zero": 1})
        self.assertEqual(s["records_by_year"], {"2019": 1, "2020": 4, "2021": 2})
        self.assertEqual(s["dedup_group_reentries"], 0)

    def test_non_contiguous_station_blocks_are_reported(self):
        d = self.tmp()
        p = d / "gw.csv"
        write_nwdp(p, [nwdp_row(1, "A", "01-01-2020 00:00", "1"), nwdp_row(2, "B", "01-01-2020 00:00", "1"),
                       nwdp_row(3, "A", "01-01-2020 00:00", "1")])
        prof = pf.ObsProfile("T", dedup="contiguous")
        s = pf.profile_nwdp_csv(p, prof, "Telemetric")
        self.assertEqual(s["dedup_group_reentries"], 1)
        self.assertEqual(s["exact_duplicate_rows"], 0)  # not detectable across blocks -> must be reported

    def test_requested_window_and_repeated_pages(self):
        d = self.tmp()
        base = d / "raw"
        (base / "Karur").mkdir(parents=True)
        rec = lambda code, t, v: {"stationCode": code, "stationName": code, "agencyName": "CGWB", "state": "Tamil Nadu",
                                  "district": "Karur", "dataAcquisitionMode": "Telemetric", "datatypeCode": "GGZ",
                                  "unit": "m", "latitude": 11.0, "longitude": 78.0, "dataTime": t, "dataValue": v}
        page0 = {"statusCode": 200, "message": "ok", "data": [rec("K1", "2019-06-01T00:00:00", -3.0),
                                                              rec("K1", "2018-01-01T00:00:00", -2.0)]}
        (base / "Karur/page_0.json").write_text(json.dumps(page0))
        (base / "Karur/page_1.json").write_text(json.dumps(page0))  # server repeated the page
        (base / "Karur/page_3.json").write_text(json.dumps({"statusCode": 500, "message": "No data found", "data": []}))
        prof = pf.ObsProfile("T", dedup="flush", window=("2019-01-01", "2026-01-01"))
        s = pf.profile_wris_page_dirs(base, prof)
        ps = s["extras"]["page_stats"]
        self.assertEqual(ps["repeated_identical_pages"], 1)
        self.assertEqual(ps["empty_pages"], 1)
        self.assertEqual(s["records_outside_requested_window"], 2)
        self.assertEqual(s["exact_duplicate_rows"], 2)
        self.assertFalse(s["extras"]["per_district"]["Karur"]["page_numbers_contiguous"])

    def test_pilot_gz_and_http_header_split(self):
        d = self.tmp()
        f = d / "state=X/district=Y/year=2020/agency=CGWB/w1.jsonl.gz"
        f.parent.mkdir(parents=True)
        env = {"request_params": {"startdate": "2020-01-01", "enddate": "2020-12-31"},
               "response_body": {"statusCode": 200, "message": "ok", "data": [
                   {"stationCode": "S", "dataTime": "2021-01-01T00:00:00", "dataValue": 1, "state": "X", "district": "Y",
                    "agencyName": "CGWB", "dataAcquisitionMode": "Manual"}]}}
        with gzip.open(f, "wt", encoding="utf-8") as g:
            g.write(json.dumps(env) + "\n")
        prof = pf.ObsProfile("T", dedup="flush")
        s = pf.profile_pilot_gz(d, prof)
        self.assertEqual(s["records_total"], 1)
        self.assertEqual(s["extras"]["windows_with_records_outside_request"], 1)
        status, body = pf.split_http_body(b"HTTP/1.1 200 \r\nA: b\r\n\r\n{\"x\":1}")
        self.assertEqual((status, body), ("HTTP/1.1 200", b"{\"x\":1}"))
        self.assertEqual(pf.split_http_body(b"{\"x\":1}"), (None, b"{\"x\":1}"))

    def test_label_profile(self):
        d = self.tmp()
        p = d / "labels.csv"
        p.write_text("assessment_year,district,assessment_unit_name,category\n2025,A,U1,Safe\n2025,A,U1,Safe\n"
                     "2025,B,U2,Critical\n", encoding="utf-8")
        s = pf.profile_label_csv(p)
        self.assertEqual(s["rows"], 3)
        self.assertEqual(s["duplicate_year_district_unit_rows"], 1)
        self.assertEqual(s["category_counts"], {"2025:Critical": 1, "2025:Safe": 2})


class OverlapTests(TempDirMixin, unittest.TestCase):
    def test_keyset_compare(self):
        a, b = ov.KeySet("a"), ov.KeySet("b")
        for k, v in (("k1", 1.0), ("k2", 2.0), ("k3", 3.0), ("k3", 3.5)):
            a.add(k, v)
        for k, v in (("k2", 2.0), ("k3", 9.0), ("k4", 4.0)):
            b.add(k, v)
        r = ov.compare(a, b)
        self.assertEqual((r["common_keys"], r["a_only_keys"], r["b_only_keys"]), (2, 1, 1))
        self.assertEqual(r["conflicting_values_on_common_keys"], 1)
        self.assertEqual((r["a_internal_duplicate_keys"], r["a_internal_conflicts"]), (1, 1))

    def test_equal_numbers_in_different_text_are_equal(self):
        self.assertEqual(ov.value_fp("-1.50"), ov.value_fp(-1.5))
        self.assertNotEqual(ov.value_fp("-1.5"), ov.value_fp("1.5"))

    def test_label_agreement_reports_but_never_merges(self):
        d = self.tmp()
        a, b = d / "a.csv", d / "b.csv"
        a.write_text("y,d,u,c\n2024,ARIYALUR,ANDIMADAM,Safe\n2024,ARIYALUR,SENDURAI,Critical\n", encoding="utf-8")
        b.write_text("y,d,u,c\n2024,Ariyalur,Andimadam,safe\n2024,Ariyalur,Sendurai,Over-Exploited\n", encoding="utf-8")
        r = ov.label_agreement(a, ("y", "d", "u", "c"), b, ("y", "d", "u", "c"), year="2024")
        self.assertEqual((r["common_name_keys"], r["category_disagreements"]), (2, 1))


class SeparationTests(unittest.TestCase):
    CFG = {"assets": [{"id": "GW01", "equivalent_to_dataset": True}, {"id": "ET08", "equivalent_to_dataset": False},
                      {"id": "ET01", "equivalent_to_dataset": True}]}

    def test_clean_tables_pass(self):
        manifests = {"groundwater": [{"asset_id": "GW01"}], "evapotranspiration": [{"asset_id": "ET01"}, {"asset_id": "ET08"}]}
        cov = {"groundwater": [{"asset_id": "GW01", "observation_level": "RAW_OBSERVATIONS"}],
               "evapotranspiration": [{"asset_id": "ET01", "observation_level": "RAW_OBSERVATIONS"}]}
        self.assertEqual(vm1.separation_errors(self.CFG, manifests, cov), [])

    def test_mixing_datasets_or_levels_or_variables_fails(self):
        manifests = {"groundwater": [{"asset_id": "GW01"}], "evapotranspiration": [{"asset_id": "ET01"}, {"asset_id": "ET08"}]}
        cov = {"groundwater": [{"asset_id": "ET01", "observation_level": "RAW_OBSERVATIONS"}],
               "evapotranspiration": [{"asset_id": "ET08", "observation_level": "RAW_OBSERVATIONS"},
                                      {"asset_id": "ET01", "observation_level": "DERIVED_SUMMARY"}]}
        errs = vm1.separation_errors(self.CFG, manifests, cov)
        self.assertEqual(len(errs), 3, errs)

    def test_manifest_and_schema_checks(self):
        good = {c_: "x" for c_ in rp.MANIFEST_COLUMNS} | {"dataset": "rainfall", "asset_id": "RF01"}
        self.assertEqual(vm1.manifest_errors("rainfall", [good]), [])
        bad = dict(good, dataset="groundwater", justification="")
        self.assertEqual(len(vm1.manifest_errors("rainfall", [bad])), 2)
        name = "groundwater_source_manifest.csv"
        self.assertEqual(vm1.schema_errors(name, rp.MANIFEST_COLUMNS, [dict(good, reuse_decision="IMPORTED LATER",
                                                                            observation_level="RAW_OBSERVATIONS")]), [])
        self.assertTrue(vm1.schema_errors(name, rp.MANIFEST_COLUMNS, [dict(good, reuse_decision="KEEP",
                                                                           observation_level="RAW_OBSERVATIONS")]))
        self.assertTrue(vm1.schema_errors(name, rp.MANIFEST_COLUMNS[:-1], []))

    def test_snapshot_diff(self):
        before = [{"root_id": "A", "relpath": "x", "size": 1, "mtime_ns": 5}, {"root_id": "A", "relpath": "y", "size": 1, "mtime_ns": 5}]
        now = [{"root_id": "A", "relpath": "x", "size": "1", "mtime_ns": "6"}, {"root_id": "A", "relpath": "z", "size": 1, "mtime_ns": 5}]
        d = vm1.snapshot_diff(before, now)
        self.assertEqual((d["added"], d["removed"], d["modified"]), ([("A", "z")], [("A", "y")], [("A", "x")]))
        self.assertEqual(vm1.snapshot_diff(before, before), {"added": [], "removed": [], "modified": []})


@unittest.skipUnless((c.OUTPUT_DIR / "groundwater_source_manifest.csv").exists(), "M1 deliverables not built yet")
class DeliverableTests(unittest.TestCase):
    def test_every_deliverable_matches_schema(self):
        for name in rp.DELIVERABLES:
            header, rows = vm1.load_rows(name)
            self.assertEqual(vm1.schema_errors(name, header, rows), [], name)

    def test_manifests_and_separation(self):
        manifests = {ds: vm1.load_rows(f)[1] for ds, f in rp.MANIFEST_FILE.items()}
        for ds, rows in manifests.items():
            self.assertTrue(rows, ds)
            self.assertEqual(vm1.manifest_errors(ds, rows), [], ds)
        cov = {ds: vm1.load_rows(f)[1] for ds, f in rp.COVERAGE_FILE.items()}
        self.assertEqual(vm1.separation_errors(c.load_config(), manifests, cov), [])

    def test_summary_geography_and_station_coverage(self):
        cfg = c.load_config()
        assets = {a["id"]: a for a in cfg["assets"]}
        roots = c.legacy_roots(cfg)
        audit = vm1.REPORT.read_text(encoding="utf-8")
        for aid, districts, statewide in (("RF14", 646, 17), ("GW20", 494, 13)):
            with self.subTest(asset=aid):
                asset = assets[aid]
                rows = c.read_csv(roots[asset["root"]] / asset["path"])
                state_label = "Tamil Nadu (State)"
                self.assertEqual(len(rows), districts + statewide)
                self.assertEqual(sum(bool(r["district_code"]) and r["district"] != state_label
                                     for r in rows), districts)
                self.assertEqual(sum(r["district_code"] == "" and r["district"] == state_label
                                     for r in rows), statewide)

                ds = asset["dataset"]
                manifest = next(r for r in vm1.load_rows(rp.MANIFEST_FILE[ds])[1] if r["asset_id"] == aid)
                split = f"{districts} district records and {statewide} statewide records"
                self.assertIn(split, asset["justification"])
                self.assertEqual(manifest["justification"], asset["justification"])
                self.assertIn(split, audit)
                self.assertEqual(manifest["content_class"], "DISTRICT_AND_STATE_SUMMARY")
                self.assertEqual(manifest["observation_level"], "DERIVED_SUMMARY")
                self.assertEqual(int(manifest["record_count"]), len(rows))
                self.assertNotIn(aid, {r["asset_id"] for r in vm1.load_rows(rp.COVERAGE_FILE[ds])[1]})

    def test_catalog_decisions_are_allowed_values(self):
        cfg = c.load_config()
        for a in cfg["assets"]:
            self.assertIn(a["decision"], rp.DECISIONS, a["id"])
            self.assertIn(a["observation_level"], rp.OBSERVATION_LEVELS, a["id"])
        comps = json.loads((ROOT / "config/m1_collector_components.json").read_text(encoding="utf-8"))["components"]
        for comp in comps:
            self.assertIn(comp["classification"], rp.COMPONENT_CLASSES, comp["id"])

    def test_verified_source_empty_only_with_evidence(self):
        _, rows = vm1.load_rows("missing_national_coverage_assessment.csv")
        for r in rows:
            if r["gap_class"] == "VERIFIED SOURCE EMPTY":
                # only an archived request+response whose checksum reproduces counts as source evidence
                self.assertIn("archived envelope", r["evidence"], r)
                self.assertIn("checksum verified", r["evidence"], r)
                self.assertNotEqual(r["granularity"], "state", r)

    def test_state_counts_are_never_summed_across_overlapping_assets(self):
        _, rows = vm1.load_rows("missing_national_coverage_assessment.csv")
        checked = 0
        for r in rows:
            if r["granularity"] == "state" and r["gap_class"] == "LOCALLY PARTIAL":
                per = dict(kv.split("=") for kv in r["evidence"].split("additive) ", 1)[1].split(";"))
                self.assertEqual(int(r["local_records_since_2020"]), max(int(v) for v in per.values()), r["state"])
                checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
