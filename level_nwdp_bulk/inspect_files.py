"""Inspection of a downloaded NWDP file: encoding, CSV header, schema family, column roles, unit, date format.

Nothing is guessed silently. A column role is assigned only from an exact (normalized) header name; the unit
comes from the value header (e.g. "(meter)", "(mm)") or else from the package's declared ``Unit``, and the
source of the unit is recorded. An unrecognized layout is reported as UNKNOWN_SCHEMA and is not normalized.
"""
from __future__ import annotations

import codecs
import csv
import io
import re
from datetime import datetime
from pathlib import Path

ROLES = {
    "station_id": ["station code", "well no", "station id", "stationcode"],
    "station_name": ["station name", "station", "location name"],
    "agency": ["agency"],
    "state": ["state", "state name"],
    "state_lgd": ["state lgd code"],
    "district": ["district", "district name"],
    "district_lgd": ["district lgd code"],
    "tehsil": ["tehsil", "tahsil / taluk", "tahsil/taluk", "taluk"],
    "block": ["block", "block / mandal", "block/mandal"],
    "village": ["village"],
    "basin": ["basin"],
    "river": ["river"],
    "latitude": ["latitude", "lat"],
    "longitude": ["longitude", "long", "lon"],
    "elevation_msl": ["rl_msl", "rl msl"],
    "measuring_point_height": ["ht of ms pt"],
    "well_type": ["well type"],
    "well_depth": ["depth of well"],
    "observed_at": ["data acquisition time", "date", "datetime", "date time", "monitoring date"],
}
VALUE_PATTERNS = [re.compile(p) for p in (r"groundwater level", r"ground water level", r"^water level", r"rainfall",
                                          r"^daily actual$", r"well water level", r"^gwl", r"^level")]
DATE_FORMATS = ["%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]
UNIT_IN_HEADER = re.compile(r"\((meter|metre|m|mm|millimet(?:er|re)s?|cm|feet|ft)\)", re.I)
UNIT_MAP = {"meter": "m", "metre": "m", "m": "m", "mm": "mm", "millimeter": "mm", "millimetre": "mm",
            "millimeters": "mm", "millimetres": "mm", "cm": "cm", "feet": "ft", "ft": "ft"}


def hnorm(h: str) -> str:
    return re.sub(r"\s+", " ", (h or "").replace("﻿", "")).strip().lower()


def detect_encoding(path: Path, encodings: list[str], probe_bytes: int = 64 * 1024 * 1024) -> str:
    """The first encoding that decodes the whole file (streamed); 'latin-1' always succeeds and is last."""
    for enc in list(encodings) + ["latin-1"]:
        dec = codecs.getincrementaldecoder(enc)(errors="strict")
        try:
            with open(path, "rb") as fh:
                while True:
                    b = fh.read(probe_bytes if probe_bytes < (1 << 20) else (1 << 20))
                    if not b:
                        dec.decode(b"", final=True)
                        break
                    dec.decode(b)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def read_header(path: Path, encoding: str) -> list[str]:
    with open(path, "r", encoding=encoding, newline="") as fh:
        return next(csv.reader(fh), [])


def parse_date(s: str, fmt: str) -> datetime | None:
    try:
        return datetime.strptime(s.strip(), fmt)
    except (ValueError, AttributeError):
        return None


def detect_date_format(samples: list[str], min_share: float = 0.98) -> str | None:
    """The format parsing the most non-empty samples (ties: the first listed; DD-MM is the NWDP convention seen),
    provided it parses at least ``min_share`` of them. Rows it cannot parse are quarantined later."""
    vals = [s.strip() for s in samples if s and s.strip()]
    if not vals:
        return None
    best, best_n = None, 0
    for fmt in DATE_FORMATS:
        n = sum(1 for v in vals if parse_date(v, fmt))
        if n > best_n:
            best, best_n = fmt, n
    return best if best_n >= min_share * len(vals) else None


def inspect(path: Path, encodings: list[str], declared_unit: str | None, dataset_kind: str,
            package_name: str) -> dict:
    enc = detect_encoding(path, encodings)
    header = read_header(path, enc)
    norm = [hnorm(h) for h in header]
    roles: dict[str, int] = {}
    for role, names in ROLES.items():
        for n in names:
            if n in norm and norm.index(n) not in roles.values():
                roles[role] = norm.index(n)
                break
    if "station_id" not in roles and "station_name" in roles:
        roles["station_id"] = roles["station_name"]          # recorded: the id is the station name
    out = {"encoding": enc, "header": header, "roles": {}, "schema_family": "UNKNOWN_SCHEMA", "findings": []}
    imd = {"daily actual", "daily normal"} <= set(norm) and "date" in norm
    value_idx, normal_idx = None, None
    if imd:
        value_idx, normal_idx = norm.index("daily actual"), norm.index("daily normal")
        family = "IMD_DISTRICT_DAILY" if "district" in norm else "IMD_STATE_DAILY"
    else:
        used = set(roles.values())
        cand = [i for i, h in enumerate(norm) if i not in used and any(p.search(h) for p in VALUE_PATTERNS)]
        if len(cand) == 1:
            value_idx = cand[0]
        elif len(cand) > 1:
            out["findings"].append(f"several value columns {[header[i] for i in cand]}: not normalized")
        family = "NWDP_STATION" if {"state lgd code", "data acquisition time"} <= set(norm) else "STATION_OTHER"
    if value_idx is None or "observed_at" not in roles:
        out["findings"].append("no unambiguous date and value column")
        return out
    out["schema_family"] = family
    out["roles"] = {k: v for k, v in roles.items()}
    out["value_index"], out["value_header"] = value_idx, header[value_idx]
    if normal_idx is not None:
        out["normal_index"], out["normal_header"] = normal_idx, header[normal_idx]
    m = UNIT_IN_HEADER.search(header[value_idx])
    if m:
        out["unit"], out["unit_source"] = UNIT_MAP[m.group(1).lower()], "value_header"
    elif declared_unit:
        out["unit"], out["unit_source"] = declared_unit.strip(), "package_metadata"
    else:
        out["unit"], out["unit_source"] = "UNKNOWN", "none"
    if dataset_kind == "rainfall" and out["unit"] not in ("mm", "UNKNOWN"):
        out["findings"].append(f"rainfall unit {out['unit']!r} is not mm: kept as stated, not converted")
    if dataset_kind == "groundwater" and out["unit"] not in ("m", "UNKNOWN"):
        out["findings"].append(f"groundwater unit {out['unit']!r} is not m: kept as stated, not converted")
    # date format from the first 2,000 data rows
    samples, data_rows = [], 0
    with open(path, "r", encoding=enc, newline="") as fh:
        rd = csv.reader(fh)
        next(rd, None)
        for i, row in enumerate(rd):
            if i >= 2000:
                break
            if any(c.strip() for c in row):
                data_rows += 1
            if len(row) == len(header):
                samples.append(row[roles["observed_at"]])
    if data_rows == 0:
        out["findings"].append("the file has a header and no data rows")
        out["schema_family"] = "HEADER_ONLY_NO_ROWS"
        out["date_format"] = None
        return out
    out["date_format"] = detect_date_format(samples)
    if out["date_format"] is None:
        out["findings"].append("date format not recognized in the first 2,000 rows")
        out["schema_family"] = "UNKNOWN_SCHEMA"
    return out


def text_stream(path: Path, encoding: str) -> io.TextIOWrapper:
    return open(path, "r", encoding=encoding, newline="")
