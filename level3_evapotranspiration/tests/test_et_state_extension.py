"""A state added to the ET queue after discovery gets units from the verified registry; earlier states are untouched."""
from __future__ import annotations

import csv
import unittest

from level3_evapotranspiration.src import et_collector as col
from level3_evapotranspiration.src.et_discovery import REGISTRY_COLUMNS
from level3_evapotranspiration.tests.fake_et import Sandbox, ok
from level3_evapotranspiration.tests.test_et_source_identity import NoEtCatalogue, run_collector


def row(state, sid, district, did):
    return {"state": state, "state_id": sid, "district_name": district, "source_district_name": district,
            "district_source_id": did, "lgd_district_code": "1", "lgd_district_name": district,
            "alternative_district_names": "", "agency": "NRSC VIC MODEL", "product_source_identity": "t",
            "validation_status": "VERIFIED_WITH_DATA", "evidence_type": "LIVE_ET_API_PROBE", "evidence_ref": "p.json",
            "last_attempted_utc": "2026-12-04T00:00:00Z", "supported_historical_dates": "x", "may_proceed": "true",
            "unresolved_reason": ""}


class Fake(NoEtCatalogue):
    def route(self, path, q, payload):
        if path == "/Dataset/Evapo Transpiration":
            if q["startdate"] <= "2024-02-02" <= q["enddate"]:
                return ok([{"stateName": q["stateName"], "stateCode": "X", "districtName": q["districtName"],
                            "date": "2024-02-02", "dataValue": 0.13},
                           {"stateName": q["stateName"], "stateCode": "X", "districtName": q["districtName"],
                            "date": "2024-02-03", "dataValue": 0.16}]), 200
            return {"statusCode": 500, "message": "Data NOT Fetch", "data": []}, 200
        return super().route(path, q, payload)


class StateExtensionTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()
        self.reg = self.sb.root / "data/processed/evapotranspiration/et_source_registry.csv"
        self.reg.parent.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.sb.cleanup()

    def write(self, rows):
        with self.reg.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=REGISTRY_COLUMNS)
            w.writeheader()
            w.writerows(rows)

    def test_new_state_is_added_and_old_state_untouched(self):
        tn = row("Tamil Nadu", "TN", "Chennai", "129004")
        self.write([tn])
        self.sb.queue.states = ["Tamil Nadu"]
        res, cp = run_collector(self.sb, Fake())
        self.assertEqual(res, col.QUEUE_FINISHED)
        before = {k: cp.scalar(f"SELECT COUNT(*) FROM {k}") for k in ("units", "windows")}
        tn_units = [dict(r) for r in cp.conn.execute("SELECT * FROM units ORDER BY unit_id")]
        cp.close()
        self.write([tn, row("Kerala", "KL", "Thiruvananthapuram", "1")])
        self.sb.queue.states = ["Tamil Nadu", "Kerala"]
        res, cp = run_collector(self.sb, Fake())
        try:
            self.assertEqual(res, col.QUEUE_FINISHED)
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM units WHERE state='Kerala'"), 1)
            self.assertEqual([dict(r) for r in cp.conn.execute("SELECT * FROM units WHERE state='Tamil Nadu'")], tn_units)
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM windows w JOIN units u USING(unit_id) WHERE u.state='Tamil Nadu'"),
                             before["windows"])
            self.assertGreater(cp.scalar("SELECT COUNT(*) FROM windows w JOIN units u USING(unit_id) WHERE u.state='Kerala'"), 0)
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM windows WHERE status IN ('PENDING','PARTIAL','FAILED')"), 0)
        finally:
            cp.close()

    def test_state_without_registry_rows_adds_nothing(self):
        self.write([row("Tamil Nadu", "TN", "Chennai", "129004")])
        self.sb.queue.states = ["Tamil Nadu"]
        res, cp = run_collector(self.sb, Fake())
        cp.close()
        self.sb.queue.states = ["Tamil Nadu", "Kerala"]
        res, cp = run_collector(self.sb, Fake())
        try:
            self.assertEqual(cp.scalar("SELECT COUNT(*) FROM units WHERE state='Kerala'"), 0)
            self.assertIn("Kerala", cp.get_meta("states_not_in_source"))
        finally:
            cp.close()


if __name__ == "__main__":
    unittest.main()
