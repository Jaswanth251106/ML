"""Offline tests for the ET source-contract repair (2026-12-04): the real catalogue lists no ET dataset.

- the REAL archived catalogue answer of live run 1 is classified as 'no ET dataset' and no other code (RAINF ...)
  is ever selected;
- the collector records NOT_LISTED, names the endpoint identity and the remaining discovery blocker, and a rerun
  sends no new request (no silent retry of the failed contract check);
- the single contract probe is judged against the archived Chennai values, with unit and actual/reference left
  unknown;
- the probe CLI refuses before any request without approval or the parallel gate.
"""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from level3_evapotranspiration.src import et_checkpoint as ck
from level3_evapotranspiration.src import et_collector as col
from level3_evapotranspiration.src import et_contract as ec
from level3_evapotranspiration.src.et_client import EtClient
from level3_evapotranspiration.src.et_config import ROOT
from level3_evapotranspiration.tests.fake_et import FakeEt, Sandbox, ok

REAL_CATALOGUE = ROOT / "data/raw/evapotranspiration/collection/discovery/catalogue/20261204T053856_d7d85938ae.json.gz"


class NoEtCatalogue(FakeEt):
    """The real situation: the catalogue lists station datasets only (rows copied from the archived live answer
    when it is present, else a representative subset)."""

    def route(self, path, q, payload):
        if path == "/DataSet/DataSetList":
            if REAL_CATALOGUE.exists():
                return json.loads(gzip.decompress(REAL_CATALOGUE.read_bytes())), 200
            return ok([{"datasetcode": "RAINF", "datasetdescription": "Rainfall"},
                       {"datasetcode": "GWATERLVL", "datasetdescription": "Ground Water Level"}]), 200
        if path.startswith("/master"):
            raise AssertionError("discovery must not run without a verified ET district/agency source")
        return super().route(path, q, payload)


def run_collector(sb: Sandbox, fake: FakeEt):
    cp = ck.Checkpoint(sb.cfg.path("checkpoint_path"))
    client = EtClient(sb.cfg, cp, fake, sb.cfg.path("raw_dir"), run_id=cp.start_run(os.getpid(), "t"),
                      sleeper=lambda s: None)
    c = col.Collector(sb.cfg, sb.queue, cp, client, sleeper=lambda s: None, stop_requested=lambda: False)
    try:
        return c.run(), cp
    except col.StopRun as exc:
        return exc, cp


class CatalogueTests(unittest.TestCase):
    @unittest.skipUnless(REAL_CATALOGUE.exists(), "archived live catalogue answer not present")
    def test_real_archived_catalogue_has_no_et_dataset_and_nothing_is_substituted(self):
        doc = json.loads(gzip.decompress(REAL_CATALOGUE.read_bytes()))
        rows = ec.classify(200, json.dumps(doc).encode()).records
        self.assertIn("RAINF", {r.get("datasetcode") for r in rows})
        with self.assertRaises(ec.NoCatalogueCode) as cm:
            ec.select_dataset_code(rows, ["evapotranspiration", "evapo transpiration"], None)
        self.assertIn("No other dataset's code is substituted", str(cm.exception))

    def test_et_like_rows_still_need_an_explicit_choice(self):
        rows = [{"datasetcode": "PET", "datasetdescription": "Potential Evapotranspiration"},
                {"datasetcode": "RAINF", "datasetdescription": "Rainfall"}]
        with self.assertRaises(ec.ContractBlocked):        # ET-like but not exact: old rule, unchanged
            ec.select_dataset_code(rows, ["evapotranspiration"], None)

    def test_exact_et_code_still_resolves(self):
        rows = [{"datasetcode": "ET_TEST", "datasetdescription": "Evapo Transpiration"}]
        self.assertEqual(ec.select_dataset_code(rows, ["evapo transpiration"], None)[0], "ET_TEST")


class CollectorBlockTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def test_not_listed_recorded_precise_blocker_and_no_silent_retry(self):
        fake = NoEtCatalogue()
        res, cp = run_collector(self.sb, fake)
        try:
            self.assertIsInstance(res, col.StopRun)
            self.assertEqual(res.outcome, col.BLOCKED_CONTRACT)
            for needle in ("NOT_LISTED", "no other dataset's code is substituted", "getevapoTranspirationByState",
                           "not yet probed live", "REMAINING BLOCKER", "C34"):
                self.assertIn(needle, res.detail)
            self.assertIsNone(cp.get_meta("dataset_code"))
            self.assertEqual(json.loads(cp.get_meta("catalogue_status"))["status"], "NOT_LISTED")
            self.assertEqual(len(fake.log), 1)                       # the catalogue only
        finally:
            cp.close()
        res2, cp2 = run_collector(self.sb, fake)                    # resume: stored catalogue evidence is reused
        cp2.close()
        self.assertEqual(res2.outcome, col.BLOCKED_CONTRACT)
        self.assertEqual(len(fake.log), 1)                           # no new request

    def test_verified_probe_is_reported_but_discovery_stays_blocked(self):
        cp = ck.Checkpoint(self.sb.cfg.path("checkpoint_path"))
        cp.set_meta(col.PROBE_META, json.dumps({"verdict": "VERIFIED", "raw_path": "contract_probe/x.json.gz"}))
        cp.close()
        res, cp = run_collector(self.sb, NoEtCatalogue())
        cp.close()
        self.assertIn("VERIFIED live by the contract probe", res.detail)
        self.assertIn("REMAINING BLOCKER", res.detail)


class ProbeEvaluationTests(unittest.TestCase):
    cal = json.loads((ROOT / "config/et.json").read_text(encoding="utf-8"))["calibration"]

    def rows(self, district="Chennai", v1=0.13, v2=0.16):
        return [{"stateName": "Tamil Nadu", "stateCode": "TN", "districtName": district, "date": d, "dataValue": v}
                for d, v in (("2024-02-01", 0.12), ("2024-02-02", v1), ("2024-02-03", v2))]

    def test_archived_values_reproduced_is_verified_without_claiming_unit(self):
        v = col.evaluate_probe(ec.OK, self.rows(), self.cal)
        self.assertEqual(v["verdict"], "VERIFIED")
        self.assertEqual(v["unit"], "NOT SUPPLIED by the source")
        self.assertIn("UNVERIFIED", v["actual_or_reference_et"])
        self.assertEqual(v["values_returned_for_known_dates"], {"2024-02-02": [0.13], "2024-02-03": [0.16]})

    def test_mismatch_other_district_or_no_data_is_not_verified(self):
        self.assertEqual(col.evaluate_probe(ec.OK, self.rows(v1=0.2), self.cal)["verdict"], "NOT_VERIFIED")
        self.assertEqual(col.evaluate_probe(ec.OK, self.rows(district="Karur"), self.cal)["verdict"], "NOT_VERIFIED")
        self.assertEqual(col.evaluate_probe(ec.NO_DATA_ET, [], self.cal)["verdict"], "NOT_VERIFIED")

    def test_probe_request_through_the_real_client_is_one_attempt(self):
        sb = Sandbox()
        try:
            fake = FakeEt()
            fake.fail_windows.add(tuple(self.cal["short_window"]))  # a 503: must NOT be retried by the probe
            cp = ck.Checkpoint(sb.cfg.path("checkpoint_path"))
            client = EtClient(sb.cfg, cp, fake, sb.cfg.path("raw_dir"), run_id=cp.start_run(os.getpid(), "p"),
                              sleeper=lambda s: None, max_requests=1, stop_check=lambda: True)
            q = ec.data_params("Tamil Nadu", "Chennai", "NRSC VIC MODEL", *self.cal["short_window"], 0, 1000)
            res = client.call(kind="contract_probe", path="/Dataset/Evapo Transpiration", query=q,
                              rel_dir="contract_probe", page=0)
            cp.close()
            self.assertEqual(len(fake.log), 1)
            self.assertEqual(col.evaluate_probe(res.cls.kind, res.cls.records, self.cal)["verdict"], "NOT_VERIFIED")
        finally:
            sb.cleanup()


class ProbeCliRefusalTests(unittest.TestCase):
    def test_probe_refuses_before_any_request(self):
        cp = ROOT / "data/checkpoints/evapotranspiration.sqlite"
        before = (cp.stat().st_size, cp.stat().st_mtime_ns) if cp.exists() else None
        lock = ROOT / "logs/et_collection/collector.lock"
        lock_before = lock.exists()
        real_q = json.loads((ROOT / "config/et_four_state_queue.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            qp = Path(d) / "q.json"
            for approval, code, text in (({"approved": False}, 2, "not approved"),
                                         ({"approved": True, "approved_by": "Test",
                                           "approved_on": "2026-12-03T00:00:00+00:00"}, 8, "not accepted")):
                qp.write_text(json.dumps(dict(real_q, live_collection_approval=approval)), encoding="utf-8")
                r = subprocess.run([sys.executable, "-B", str(ROOT / "level3_evapotranspiration/collect_et.py"),
                                    "--queue", str(qp), "--contract-probe"], cwd=str(ROOT), capture_output=True,
                                   text=True, timeout=180)
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                self.assertIn(text, r.stdout)
                self.assertIn("no request sent", r.stdout)
        after = (cp.stat().st_size, cp.stat().st_mtime_ns) if cp.exists() else None
        self.assertEqual(after, before)
        self.assertEqual(lock.exists(), lock_before)


class VerifiedRegistryDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def test_verified_registry_unblocks_not_listed_catalogue_and_collects(self):
        import csv
        from level3_evapotranspiration.src import et_coverage as cov
        from level3_evapotranspiration.src.et_discovery import REGISTRY_COLUMNS

        reg_path = self.sb.root / "data/processed/evapotranspiration/et_source_registry.csv"
        reg_path.parent.mkdir(parents=True, exist_ok=True)
        with reg_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=REGISTRY_COLUMNS)
            w.writeheader()
            w.writerow({
                "state": "Tamil Nadu", "state_id": "TN", "district_name": "Chennai",
                "source_district_name": "Chennai", "district_source_id": "129004",
                "lgd_district_code": "570", "lgd_district_name": "Chennai",
                "alternative_district_names": "", "agency": "NRSC VIC MODEL",
                "product_source_identity": "India-WRIS NRSC VIC MODEL",
                "validation_status": "VERIFIED_WITH_DATA", "evidence_type": "LIVE_ET_API_PROBE",
                "evidence_ref": "probe.json", "last_attempted_utc": "2026-12-04T00:00:00Z",
                "supported_historical_dates": "2024-02-01..2024-03-02", "may_proceed": "true",
                "unresolved_reason": "",
            })
            w.writerow({
                "state": "Tamil Nadu", "state_id": "TN", "district_name": "Mayiladuthurai",
                "source_district_name": "", "district_source_id": "",
                "lgd_district_code": "735", "lgd_district_name": "Mayiladuthurai",
                "alternative_district_names": "", "agency": "NRSC VIC MODEL",
                "product_source_identity": "India-WRIS NRSC VIC MODEL",
                "validation_status": "UNRESOLVED_NO_DATA", "evidence_type": "LIVE_ET_API_PROBE",
                "evidence_ref": "probe2.json", "last_attempted_utc": "2026-12-04T00:00:00Z",
                "supported_historical_dates": "", "may_proceed": "false",
                "unresolved_reason": "Data NOT Fetch",
            })

        class RegistryFakeEt(NoEtCatalogue):
            def route(self, path, q, payload):
                if path == "/Dataset/Evapo Transpiration":
                    s, e = q["startdate"], q["enddate"]
                    rows = [{"stateName": "Tamil Nadu", "stateCode": "TN", "districtName": q["districtName"],
                             "date": "2024-02-02", "dataValue": 0.13},
                            {"stateName": "Tamil Nadu", "stateCode": "TN", "districtName": q["districtName"],
                             "date": "2024-02-03", "dataValue": 0.16}]
                    if s <= "2024-02-02" <= e:
                        return ok(rows), 200
                    return {"statusCode": 500, "message": "Data NOT Fetch", "data": []}, 200
                return super().route(path, q, payload)

        self.sb.queue.states = ["Tamil Nadu"]
        res, cp = run_collector(self.sb, RegistryFakeEt())
        try:
            self.assertEqual(res, col.QUEUE_FINISHED)
            self.assertEqual(cp.get_meta("discovery_mode"), "VERIFIED_SOURCE_REGISTRY")
            self.assertIsNone(cp.get_meta("dataset_code"))
            summary = cov.export(cp, self.sb.cfg, self.sb.queue, 4)
            self.assertTrue(summary["complete"])
            self.assertEqual(summary["source"]["catalogue_status"], "NOT_LISTED")
            self.assertEqual(summary["counters"]["source_districts"], 1)
        finally:
            cp.close()


if __name__ == "__main__":
    unittest.main()
