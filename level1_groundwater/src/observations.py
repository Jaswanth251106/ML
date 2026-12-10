"""Observation normalisation, identity and quality flags (derived data only; raw stays untouched).

- Numbers are parsed with ``Decimal`` so the source's decimal text is preserved exactly.
- Identity key (DATA_POLICY §5): agency, station code, acquisition mode, datatype code, dataTime.
  Station names are never used as identity.
- M2 correction (Codex defect 9):
  - Fingerprints and keys are **type-aware**: JSON null, "" and the text "null" are different
    values, and so are 5 and "5".
  - A record without an official station code has no physical-station identity. It is
    ``UNRESOLVED_NO_STATION_CODE``: its key is the type-aware fingerprint of the whole source
    record, so it is never merged with another observation because a name (or a name with
    missing coordinates) matches. Only byte-for-byte identical source records collapse, as exact
    duplicates.
  - Unresolved identities are counted and listed separately, never as verified stations.
- Quality flags only describe; no value is removed, negated, rounded or imputed.
- Manual, telemetric and unrecognised modes go to separate outputs (DATA_POLICY §4).
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

from . import PARSER_VERSION

INDIA_BBOX = (6.0, 38.5, 68.0, 98.0)  # lat_min, lat_max, lon_min, lon_max (generous)
SENTINELS = {Decimal(v) for v in ("-9999", "-999", "-99999", "9999", "999", "99999")}
MODE_DATASET = {"manual": "manual", "telemetric": "telemetric", "telemetry": "telemetric"}

COLUMNS = ["obs_key", "record_fingerprint", "identity_status", "source_station_code", "station_name", "agency",
           "acquisition_mode", "mode_dataset", "datatype_code", "description", "state", "district", "tehsil", "block",
           "village", "latitude_text", "longitude_text", "data_time_original", "data_time_parsed", "data_time_tz",
           "value_text", "value_numeric", "unit", "well_type", "well_depth_text", "well_aquifer_type",
           "station_status", "qc_flags", "source_window_id", "source_page", "source_attempt_uid",
           "source_body_sha256", "source_record_index", "parser_version"]


def parse_body_exact(body: bytes) -> Any:
    """JSON with numbers kept as Decimal (exact decimal text)."""
    return json.loads(body.decode("utf-8"), parse_float=Decimal, parse_int=Decimal)


def _text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return str(v)
    return str(v)


def _clean(v: Any) -> str:
    s = _text(v).strip()
    return "" if s in ("-", "null", "None") else s


def to_decimal(v: Any) -> tuple[Decimal | None, str]:
    """(value, status) with status finite | missing | non_numeric | non_finite."""
    if v is None:
        return None, "missing"
    if isinstance(v, bool):
        return None, "non_numeric"
    if isinstance(v, Decimal):
        d = v
    else:
        s = str(v).strip()
        if s in ("", "-", "NA", "N/A", "null", "None"):
            return None, "missing"
        try:
            d = Decimal(s)
        except InvalidOperation:
            return None, "non_numeric"
    if not d.is_finite():
        return None, "non_finite"
    return d, "finite"


def parse_time(s: str) -> tuple[str, str]:
    """(parsed ISO string or '', tz tag). Naive source times are tagged IST_ASSUMED, not converted."""
    s = s.strip()
    if not s:
        return "", "MISSING"
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return "", "INVALID"
    if dt.tzinfo is not None:
        return dt.isoformat(), "SOURCE_OFFSET"
    return dt.isoformat(timespec="seconds"), "IST_ASSUMED"


def typed(v: Any) -> Any:
    """Type-tagged canonical form of a JSON value (Decimal-parsed or plain): null, "", 5 and "5" all differ."""
    if v is None:
        return ["null"]
    if isinstance(v, bool):
        return ["bool", v]
    if isinstance(v, Decimal):
        return ["num", str(v)]
    if isinstance(v, (int, float)):
        return ["num", repr(v) if isinstance(v, float) else str(v)]
    if isinstance(v, str):
        return ["str", v]
    if isinstance(v, list):
        return ["list", [typed(x) for x in v]]
    if isinstance(v, dict):
        return ["obj", {str(k): typed(x) for k, x in v.items()}]
    return ["other", type(v).__name__, str(v)]


def canonical(v: Any) -> str:
    return json.dumps(typed(v), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(rec: dict) -> str:
    """Type-aware fingerprint of the whole source record (null and "" are different values)."""
    return hashlib.sha256(canonical(rec).encode("utf-8")).hexdigest()[:32]


def station_code(rec: dict) -> str:
    """The official station code as text, or '' when the source gives none (null, "", whitespace, "-")."""
    v = rec.get("stationCode")
    if v is None or isinstance(v, (bool, dict, list)):
        return ""
    s = _text(v).strip()
    return "" if s in ("", "-") else s


IDENTITY_STATION = "STATION_CODE"
IDENTITY_UNRESOLVED = "UNRESOLVED_NO_STATION_CODE"


def identity(rec: dict) -> tuple[str, str]:
    """(obs_key, identity_status).

    With a station code: official code + agency + acquisition mode + datatype + observation time,
    each type-aware. Without one: the record's own type-aware fingerprint, so nothing is merged on
    a name, and only identical source records share a key.
    """
    if station_code(rec):
        parts = [canonical(rec.get(k)) for k in ("agencyName", "stationCode", "dataAcquisitionMode", "datatypeCode",
                                                 "dataTime")]
        return hashlib.sha256(("S\x1f" + "\x1f".join(parts)).encode("utf-8")).hexdigest()[:32], IDENTITY_STATION
    return hashlib.sha256(("U\x1f" + canonical(rec)).encode("utf-8")).hexdigest()[:32], IDENTITY_UNRESOLVED


def quality_flags(rec: dict, window_start: str | None = None, window_end_inclusive: str | None = None) -> list[str]:
    flags = []
    val, vstat = to_decimal(rec.get("dataValue"))
    if vstat == "missing":
        flags.append("VALUE_MISSING")
    elif vstat == "non_numeric":
        flags.append("VALUE_NON_NUMERIC")
    elif vstat == "non_finite":
        flags.append("VALUE_NONFINITE")
    else:
        if val < 0:
            flags.append("VALUE_NEGATIVE")       # informational: telemetry often reports negative depth
        if val in SENTINELS:
            flags.append("POSSIBLE_SENTINEL")
    lat, ls = to_decimal(rec.get("latitude"))
    lon, os_ = to_decimal(rec.get("longitude"))
    if ls != "finite" or os_ != "finite":
        flags.append("COORD_MISSING")
    elif lat == 0 and lon == 0:
        flags.append("COORD_ZERO")
    elif not (INDIA_BBOX[0] <= lat <= INDIA_BBOX[1] and INDIA_BBOX[2] <= lon <= INDIA_BBOX[3]):
        flags.append("COORD_OUT_OF_INDIA_BBOX")
    t_raw = _text(rec.get("dataTime"))
    parsed, tz = parse_time(t_raw)
    if tz in ("MISSING", "INVALID"):
        flags.append(f"TIME_{tz}")
    elif window_start and window_end_inclusive and not (window_start <= parsed[:10] <= window_end_inclusive):
        flags.append("TIME_OUTSIDE_REQUESTED_WINDOW")
    if not station_code(rec):
        flags.append("STATION_ID_MISSING")
    if _clean(rec.get("dataAcquisitionMode")).lower() not in MODE_DATASET:
        flags.append("MODE_UNRECOGNISED")
    if not _clean(rec.get("unit")):
        flags.append("UNIT_MISSING")
    return flags


def normalise(rec: dict, *, window_id: str, page: int, attempt_uid: str, body_sha256: str, index: int,
              window_start: str | None = None, window_end_inclusive: str | None = None) -> dict:
    key, id_status = identity(rec)
    val, vstat = to_decimal(rec.get("dataValue"))
    t_raw = _text(rec.get("dataTime"))
    parsed, tz = parse_time(t_raw)
    mode = _clean(rec.get("dataAcquisitionMode"))
    return {
        "obs_key": key, "record_fingerprint": fingerprint(rec), "identity_status": id_status,
        "source_station_code": station_code(rec), "station_name": _text(rec.get("stationName")),
        "agency": _text(rec.get("agencyName")), "acquisition_mode": mode,
        "mode_dataset": MODE_DATASET.get(mode.lower(), "unclassified"),
        "datatype_code": _text(rec.get("datatypeCode")), "description": _text(rec.get("description")),
        "state": _text(rec.get("state")), "district": _text(rec.get("district")), "tehsil": _text(rec.get("tehsil")),
        "block": _text(rec.get("block")), "village": _text(rec.get("village")),
        "latitude_text": _text(rec.get("latitude")), "longitude_text": _text(rec.get("longitude")),
        "data_time_original": t_raw, "data_time_parsed": parsed, "data_time_tz": tz,
        "value_text": _text(rec.get("dataValue")), "value_numeric": str(val) if vstat == "finite" else "",
        "unit": _text(rec.get("unit")), "well_type": _text(rec.get("wellType")),
        "well_depth_text": _text(rec.get("wellDepth")), "well_aquifer_type": _text(rec.get("wellAquiferType")),
        "station_status": _text(rec.get("stationStatus")),
        "qc_flags": ";".join(quality_flags(rec, window_start, window_end_inclusive)),
        "source_window_id": window_id, "source_page": page, "source_attempt_uid": attempt_uid,
        "source_body_sha256": body_sha256, "source_record_index": index, "parser_version": PARSER_VERSION,
    }


@dataclass
class ExportStats:
    records_in: int = 0
    exact_duplicates_dropped: int = 0
    conflicting_keys: int = 0
    conflicting_rows: int = 0
    rows_out: dict = field(default_factory=Counter)
    flags: Counter = field(default_factory=Counter)
    same_name_multiple_codes: dict = field(default_factory=dict)
    identity_status: Counter = field(default_factory=Counter)
    # station descriptors (agency|name|lat|lon) seen without an official code: reported, never verified
    unresolved_station_descriptors: dict = field(default_factory=dict)


def dedupe(rows: Iterable[dict]) -> tuple[list[dict], ExportStats]:
    """Drop exact duplicates (same identity and same full record); keep and flag conflicts."""
    st = ExportStats()
    by_key: dict[str, dict[str, dict]] = defaultdict(dict)
    order: list[tuple[str, str]] = []
    for r in rows:
        st.records_in += 1
        fps = by_key[r["obs_key"]]
        if r["record_fingerprint"] in fps:
            st.exact_duplicates_dropped += 1
            continue
        fps[r["record_fingerprint"]] = r
        order.append((r["obs_key"], r["record_fingerprint"]))
    out = []
    for k, fp in order:
        r = by_key[k][fp]
        if len(by_key[k]) > 1:
            r = dict(r, qc_flags=";".join(filter(None, [r["qc_flags"], "DUPLICATE_KEY_CONFLICT"])))
        out.append(r)
    for k, fps in by_key.items():
        if len(fps) > 1:
            st.conflicting_keys += 1
            st.conflicting_rows += len(fps)
    names: dict[tuple, set] = defaultdict(set)
    for r in out:
        st.rows_out[r["mode_dataset"]] += 1
        st.identity_status[r["identity_status"]] += 1
        for f in filter(None, r["qc_flags"].split(";")):
            st.flags[f] += 1
        if r["source_station_code"]:
            names[(r["agency"], r["station_name"].strip().upper())].add(r["source_station_code"])
        else:
            d = f"{r['agency']}|{r['station_name']}|{r['latitude_text']}|{r['longitude_text']}"
            st.unresolved_station_descriptors[d] = st.unresolved_station_descriptors.get(d, 0) + 1
    st.same_name_multiple_codes = {f"{a}|{n}": sorted(c) for (a, n), c in names.items() if len(c) > 1}
    return out, st


def write_mode_csvs(rows: list[dict], out_dir: Path) -> dict[str, Path]:
    """One CSV per mode dataset (manual / telemetric / unclassified); written atomically."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for mode in ("manual", "telemetric", "unclassified"):
        p = out_dir / f"observations_{mode}.csv"
        tmp = p.with_suffix(".csv.tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            for r in rows:
                if r["mode_dataset"] == mode:
                    w.writerow(r)
        tmp.replace(p)
        paths[mode] = p
    return paths


def is_finite_number(x: Any) -> bool:
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False
