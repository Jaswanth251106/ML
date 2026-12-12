"""Paced download of IMD 0.25-degree yearly gridded rainfall binaries (Level 7B, operator-approved 2026-12-11).

Only the hosts in the collection plan are contacted. Each year is written to <file>.part, validated (exact byte size
for 365/366 daily 135x129 float32 grids, value sanity), hashed, then renamed. A final file that already exists is
never overwritten: it is re-hashed and recorded. Every attempt is appended to download_manifest.jsonl.

    .venv\\Scripts\\python.exe -m level7b_more_data.imd_download --years 2018-2026
"""
from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "config" / "level7b_imd_collection_plan.json"
NLON, NLAT = 135, 129
LON0, LAT0, STEP = 66.5, 6.5, 0.25
MISSING = -999.0
SOURCE_ID = "IMD_RF25_GRIDDED"


def expected_bytes(year: int) -> int:
    return NLON * NLAT * 4 * (366 if calendar.isleap(year) else 365)


def file_name(year: int) -> str:
    return f"ind{year}_rfp25.grd"


def read_grid(path: Path, year: int) -> np.ndarray:
    """(days, lat, lon) float32; lat index 0 = 6.5N, lon index 0 = 66.5E (IMD record order: lon fastest, S to N)."""
    a = np.fromfile(path, dtype="<f4")
    nd = 366 if calendar.isleap(year) else 365
    if a.size != nd * NLAT * NLON:
        raise ValueError(f"{path}: {a.size} values, expected {nd * NLAT * NLON}")
    return a.reshape(nd, NLAT, NLON)


def validate_values(path: Path, year: int) -> dict:
    g = read_grid(path, year)
    miss = g <= MISSING + 0.5
    valid = g[~miss]
    land = ~miss.all(axis=0)
    out = {"days": int(g.shape[0]), "cells_with_any_value": int(land.sum()),
           "cells_missing_every_day": int((~land).sum()),
           "cells_valid_some_days_missing_others": int((land & miss.any(axis=0)).sum()),
           "min_valid_mm": float(valid.min()) if valid.size else None,
           "max_valid_mm": float(valid.max()) if valid.size else None,
           "negative_non_missing_values": int(((g < 0) & ~miss).sum()),
           # orientation probes: interior of central India must be land, mid Arabian Sea must be missing
           "probe_23N_78E_valid": bool(land[round((23 - LAT0) / STEP), round((78 - LON0) / STEP)]),
           "probe_15N_67E_missing": bool(not land[round((15 - LAT0) / STEP), round((67 - LON0) / STEP)])}
    problems = []
    if out["negative_non_missing_values"]:
        problems.append("negative non-missing values")
    if not (out["probe_23N_78E_valid"] and out["probe_15N_67E_missing"]):
        problems.append("orientation probes failed")
    if out["max_valid_mm"] is None or out["max_valid_mm"] > 2000:
        problems.append("implausible maximum")
    out["problems"] = problems
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _append(manifest: Path, rec: dict) -> None:
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch_year(plan: dict, year: int, dest: Path, timeout: int = 300) -> dict:
    url = "https://www.imdpune.gov.in/cmpg/Griddata/rainfall.php"
    host = urllib.parse.urlparse(url).hostname
    if host not in plan["scope"]["allowed_hosts"]:
        raise RuntimeError(f"host {host} not in the collection plan")
    body = urllib.parse.urlencode({"rain": str(year)}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "User-Agent": "research-data-client/1.0", "Referer": plan["source"]["page"],
        "Content-Type": "application/x-www-form-urlencoded"})
    part = dest.with_name(dest.name + ".part")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        final_host = urllib.parse.urlparse(r.geturl()).hostname
        if final_host not in plan["scope"]["allowed_hosts"]:
            raise RuntimeError(f"redirected to {final_host}, outside the plan")
        info = {"http_status": r.status, "content_type": r.headers.get("Content-Type", ""),
                "content_disposition": r.headers.get("Content-Disposition", ""), "final_url": r.geturl()}
        with open(part, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
    info["seconds"] = round(time.time() - t0, 1)
    info["bytes"] = part.stat().st_size
    return info | {"part": str(part)}


def run(years: list[int], pace: float | None = None) -> int:
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    raw = ROOT / plan["archive"]["raw_dir"]
    manifest = ROOT / plan["archive"]["manifest"]
    raw.mkdir(parents=True, exist_ok=True)
    pace = pace if pace is not None else plan["pacing"]["min_seconds_between_requests"]
    offered = set(plan["scope"]["years_offered_by_source_on_2026-12-11"])
    last = 0.0
    failures = 0
    for y in years:
        if y not in plan["scope"]["years_authorized"]:
            raise RuntimeError(f"{y} outside the authorized years")
        dest = raw / file_name(y)
        base = {"source_id": SOURCE_ID, "year": y, "file": f"{plan['archive']['raw_dir']}/{dest.name}",
                "job_id": plan["job_id"]}
        if dest.exists():
            _append(manifest, base | {"event": "EXISTS_NOT_OVERWRITTEN", "at": _now(), "sha256": sha256(dest),
                                      "bytes": dest.stat().st_size})
            print(f"{y}: exists, not overwritten")
            continue
        if y not in offered:
            _append(manifest, base | {"event": "NOT_OFFERED_BY_SOURCE", "at": _now(),
                                      "note": "year absent from the source's download form on 2026-12-11"})
            print(f"{y}: not offered by the source; no request sent")
            continue
        for attempt in range(1, plan["pacing"]["max_attempts_per_year"] + 1):
            wait = pace - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            last = time.time()
            rec = base | {"attempt": attempt, "requested_at": _now()}
            try:
                info = fetch_year(plan, y, dest)
            except Exception as e:                          # noqa: BLE001 - recorded and retried once
                _append(manifest, rec | {"event": "REQUEST_FAILED", "error": f"{type(e).__name__}: {e}"})
                print(f"{y}: attempt {attempt} failed: {e}")
                continue
            part = Path(info.pop("part"))
            rec |= info
            if info["bytes"] != expected_bytes(y):
                bad = part.with_name(part.name.replace(".part", f".rejected_attempt{attempt}"))
                os.replace(part, bad)
                _append(manifest, rec | {"event": "REJECTED_SIZE", "expected_bytes": expected_bytes(y),
                                         "kept_as": str(bad.relative_to(ROOT)).replace("\\", "/"),
                                         "sha256": sha256(bad)})
                print(f"{y}: wrong size {info['bytes']} (expected {expected_bytes(y)})")
                continue
            v = validate_values(part, y)
            if v["problems"]:
                bad = part.with_name(part.name.replace(".part", f".rejected_attempt{attempt}"))
                os.replace(part, bad)
                _append(manifest, rec | {"event": "REJECTED_VALUES", "validation": v, "sha256": sha256(bad)})
                print(f"{y}: rejected: {v['problems']}")
                continue
            h = sha256(part)
            if dest.exists():                                   # never overwrite, even if it appeared meanwhile
                raise RuntimeError(f"{dest} appeared during download; refusing to overwrite")
            os.replace(part, dest)
            _append(manifest, rec | {"event": "ARCHIVED", "sha256": h, "validation": v, "archived_at": _now()})
            print(f"{y}: archived {info['bytes']:,} bytes sha256 {h[:16]}... in {info['seconds']} s")
            break
        else:
            failures += 1
    return 1 if failures else 0


def parse_years(s: str) -> list[int]:
    if "-" in s:
        a, b = s.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in s.split(",")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--years", default="2018-2026")
    ap.add_argument("--pace", type=float, default=None)
    a = ap.parse_args(argv)
    return run(parse_years(a.years))


if __name__ == "__main__":
    sys.exit(main())
