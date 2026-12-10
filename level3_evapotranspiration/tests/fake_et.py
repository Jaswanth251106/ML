"""In-process fake of the India-WRIS ET endpoints, shaped on the archived legacy responses (no network).

``ET_TEST`` / ``PET_TEST`` are test fixtures, not claims about the real catalogue.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

from level3_evapotranspiration.src.et_client import RawResponse
from level3_evapotranspiration.src.et_config import ROOT, EtConfig, load_queue

DNF = {"statusCode": 500, "message": "Data NOT Fetch", "data": []}
NO_DATA = {"statusCode": 500, "message": "No data found for the given criteria.", "data": []}
FIRST, LAST = date(2021, 1, 1), date(2025, 6, 30)      # legacy archive's observed availability


def ok(rows):
    return {"statusCode": 200, "message": "Data fetched successfully", "data": rows}


def value(district: str, d: date):
    if district == "Chennai" and d == date(2024, 2, 2):
        return 0.13
    if district == "Chennai" and d == date(2024, 2, 3):
        return 0.16
    if d.day == 15 and d.month == 6:
        return None                                    # a null value must stay null, never 0
    return round((d.toordinal() % 50) / 10 + 0.01, 2)


class FakeEt:
    def __init__(self, year_ok: bool = True, calibration_values_ok: bool = True) -> None:
        self.year_ok, self.cal_ok = year_ok, calibration_values_ok
        self.log: list[dict] = []
        self.fail_windows: set[tuple[str, str]] = set()
        self.flip_empty: set[tuple[str, str]] = set()     # first answer generic no-data, then "Data NOT Fetch"
        self.raise_after: int | None = None

    def __call__(self, method, url, body, headers) -> RawResponse:
        parts = urllib.parse.urlsplit(url)
        path, q = urllib.parse.unquote(parts.path), dict(urllib.parse.parse_qsl(parts.query))
        payload = json.loads(body) if body else None
        self.log.append({"path": path, "query": q, "payload": payload})
        if self.raise_after is not None and len(self.log) == self.raise_after:
            raise KeyboardInterrupt
        doc, status = self.route(path, q, payload)
        return RawResponse(status, [("Content-Type", "application/json")], json.dumps(doc).encode("utf-8"), 5)

    def route(self, path, q, payload):
        if path == "/DataSet/DataSetList":
            return ok([{"datasetcode": "GWATERLVL", "datasetdescription": "Ground Water Level"},
                       {"datasetcode": "ET_TEST", "datasetdescription": "Evapo Transpiration"},
                       {"datasetcode": "PET_TEST", "datasetdescription": "Potential Evapotranspiration"}]), 200
        if path == "/masterState/StateList":
            return ok([{"statecode": "22", "state": "Tamil Nadu", "datasetcode": payload["datasetcode"]}]), 200
        if path == "/masterDistrict/getDistrictbyState":
            return ok([{"district_id": i, "districtname": n, "statecode": "22", "datasetcode": "ET_TEST"}
                       for i, n in ((10, "Chennai"), (11, "Karur"), (12, "Nodata"))]), 200
        if path == "/masterAgency/AgencyListInAnyCase":
            if payload["district_id"] == "12":
                return DNF, 200
            return ok([{"rownum": 1, "agencyid": 99, "agencyname": "NRSC VIC MODEL",
                        "district_id": int(payload["district_id"]), "datasetcode": "ET_TEST"}]), 200
        if path == "/Dataset/Evapo Transpiration":
            s, e = q["startdate"], q["enddate"]
            if (s, e) in self.fail_windows:
                return {"error": "unavailable"}, 503
            if (s, e) in self.flip_empty:
                self.flip_empty.discard((s, e))
                return NO_DATA, 200
            d0, d1 = date.fromisoformat(s), date.fromisoformat(e)
            if not self.year_ok and (d1 - d0).days + 1 > 31:
                return DNF, 200
            if q["districtName"] not in ("Chennai", "Karur") or q["agencyName"] != "NRSC VIC MODEL" or q["page"] != "0":
                return DNF, 200
            rows, d = [], max(d0, FIRST)
            while d <= min(d1 + timedelta(days=1), LAST):            # the source also returns end+1
                v = value(q["districtName"], d)
                if not self.cal_ok and q["districtName"] == "Chennai":
                    v = 9.99
                rows.append({"stateName": "Tamil Nadu", "stateCode": "TN", "districtName": q["districtName"],
                             "date": d.isoformat(), "dataValue": v})
                d += timedelta(days=1)
            return (ok(rows), 200) if rows else (DNF, 200)
        return {"status": 404}, 404

    def data_requests(self):
        return [x for x in self.log if x["path"] == "/Dataset/Evapo Transpiration"]


class Sandbox:
    def __init__(self, end: str = "2021-12-31") -> None:
        self.root = Path(tempfile.mkdtemp(prefix="et_test_"))
        raw = json.loads((ROOT / "config" / "et.json").read_text(encoding="utf-8"))
        raw["network"]["requests_per_second"] = 2
        raw["storage"]["min_free_gib"] = 0.001
        raw["predecessor_guard"] = {"groundwater_progress_files": ["gw.json"], "groundwater_lock_files": [],
                                    "rainfall_progress_file": "rf.json", "rainfall_lock_file": "rf.lock",
                                    "rainfall_finished_status": "FINISHED"}
        self.cfg = EtConfig(root=self.root, raw=raw)
        self.write_queue(end)

    def write_queue(self, end: str):
        (self.root / "queue.json").write_text(json.dumps({
            "states": ["Tamil Nadu", "Odisha"], "start": "2020-01-01", "end": end,
            "live_collection_approval": {"approved": True}}), encoding="utf-8")
        self.queue = load_queue(self.root / "queue.json", root=self.root, today=date(2026, 12, 3))
        return self.queue

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)
