"""Fixtures: a temporary project root, fake CKAN packages, a fake NWDP file server and small CSV builders."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from level_nwdp_bulk import catalogue, checkpoint as ck, download as dlm
from level_nwdp_bulk.settings import DEFAULT_CONFIG, Settings

BASE_CFG = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
HOST = "https://nwdp.nwic.gov.in"

NWDP_GW_HEADER = ["SlNo", "Station", "Agency", "State LGD Code", "State", "District LGD Code", "District", "Tehsil",
                  "Block", "Village", "River", "Basin", "Tributary", "Subtributary", "SubSubtributary", "Local River",
                  "Latitude", "Longitude", "RL_MSL", "Data Acquisition Time"]
NWDP_RAIN_HEADER = [h for h in NWDP_GW_HEADER if h != "RL_MSL"]


class TempProject:
    """A throw-away project root with the NWDP config paths and small geography references."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory(prefix="nwdp_test_")
        self.root = Path(self.dir.name)
        raw = copy.deepcopy(BASE_CFG)
        raw["paths"]["state_boundaries"] = "ref/states.geojson"
        raw["paths"]["lgd_districts"] = "ref/lgd_districts.csv"
        raw["download"]["chunk_bytes"] = 64
        raw["download"]["pause_between_files_seconds"] = 0
        self.cfg = Settings(raw, self.root / "cfg.json", "0" * 64, self.root)
        ref = self.root / "ref"
        ref.mkdir()
        # Odisha as a square (lon 84-86, lat 19-21), Tamil Nadu as another square (lon 77-79, lat 9-11)
        feats = [{"type": "Feature", "properties": {"aquaviz_state": s},
                  "geometry": {"type": "MultiPolygon", "coordinates": [[[[x0, y0], [x1, y0], [x1, y1], [x0, y1],
                                                                          [x0, y0]]]]}}
                 for s, (x0, y0, x1, y1) in {"Odisha": (84, 19, 86, 21), "Tamil Nadu": (77, 9, 79, 11)}.items()]
        (ref / "states.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}),
                                            encoding="utf-8")
        (ref / "lgd_districts.csv").write_text(
            "state,lgd_state_code,lgd_district_code,district_name,alternate_official_names\n"
            "Odisha,21,345,Khordha,Khurda\nOdisha,21,346,Puri,\nTamil Nadu,33,569,Coimbatore,\n", encoding="utf-8")

    def path(self, rel: str) -> Path:
        return self.root / rel

    def files(self) -> dict[str, str]:
        out = {}
        for p in self.root.rglob("*"):
            if p.is_file():
                out[p.relative_to(self.root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out

    def close(self):
        # raw evidence is made read-only; make it writable again so the temp dir can be removed
        for p in self.root.rglob("*"):
            try:
                p.chmod(0o666 if p.is_file() else 0o777)
            except OSError:
                pass
        shutil.rmtree(self.root, ignore_errors=True)
        try:
            self.dir.cleanup()
        except OSError:
            pass


def package(name: str, title: str, resources: list[dict], **extras) -> dict:
    return {"name": name, "title": title, "organization": {"title": "Central Water Commission"},
            "license_title": "Other (Open)", "author": "CWC",
            "extras": [{"key": k.replace("_", " "), "value": v} for k, v in extras.items()], "resources": resources}


def resource(rid: str, name: str, body: bytes, md5: bool = True, url: str | None = None) -> dict:
    return {"id": rid, "name": name, "url": url or f"{HOST}/dataset/p/resource/{rid}/download/{rid}.csv",
            "format": "CSV", "size": len(body), "hash": hashlib.md5(body).hexdigest() if md5 else "",
            "last_modified": "2026-11-01T00:00:00"}


def csv_bytes(header: list[str], rows: list[list], encoding: str = "utf-8") -> bytes:
    import csv as _csv
    buf = io.StringIO()
    w = _csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue().encode(encoding)


def gw_row(i, station, state, district, lat, lon, when, value, agency="CGWB", dlgd="345"):
    return [i, station, agency, "21", state, dlgd, district, "T", "B", "V", "", "Mahanadi", "", "", "", "", lat, lon,
            "100", when, value]


def rain_row(i, station, state, district, lat, lon, when, value, agency="CWC", dlgd="345"):
    return [i, station, agency, "21", state, dlgd, district, "T", "B", "V", "", "Mahanadi", "", "", "", "", lat, lon,
            when, value]


class Stream:
    def __init__(self, data: bytes, fail_after: int | None = None):
        self.b, self.fail_after, self.n = io.BytesIO(data), fail_after, 0

    def read(self, k: int) -> bytes:
        if self.fail_after is not None:
            if self.n >= self.fail_after:
                raise ConnectionResetError("connection dropped (test)")
            k = min(k, self.fail_after - self.n)
        x = self.b.read(k)
        self.n += len(x)
        return x

    def close(self):
        pass


class FakeServer:
    """Serves bytes per URL with ETag and Range support; scripted failures per URL."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.etags: dict[str, str] = {}
        self.script: dict[str, list] = {}           # url -> list of ("status", n) / ("drop", n_bytes) / ("html",)
        self.calls: list[tuple[str, dict]] = []

    def add(self, url: str, data: bytes, etag: str | None = None):
        self.files[url] = data
        self.etags[url] = etag or '"' + hashlib.md5(data).hexdigest()[:10] + '"'

    def __call__(self, url: str, headers: dict) -> dlm.Response:
        dlm.check_url(url, ["nwdp.nwic.gov.in"])
        self.calls.append((url, dict(headers)))
        data, etag = self.files[url], self.etags[url]
        act = self.script.get(url, [])
        step = act.pop(0) if act else None
        if step and step[0] == "status":
            return dlm.Response(step[1], {}, Stream(b""))
        if step and step[0] == "html":
            html = b"<!DOCTYPE html><html><head><title>Login</title></head><body>x</body></html>"
            return dlm.Response(200, {"content-length": str(len(html)), "etag": etag}, Stream(html))
        fail_after = step[1] if step and step[0] == "drop" else None
        rng = headers.get("Range")
        if rng and headers.get("If-Range") == etag:
            start = int(rng.split("=")[1].rstrip("-"))
            body = data[start:]
            return dlm.Response(206, {"content-range": f"bytes {start}-{len(data) - 1}/{len(data)}",
                                      "content-length": str(len(body)), "etag": etag}, Stream(body, fail_after))
        return dlm.Response(200, {"content-length": str(len(data)), "etag": etag}, Stream(data, fail_after))


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, seconds: float):
        self.t += timedelta(seconds=seconds)


class DU:
    def __init__(self, free: int):
        self.free, self.total, self.used = free, free * 2, free


def load_catalogue(tp: TempProject, packages: list[dict]) -> ck.NwdpCheckpoint:
    cp = ck.NwdpCheckpoint(tp.cfg.p("checkpoint"))
    blob = json.dumps(packages).encode()
    catalogue.store_snapshot(cp, tp.cfg, packages, blob, f"{HOST}/api/3/action/package_search")
    return cp


def make_downloader(tp, cp, server, clock=None, free=10 ** 12, ram=4000):
    return dlm.Downloader(tp.cfg, cp, server, sleep=lambda s: None, now=clock or Clock(),
                          disk_usage=lambda p: DU(free), free_ram=lambda: ram, progress=lambda m: None)


def wris_gw_page(tp: TempProject, window: str, state: str, start: str, end: str, records: list[dict]) -> Path:
    base = tp.path("data/raw/groundwater/collection")
    rel = f"responses/data/{window}/20261203T000000_{window}.body"
    body = base / rel
    body.parent.mkdir(parents=True, exist_ok=True)
    body.write_text(json.dumps({"statusCode": 200, "data": records}), encoding="utf-8")
    meta = {"archive_format": "aquaviz-gw-raw-2", "http_status": 200, "kind": "data", "body_file": rel,
            "window_id": window, "request": {"query": {"stateName": state, "startdate": start, "enddate": end}}}
    body.with_name(body.name[:-5] + ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return body


def wris_checkpoints(tp: TempProject) -> None:
    d = tp.path("data/checkpoints")
    d.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(d / "groundwater.sqlite")
    c.execute("CREATE TABLE windows (window_id TEXT, state_name TEXT, status TEXT)")
    c.executemany("INSERT INTO windows VALUES (?,?,?)", [("w1", "Odisha", "VERIFIED_COMPLETE"),
                                                          ("w2", "Odisha", "PENDING")])
    c.commit()
    c.close()
    c = sqlite3.connect(d / "rainfall.sqlite")
    c.execute("CREATE TABLE units (unit_id TEXT, state_name TEXT)")
    c.execute("CREATE TABLE windows (window_id TEXT, unit_id TEXT, status TEXT)")
    c.execute("INSERT INTO units VALUES ('u1','Odisha')")
    c.execute("INSERT INTO windows VALUES ('r1','u1','PENDING')")
    c.commit()
    c.close()
