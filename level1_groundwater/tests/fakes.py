"""Offline test doubles: a scripted fake India-WRIS server and temporary-workspace helpers.

All synthetic records are generated in memory for tests; they are fixtures, not data.
"""
from __future__ import annotations

import json
import random
import tempfile
import urllib.parse
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from level1_groundwater.src.config import PROJECT_ROOT, load_config
from level1_groundwater.src.transport import RawResponse, Request

NO_DATA = {"statusCode": 500, "message": "No data found for the given criteria.", "data": []}


def rec(code: str, when: str, value, district="COIMBATORE", state="Tamil Nadu", agency="CGWB", mode="Telemetric",
        dtype="GGZ", name=None, lat=11.0, lon=77.0, unit="m") -> dict:
    return {"stationCode": code, "stationName": name or code, "stationType": "Ground Water", "latitude": lat,
            "longitude": lon, "agencyName": agency, "state": state, "district": district, "tehsil": "-",
            "dataAcquisitionMode": mode, "datatypeCode": dtype, "description": "GPRS-Water Level",
            "dataValue": value, "dataTime": when, "unit": unit}


def series(n: int, start: date, stations: int = 3, per_day: int = 4, **kw) -> list[dict]:
    """n records spread over consecutive days, ``per_day`` readings per station-day."""
    out = []
    t = datetime(start.year, start.month, start.day)
    step = timedelta(hours=24 // per_day)
    i = 0
    while len(out) < n:
        for s in range(stations):
            if len(out) >= n:
                break
            out.append(rec(f"ST{s:03d}", (t + step * (i // stations)).strftime("%Y-%m-%dT%H:%M:%S"),
                           round(-1.0 - s - (i % 7) / 10, 3), **kw))
            i += 1
    return out


class FakeWris:
    """Serves data and master endpoints from in-memory fixtures, with scriptable faults."""

    def __init__(self, data: dict | None = None, masters: dict | None = None, unstable: bool = False,
                 repeat_page: int | None = None) -> None:
        self.data = data or {}
        self.masters = masters or {}
        self.unstable = unstable
        self.repeat_page = repeat_page
        self.script: deque = deque()   # each item: RawResponse | dict(body) | callable(req) | None (=normal)
        self.calls: list[Request] = []
        self.clock: "FakeClock | None" = None
        self.sent_at: list[datetime] = []   # fake-clock time of every request (when a clock is attached)

    def push(self, *items) -> None:
        self.script.extend(items)

    @staticmethod
    def ok(body: dict, status: int = 200, headers=None) -> RawResponse:
        return RawResponse(status, list((headers or {"Content-Type": "application/json"}).items()),
                           json.dumps(body).encode(), 5, final_url="https://indiawris.gov.in/x")

    def __call__(self, req: Request) -> RawResponse:
        self.calls.append(req)
        if self.clock is not None:
            self.sent_at.append(self.clock.utcnow())
        if self.script:
            item = self.script.popleft()
            if isinstance(item, RawResponse):
                return item
            if isinstance(item, dict):
                return self.ok(item)
            if callable(item):
                return item(req)
        path = urllib.parse.unquote(urllib.parse.urlsplit(req.url).path)
        if path.endswith("/Ground Water Level"):
            return self._data(req)
        for key, body in self.masters.items():
            if path.endswith(key):
                return self.ok(body(req) if callable(body) else body)
        return self.ok({"statusCode": 404, "message": "unknown", "data": None}, status=404)

    def _data(self, req: Request) -> RawResponse:
        q = req.query
        if any(len(q.get(k, "")) != 10 for k in ("startdate", "enddate")):
            return RawResponse(500, [], b"Text could not be parsed, unparsed text found at index 10", 3)
        key = (q["stateName"].upper(), q["districtName"].upper(), q["agencyName"].upper())
        rows = [r for r in self.data.get(key, []) if q["startdate"] <= r["dataTime"][:10] <= q["enddate"]]
        page, size = int(q["page"]), int(q["size"])
        if self.unstable:
            random.Random(page).shuffle(rows)     # a different order on every page request
        if self.repeat_page is not None and page == self.repeat_page:
            page = page - 1
        chunk = rows[page * size:(page + 1) * size]
        if not chunk:
            return self.ok(NO_DATA)
        return self.ok({"statusCode": 200, "message": "Data fetched successfully", "data": chunk})


def data_calls(fake: FakeWris) -> list[Request]:
    return [c for c in fake.calls if "Ground%20Water%20Level" in c.url]


class Workspace:
    """A temporary config whose profiles point into a folder under logs/ (inside the project)."""

    def __init__(self, testcase, budget: int = 30, overrides: dict | None = None) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="m2test_", dir=PROJECT_ROOT / "logs")
        testcase.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        raw = json.loads((PROJECT_ROOT / "config/groundwater.json").read_text(encoding="utf-8"))
        rel = self.dir.relative_to(PROJECT_ROOT).as_posix()
        for name, prof in raw["profiles"].items():
            prof["checkpoint_path"] = f"{rel}/{name}/cp.sqlite"
            prof["raw_dir"] = f"{rel}/{name}/raw"
            prof["processed_dir"] = f"{rel}/{name}/processed"
            prof["audit_dir"] = f"{rel}/{name}/audit"
        raw["profiles"]["sample"]["request_budget"] = budget
        raw["log_dir"] = f"{rel}/logs"
        raw["network"]["backoff_base_sec"] = 0.01
        for section, values in (overrides or {}).items():
            raw[section].update(values)
        self.config_path = self.dir / "groundwater.json"
        self.config_path.write_text(json.dumps(raw), encoding="utf-8")
        self.cfg = load_config(self.config_path)
        self.project_cfg = self.dir / "project.json"
        self.set_m3("NOT STARTED")

    def set_m3(self, status: str) -> None:
        self.project_cfg.write_text(json.dumps({"milestones": [{"id": "M3", "status": status}]}), encoding="utf-8")


def no_sleep(_s: float) -> None:
    return None


class FakeClock:
    """Deterministic UTC + monotonic clock; ``sleep`` advances both instead of waiting."""

    START = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or self.START
        self.mono = 1000.0
        self.slept: list[float] = []

    def utcnow(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.mono

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.mono += seconds

    def set(self, when: datetime) -> None:
        self.mono += (when - self.now).total_seconds()
        self.now = when
