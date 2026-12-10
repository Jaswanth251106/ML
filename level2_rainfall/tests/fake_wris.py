"""In-process fake of the India-WRIS rainfall endpoints for offline tests (never touches the network).

The dataset code ``RF_TEST`` is a test fixture, not a claim about the real source.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import urllib.parse
from datetime import date, datetime, timedelta
from pathlib import Path

from level2_rainfall.src.rainfall_client import RawResponse
from level2_rainfall.src.rainfall_config import ROOT, RainfallConfig, load_queue

NO_DATA = {"statusCode": 500, "message": "No data found for the given criteria.", "data": []}


def ok(rows):
    return {"statusCode": 200, "message": "Data fetched successfully", "data": rows}


def record(i: int, when: datetime) -> dict:
    return {"stationCode": "014-srdcbe", "stationName": "NALLAMARANPATTY", "stationType": "Surface Water",
            "latitude": 10.8808, "longitude": 77.9847, "agencyName": "CWC", "state": "Tamil Nadu",
            "district": "Karur", "majorBasin": "Cauvery", "tributary": "Amaravathi",
            "dataAcquisitionMode": "Telemetric", "stationStatus": "Active", "tehsil": "ARAVAKURICHI",
            "datatypeCode": "MPM", "description": "INSAT-Rainfall by Telemetry",
            "dataValue": None if i % 97 == 0 else float(i % 13) / 2, "dataTime": when.strftime("%Y-%m-%dT%H:%M:%S"),
            "unit": "mm", "block": None, "village": None, "wellType": None, "wellDepth": None, "wellAquiferType": None}


class FakeWris:
    """Tamil Nadu: Karur (id 1) and KARUR (id 3, same request identity) with CWC; Emptyville (id 2) no agency.
    Odisha is absent from the rainfall state list. Karur/CWC has ``n_records`` hourly rows from 2021-01-01."""

    def __init__(self, n_records: int = 2500) -> None:
        start = datetime(2021, 1, 1)
        self.records = [record(i, start + timedelta(hours=i)) for i in range(n_records)]
        self.log: list[dict] = []
        self.fail_windows: set[tuple[str, str]] = set()     # (start, end) answered with HTTP 503
        self.unstable_if_span_over_days: int | None = None  # page>=1 repeats page 0 for long windows
        self.raise_after: int | None = None                 # raise KeyboardInterrupt on this request number

    def __call__(self, method, url, body, headers) -> RawResponse:
        parts = urllib.parse.urlsplit(url)
        path = urllib.parse.unquote(parts.path)
        q = dict(urllib.parse.parse_qsl(parts.query))
        payload = json.loads(body) if body else None
        self.log.append({"path": path, "query": q, "payload": payload})
        if self.raise_after is not None and len(self.log) == self.raise_after:
            raise KeyboardInterrupt
        doc, status = self.route(path, q, payload)
        return RawResponse(status, [("Content-Type", "application/json")], json.dumps(doc).encode("utf-8"), 5)

    def route(self, path, q, payload):
        if path == "/DataSet/DataSetList":
            return ok([{"datasetcode": "GWATERLVL", "datasetdescription": "Ground Water Level"},
                       {"datasetcode": "RF_TEST", "datasetdescription": "RainFall"},
                       {"datasetcode": "SNOW", "datasetdescription": "SnowFall"}]), 200
        if path == "/masterState/StateList":
            return ok([{"statecode": "22", "state": "Tamil Nadu", "datasetcode": payload["datasetcode"]}]), 200
        if path == "/masterDistrict/getDistrictbyState":
            return ok([{"district_id": 1, "districtname": "Karur", "statecode": "22", "datasetcode": "RF_TEST"},
                       {"district_id": 2, "districtname": "Emptyville", "statecode": "22", "datasetcode": "RF_TEST"},
                       {"district_id": 3, "districtname": "KARUR", "statecode": "22", "datasetcode": "RF_TEST"}]), 200
        if path == "/masterAgency/AgencyListInAnyCase":
            if payload["district_id"] == "2":
                return NO_DATA, 200
            return ok([{"rownum": 1, "agencyid": 7, "agencyname": "CWC", "district_id": int(payload["district_id"]),
                        "datasetcode": "RF_TEST"}]), 200
        if path == "/Dataset/RainFall":
            s, e = q["startdate"], q["enddate"]
            if (s, e) in self.fail_windows:
                return {"error": "unavailable"}, 503
            if q["districtName"].casefold() != "karur" or q["agencyName"] != "CWC":
                return NO_DATA, 200
            rows = [r for r in self.records if s <= r["dataTime"][:10] <= e]
            page, size = int(q["page"]), int(q["size"])
            span = (date.fromisoformat(e) - date.fromisoformat(s)).days
            if self.unstable_if_span_over_days is not None and span > self.unstable_if_span_over_days and page >= 1:
                page = 0
            chunk = rows[page * size:(page + 1) * size]
            return (ok(chunk), 200) if chunk else (NO_DATA, 200)
        return {"status": 404}, 404

    def data_requests(self):
        return [x for x in self.log if x["path"] == "/Dataset/RainFall"]


class Sandbox:
    """A temporary project root with the real rainfall config and a small two-state queue."""

    def __init__(self, end: str = "2021-12-31", **collection_overrides) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="rf_test_"))
        raw = json.loads((ROOT / "config" / "rainfall.json").read_text(encoding="utf-8"))
        raw["collection"].update(collection_overrides)
        raw["network"]["requests_per_second"] = 2
        raw["storage"]["min_free_gib"] = 0.001
        raw["groundwater_guard"] = {"progress_files": ["gw_progress.json"], "lock_files": []}
        self.cfg = RainfallConfig(root=self.root, raw=raw)
        self.write_queue(end)

    def write_queue(self, end: str):
        (self.root / "queue.json").write_text(json.dumps({
            "states": ["Tamil Nadu", "Odisha"], "start": "2020-01-01", "end": end,
            "live_collection_approval": {"approved": True}}), encoding="utf-8")
        self.queue = load_queue(self.root / "queue.json", root=self.root, today=date(2026, 12, 3))
        return self.queue

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)
