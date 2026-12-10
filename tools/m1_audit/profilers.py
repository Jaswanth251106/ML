"""Streaming, read-only profilers for legacy observation files.

Nothing is loaded whole: CSV/JSONL are read row by row, JSON pages one page at a time,
gzip archives line by line. Duplicate detection keeps only 64-bit fingerprints, scoped
to a group (station or district) so memory stays bounded.
"""
from __future__ import annotations

import csv
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

from .common import START_2020, classify_value, coord_status, fp64, parse_date

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
MASK64 = (1 << 64) - 1


@dataclass
class Rec:
    """One normalised observation (raw values kept as strings; nothing is altered)."""
    state: str
    district: str
    district_code: str
    agency: str
    station_id: str          # identity used for grouping (code, or name-based composite)
    station_id_kind: str     # 'station_code' | 'name_and_district_lgd' | 'district'
    mode: str
    datatype: str
    unit: str
    lat: object
    lon: object
    ts_raw: str
    value_raw: object
    row_fp: int              # fingerprint of every source field except row serials
    logical_fp: int | None = None  # fingerprint of a canonical field tuple (cross-format compare)


@dataclass
class ObsProfile:
    asset_id: str
    dedup: str = "contiguous"      # 'contiguous' (group changes flush) or 'flush' (caller flushes)
    window: tuple[str, str] | None = None  # requested window, for out-of-window counts
    total: int = 0
    since2020: int = 0
    finite: int = 0
    finite_since2020: int = 0
    nonfinite: Counter = field(default_factory=Counter)
    bad_dates: int = 0
    min_date: str | None = None
    max_date: str | None = None
    min_date_2020: str | None = None
    by_year: Counter = field(default_factory=Counter)
    states: Counter = field(default_factory=Counter)
    districts: Counter = field(default_factory=Counter)
    agencies: Counter = field(default_factory=Counter)
    modes: Counter = field(default_factory=Counter)
    units: Counter = field(default_factory=Counter)
    datatypes: Counter = field(default_factory=Counter)
    coords: Counter = field(default_factory=Counter)
    sign: Counter = field(default_factory=Counter)
    stations: set = field(default_factory=set)
    station_district: set = field(default_factory=set)
    station_coords: dict = field(default_factory=dict)
    station_coord_conflicts: set = field(default_factory=set)
    station_id_kinds: Counter = field(default_factory=Counter)
    out_of_window: int = 0
    exact_dup_rows: int = 0
    key_dup_rows: int = 0
    key_conflicts: int = 0
    group_reentries: int = 0
    logical_digest: int = 0
    logical_count: int = 0
    logical_by_district: dict = field(default_factory=lambda: defaultdict(lambda: [0, 0]))
    cover: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)
    _group: object = None
    _closed: set = field(default_factory=set)
    _rows: set = field(default_factory=set)
    _keys: dict = field(default_factory=dict)

    # -------------------------------------------------------------- dedup scope
    def flush(self) -> None:
        self._rows = set()
        self._keys = {}

    def _enter_group(self, group) -> None:
        if group == self._group:
            return
        if self._group is not None:
            self._closed.add(self._group)
        if group in self._closed:
            self.group_reentries += 1
        self._group = group
        self.flush()

    # -------------------------------------------------------------- accumulate
    def add(self, r: Rec) -> None:
        self.total += 1
        day = parse_date(r.ts_raw)
        value, reason = classify_value(r.value_raw)
        if day is None:
            self.bad_dates += 1
            year = "UNPARSED"
        else:
            year = day[:4]
            self.by_year[year] += 1
            if self.min_date is None or day < self.min_date:
                self.min_date = day
            if self.max_date is None or day > self.max_date:
                self.max_date = day
            if self.window and not (self.window[0] <= day <= self.window[1]):
                self.out_of_window += 1
        recent = day is not None and day >= START_2020
        if recent:
            self.since2020 += 1
            if self.min_date_2020 is None or day < self.min_date_2020:
                self.min_date_2020 = day
        if reason == "finite":
            self.finite += 1
            if recent:
                self.finite_since2020 += 1
            self.sign[(r.mode, "neg" if value < 0 else "zero" if value == 0 else "pos")] += 1
        else:
            self.nonfinite[reason] += 1
        self.states[r.state] += 1
        self.districts[(r.state, r.district, r.district_code)] += 1
        self.agencies[r.agency] += 1
        self.modes[r.mode] += 1
        self.units[r.unit] += 1
        self.datatypes[r.datatype] += 1
        self.station_id_kinds[r.station_id_kind] += 1
        cs = coord_status(r.lat, r.lon)
        self.coords[cs] += 1
        self.stations.add(r.station_id)
        self.station_district.add((r.state, r.district, r.station_id))
        if cs == "ok":
            c = (str(r.lat), str(r.lon))
            prev = self.station_coords.setdefault(r.station_id, c)
            if prev != c:
                self.station_coord_conflicts.add(r.station_id)
        # coverage cell
        key = (r.state, r.district, year, r.mode)
        cell = self.cover.get(key)
        if cell is None:
            cell = self.cover[key] = [0, 0, set(), set()]
        cell[0] += 1
        if reason == "finite":
            cell[1] += 1
        cell[2].add(r.station_id)
        if day:
            cell[3].add(day)
        # duplicates
        if self.dedup == "contiguous":
            self._enter_group(r.station_id)
        if r.row_fp in self._rows:
            self.exact_dup_rows += 1
        else:
            self._rows.add(r.row_fp)
        kfp = fp64(f"{r.station_id}\x1f{r.ts_raw}\x1f{r.datatype}\x1f{r.mode}")
        vfp = fp64(str(r.value_raw))
        prev_v = self._keys.get(kfp)
        if prev_v is None:
            self._keys[kfp] = vfp
        else:
            self.key_dup_rows += 1
            if prev_v != vfp:
                self.key_conflicts += 1
        if r.logical_fp is not None:
            self.logical_digest = (self.logical_digest + r.logical_fp) & MASK64
            self.logical_count += 1
            d = self.logical_by_district[r.district]
            d[0] = (d[0] + r.logical_fp) & MASK64
            d[1] += 1

    # -------------------------------------------------------------- export
    def summary(self) -> dict:
        return {
            "asset_id": self.asset_id,
            "records_total": self.total,
            "records_since_2020": self.since2020,
            "finite_values": self.finite,
            "finite_values_since_2020": self.finite_since2020,
            "nonfinite_values": dict(self.nonfinite),
            "unparsed_dates": self.bad_dates,
            "earliest_date": self.min_date,
            "latest_date": self.max_date,
            "earliest_date_since_2020": self.min_date_2020,
            "records_by_year": dict(sorted(self.by_year.items())),
            "states": dict(self.states),
            "district_count": len({(s, d) for s, d, _ in self.districts}),
            "districts": sorted(f"{s}|{d}|{c}" for s, d, c in self.districts),
            "agencies": dict(self.agencies),
            "acquisition_modes": dict(self.modes),
            "units": dict(self.units),
            "datatype_codes": dict(self.datatypes),
            "coordinate_status": dict(self.coords),
            "stations_with_conflicting_coordinates": len(self.station_coord_conflicts),
            "value_sign_by_mode": {f"{m}:{s}": n for (m, s), n in sorted(self.sign.items())},
            "station_count": len(self.stations),
            "station_identity_kind": dict(self.station_id_kinds),
            "station_district_pairs": len(self.station_district),
            "records_outside_requested_window": self.out_of_window if self.window else None,
            "requested_window": list(self.window) if self.window else None,
            "exact_duplicate_rows": self.exact_dup_rows,
            "duplicate_key_rows": self.key_dup_rows,
            "conflicting_duplicate_key_rows": self.key_conflicts,
            "dedup_scope": self.dedup,
            "dedup_group_reentries": self.group_reentries,
            "logical_digest": f"{self.logical_digest:016x}" if self.logical_count else None,
            "logical_count": self.logical_count,
            "extras": self.extras,
        }

    def coverage_rows(self) -> list[dict]:
        rows = []
        for (state, district, year, mode), (n, fin, st, days) in sorted(self.cover.items()):
            rows.append({"asset_id": self.asset_id, "state": state, "district": district, "year": year,
                         "acquisition_mode": mode, "records": n, "finite_records": fin,
                         "stations": len(st), "distinct_days": len(days)})
        return rows


# ============================================================================ readers
NWDP_SERIALS = {"SlNo", "_id"}


def _nwdp_rec(row: dict, mode: str, value_col: str, logical_cols: list[str]) -> Rec:
    fields = [str(row.get(c) if row.get(c) is not None else "") for c in logical_cols]
    logical = fp64("\x1f".join(fields))
    station = str(row.get("Station") or row.get("Station Name") or "")
    lgd = str(row.get("District LGD Code") or "")
    return Rec(
        state=str(row.get("State") or ""), district=str(row.get("District") or ""), district_code=lgd,
        agency=str(row.get("Agency") or row.get("agency") or ""),
        station_id=str(row.get("Station Code") or f"{lgd}|{station}"),
        station_id_kind="station_code" if row.get("Station Code") else "name_and_district_lgd",
        mode=mode, datatype="", unit=_unit_from_header(value_col),
        lat=row.get("Latitude", row.get("latitude")), lon=row.get("Longitude", row.get("longitude")),
        ts_raw=str(row.get("Data Acquisition Time") or ""), value_raw=row.get(value_col),
        row_fp=logical, logical_fp=logical,
    )


def _unit_from_header(col: str) -> str:
    m = re.search(r"\(([^)]*)\)\s*$", col or "")
    return m.group(1) if m else ""


def profile_nwdp_csv(path: Path, prof: ObsProfile, mode: str) -> dict:
    """NWDP / India-WRIS bulk CSV export. Last column holds the value; SlNo is a serial."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader)
        value_col = header[-1]
        logical_cols = [c for c in header if c not in NWDP_SERIALS]
        width_errors = 0
        for raw in reader:
            if len(raw) != len(header):
                width_errors += 1
                continue
            prof.add(_nwdp_rec(dict(zip(header, raw)), mode, value_col, logical_cols))
    prof.extras.update({"header": header, "value_column": value_col, "rows_with_wrong_width": width_errors})
    return prof.summary()


def profile_nwdp_jsonl(path: Path, prof: ObsProfile, mode: str) -> dict:
    """JSON-lines conversion of an NWDP export ({_id, SlNo, ...same columns})."""
    header = None
    bad = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if header is None:
                header = list(row.keys())
                value_col = header[-1]
                logical_cols = [c for c in header if c not in NWDP_SERIALS]
            prof.add(_nwdp_rec(row, mode, value_col, logical_cols))
    prof.extras.update({"header": header, "value_column": header[-1] if header else None,
                        "unparseable_lines": bad})
    return prof.summary()


def wris_rec(r: dict) -> Rec:
    """India-WRIS /Dataset/<name> record (groundwater or rainfall station dataset)."""
    canon = json.dumps(r, sort_keys=True, ensure_ascii=False)
    code = r.get("stationCode")
    return Rec(
        state=str(r.get("state") or r.get("stateName") or ""), district=str(r.get("district") or r.get("districtName") or ""),
        district_code="", agency=str(r.get("agencyName") or ""),
        station_id=str(code) if code else f"NAME|{r.get('stationName')}",
        station_id_kind="station_code" if code else "station_name",
        mode=str(r.get("dataAcquisitionMode") or ""), datatype=str(r.get("datatypeCode") or ""),
        unit=str(r.get("unit") or ""), lat=r.get("latitude"), lon=r.get("longitude"),
        ts_raw=str(r.get("dataTime") or ""), value_raw=r.get("dataValue"), row_fp=fp64(canon),
    )


def et_rec(r: dict) -> Rec:
    """India-WRIS Evapo Transpiration record: district-level, no station."""
    canon = json.dumps(r, sort_keys=True, ensure_ascii=False)
    district = str(r.get("districtName") or "")
    return Rec(
        state=str(r.get("stateName") or ""), district=district, district_code=str(r.get("stateCode") or ""),
        agency="", station_id=district, station_id_kind="district", mode="district_daily", datatype="",
        unit=str(r.get("unit") or ""), lat=None, lon=None, ts_raw=str(r.get("date") or ""),
        value_raw=r.get("dataValue"), row_fp=fp64(canon),
    )


def page_signature(data: list) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class PageStats:
    """Envelope-level statistics for archived API pages."""

    def __init__(self):
        self.pages = 0
        self.status = Counter()
        self.messages = Counter()
        self.empty_pages = 0
        self.unparseable = 0
        self.repeated_pages = 0
        self.repeated_examples: list[str] = []
        self.page_sizes = Counter()

    def add(self, body, label: str, seen: dict) -> list:
        self.pages += 1
        if not isinstance(body, dict):
            self.unparseable += 1
            return []
        self.status[str(body.get("statusCode"))] += 1
        self.messages[str(body.get("message"))[:120]] += 1
        data = body.get("data")
        if not isinstance(data, list):
            data = []
        if not data:
            self.empty_pages += 1
        else:
            self.page_sizes[len(data)] += 1
            sig = page_signature(data)
            if sig in seen:
                self.repeated_pages += 1
                if len(self.repeated_examples) < 10:
                    self.repeated_examples.append(f"{label} repeats {seen[sig]}")
            else:
                seen[sig] = label
        return data

    def as_dict(self) -> dict:
        return {"pages": self.pages, "api_status_codes": dict(self.status), "api_messages": dict(self.messages),
                "empty_pages": self.empty_pages, "unparseable_pages": self.unparseable,
                "repeated_identical_pages": self.repeated_pages, "repeated_page_examples": self.repeated_examples,
                "page_record_count_histogram_top": dict(self.page_sizes.most_common(8))}


def _page_no(p: Path) -> int:
    m = re.search(r"(\d+)", p.stem)
    return int(m.group(1)) if m else -1


def profile_wris_page_dirs(base: Path, prof: ObsProfile) -> dict:
    """D:-drive layout: <base>/<district>/page_N.json, each a plain response body."""
    ps = PageStats()
    per_district = {}
    for ddir in sorted(p for p in base.iterdir() if p.is_dir()):
        seen: dict = {}
        files = sorted(ddir.glob("page_*.json"), key=_page_no)
        mt = [f.stat().st_mtime for f in files]
        n_before = prof.total
        oow_before = prof.out_of_window
        for f in files:
            try:
                body = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                body = None
            for r in ps.add(body, f"{ddir.name}/{f.name}", seen):
                prof.add(wris_rec(r))
        numbers = [_page_no(f) for f in files]
        per_district[ddir.name] = {
            "pages": len(files), "records": prof.total - n_before,
            "records_outside_requested_window": prof.out_of_window - oow_before,
            "page_numbers_contiguous": numbers == list(range(len(numbers))),
            "mtime_min": _iso(min(mt)) if mt else None, "mtime_max": _iso(max(mt)) if mt else None,
        }
        prof.flush()
    prof.extras.update({"page_stats": ps.as_dict(), "per_district": per_district})
    return prof.summary()


def _iso(ts: float) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def profile_pilot_gz(base: Path, prof: ObsProfile) -> dict:
    """Deleted 'classification model' pilot: one .jsonl.gz per window, one envelope per page line."""
    ps = PageStats()
    files = 0
    windows_out_of_range = 0
    per_window = {}
    current_district = None
    for f in sorted(base.rglob("*.jsonl.gz")):
        district_dir = f.parts[-4] if len(f.parts) >= 4 else ""
        if district_dir != current_district:
            prof.flush()
            current_district = district_dir
        files += 1
        seen: dict = {}
        n_before = prof.total
        oow = 0
        with gzip.open(f, "rt", encoding="utf-8") as g:
            for i, line in enumerate(g):
                env = json.loads(line)
                params = env.get("request_params") or {}
                start, end = params.get("startdate"), params.get("enddate")
                for r in ps.add(env.get("response_body"), f"{f.name}#{i}", seen):
                    day = parse_date(r.get("dataTime"))
                    if start and end and day and not (start <= day <= end):
                        oow += 1
                    prof.add(wris_rec(r))
        per_window[f.stem.replace(".jsonl", "")] = prof.total - n_before
        if oow:
            windows_out_of_range += 1
    prof.extras.update({"page_stats": ps.as_dict(), "files": files,
                        "windows_with_records_outside_request": windows_out_of_range,
                        "records_per_window_file": per_window})
    return prof.summary()


def split_http_body(raw: bytes) -> tuple[str | None, bytes]:
    """ET archive files may hold 'HTTP/1.1 ...' header blocks before the body."""
    status = None
    while raw.startswith(b"HTTP/"):
        line_end = raw.find(b"\n")
        status = raw[:line_end].decode("latin-1").strip()
        sep = raw.find(b"\r\n\r\n")
        sep_len = 4
        if sep < 0:
            sep = raw.find(b"\n\n")
            sep_len = 2
        if sep < 0:
            return status, b""
        raw = raw[sep + sep_len:]
    return status, raw


def profile_et_responses(base: Path, prof: ObsProfile) -> dict:
    ps = PageStats()
    http = Counter()
    kinds = Counter()
    seen: dict = {}
    for f in sorted(base.rglob("*.json")):
        status, body_bytes = split_http_body(f.read_bytes())
        http[status.split(" ")[1] if status and " " in status else "no_header"] += 1
        try:
            body = json.loads(body_bytes.decode("utf-8")) if body_bytes.strip() else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = None
        if isinstance(body, dict) and ("openapi" in body or "paths" in body):
            kinds["openapi_spec"] += 1
            continue
        kinds["data_envelope" if isinstance(body, dict) else "unparseable_or_empty"] += 1
        for r in ps.add(body, f.name, seen):
            prof.add(et_rec(r))
    prof.extras.update({"page_stats": ps.as_dict(), "http_status_lines": dict(http), "file_kinds": dict(kinds)})
    return prof.summary()


def profile_et_jsonl(path: Path, prof: ObsProfile) -> dict:
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                prof.add(et_rec(json.loads(line)))
    return prof.summary()


def profile_wris_jsonl(path: Path, prof: ObsProfile) -> dict:
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                prof.add(wris_rec(json.loads(line)))
    return prof.summary()


def profile_pan_jsonl(path: Path, prof: ObsProfile) -> dict:
    """Pan evaporation station JSONL (NOT evapotranspiration)."""
    value_col = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if value_col is None:
                value_col = list(row.keys())[-1]
            canon = "\x1f".join(str(v) for k, v in row.items() if k not in NWDP_SERIALS)
            code = str(row.get("Station Code") or "")
            prof.add(Rec(
                state=str(row.get("State") or ""), district=str(row.get("District") or ""), district_code="",
                agency=str(row.get("agency") or ""), station_id=code or str(row.get("Station Name")),
                station_id_kind="station_code" if code else "station_name", mode="Manual", datatype="",
                unit=_unit_from_header(value_col), lat=row.get("latitude"), lon=row.get("longitude"),
                ts_raw=str(row.get("Data Acquisition Time") or ""), value_raw=row.get(value_col),
                row_fp=fp64(canon)))
    prof.extras["value_column"] = value_col
    return prof.summary()


def profile_body_files(files: Iterable[Path], prof: ObsProfile, labels: dict | None = None) -> dict:
    """Plain JSON response bodies (E:\\MODEL archive)."""
    ps = PageStats()
    seen: dict = {}
    for f in files:
        try:
            body = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            body = None
        for r in ps.add(body, (labels or {}).get(f.name, f.name), seen):
            prof.add(wris_rec(r))
    prof.extras["page_stats"] = ps.as_dict()
    return prof.summary()


def count_token(path: Path, token: bytes = b'"stationCode"') -> int:
    """Count a JSON key in a huge derived file without parsing it (chunked, boundary-safe)."""
    n = 0
    tail = b""
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            # The carried tail is shorter than the token, so it can never hold a whole
            # (already counted) token; it only completes tokens split across blocks.
            buf = tail + block
            n += buf.count(token)
            keep = len(token) - 1
            tail = buf[-keep:] if keep else b""
    return n


def gz_csv_rowcount(files: Iterable[Path], base: Path) -> dict:
    total = 0
    per = {}
    for f in files:
        with gzip.open(f, "rt", encoding="utf-8", newline="") as g:
            n = sum(1 for _ in csv.reader(g)) - 1
        per[f.relative_to(base).as_posix()] = max(n, 0)
        total += max(n, 0)
    return {"files": len(per), "data_rows": total, "rows_by_file": per}


LABEL_YEAR = ("assessment_year", "cycle_year")
LABEL_CAT = ("category", "target_4class_label", "quantity_gec_category", "quantity_target", "report_category",
             "target_category_2025", "baseline_category", "reported_category")
LABEL_DIST = ("district_canonical", "district", "canonical_district")
LABEL_UNIT = ("assessment_unit_name", "assessment_unit_name_original", "assessment_unit")
LABEL_TYPE = ("assessment_unit_type",)


def _pick(header, options):
    for o in options:
        if o in header:
            return o
    return None


def profile_label_csv(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        yc, cc, dc, uc, tc = (_pick(header, o) for o in (LABEL_YEAR, LABEL_CAT, LABEL_DIST, LABEL_UNIT, LABEL_TYPE))
        rows = 0
        years, cats, types = Counter(), Counter(), Counter()
        districts, units = set(), set()
        keys = Counter()
        states = Counter()
        for row in reader:
            rows += 1
            y = row.get(yc, "") if yc else ""
            years[y] += 1
            if cc:
                cats[(y, row.get(cc, ""))] += 1
            if tc:
                types[row.get(tc, "").upper()] += 1
            states[(row.get("state") or "").title()] += 1
            d = (row.get(dc) or "").strip().upper() if dc else ""
            u = (row.get(uc) or "").strip().upper() if uc else ""
            districts.add(d)
            units.add((d, u))
            keys[(y, d, u)] += 1
    dup = sum(n - 1 for n in keys.values() if n > 1)
    return {"rows": rows, "columns": header, "year_column": yc, "category_column": cc,
            "assessment_years": dict(years), "category_counts": {f"{y}:{c}": n for (y, c), n in sorted(cats.items())},
            "unit_types": dict(types), "states": dict(states), "district_count": len(districts - {""}),
            "unit_count": len(units), "duplicate_year_district_unit_rows": dup}
