"""Streaming normalization of one downloaded NWDP file into partitioned, provenance-carrying CSV (gzip).

Rules
- The raw file is only read. Output goes to ``data/processed/nwdp/<kind>/partitions/state=<S>/year=<Y>/``
  (S = the state as labelled in the source row, never re-assigned) and ``.../quarantine/``.
- Rows dated before the target start are counted, not written. Rows dated in the future are quarantined.
- Values are written as received (``value_raw``) and as a number (``value``). No sign flip, no unit
  conversion, no gap filling. Groundwater sign conventions differ between sources (telemetry depths appear
  negative, manual depths positive); the per-file sign counts are reported, not changed.
- IMD files: ``Daily Actual`` is the observation; ``Daily Normal`` is kept in ``normal_value`` (a
  climatological normal, never an observation). Weekly/monthly/cumulative columns remain in the raw file.
- Duplicates are found within contiguous blocks of the same station (memory-bounded). Exact repeats are not
  written again; when the same station and time carry different values, every one of those rows is
  quarantined as CONFLICTING_DUPLICATE (no value is chosen).
  A station whose rows are not contiguous is reported (duplicate detection is then incomplete for it).
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import inspect_files as ins
from .catalogue import mode_freq_from_text

COLUMNS = ["source", "dataset_kind", "observation_type", "aggregation", "package_name", "resource_id", "raw_sha256",
           "source_row", "agency", "state_label", "state_lgd", "district_label", "district_lgd", "tehsil", "block",
           "village", "basin", "river", "station_id", "station_id_source", "station_name", "latitude", "longitude",
           "coord_flag", "elevation_msl", "measuring_point_height", "well_type", "well_depth", "observed_at_raw",
           "obs_date", "obs_time", "value_raw", "value", "unit", "unit_source", "quantity", "mode", "frequency",
           "normal_value", "mode_source"]
MISSING = {"", "-", "na", "n/a", "nan", "null", "none", "--"}
INDIA_BBOX = (6.0, 38.5, 68.0, 98.5)


def safe_part(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    s = re.sub(r"[^A-Za-z0-9 &().-]+", "_", s).strip() or "UNLABELLED"
    return s.replace(" ", "_")[:80]


def fnum(s: str) -> float | None:
    try:
        v = float(str(s).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


class PartitionWriter:
    """Lazily opened gzip CSV writers per (state, year); written to .tmp names, renamed on commit."""

    def __init__(self, base: Path, stem: str):
        self.base, self.stem, self.open = base, stem, {}
        self.counts: Counter = Counter()

    def write(self, state: str, year: int, row: list) -> None:
        key = (state, year)
        w = self.open.get(key)
        if w is None:
            d = self.base / f"state={state}" / f"year={year}"
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"{self.stem}.csv.gz.tmp"
            fh = gzip.open(p, "wt", encoding="utf-8", newline="", compresslevel=6)
            cw = csv.writer(fh)
            cw.writerow(COLUMNS)
            w = self.open[key] = (p, fh, cw)
        w[2].writerow(row)
        self.counts[key] += 1

    def commit(self) -> list[dict]:
        out = []
        for (state, year), (p, fh, _) in sorted(self.open.items()):
            fh.close()
            final = p.with_name(p.name[:-4])
            os.replace(p, final)
            out.append({"state": state, "year": year, "rows": self.counts[(state, year)],
                        "path": final.as_posix()})
        self.open = {}
        return out

    def abort(self) -> None:
        for p, fh, _ in self.open.values():
            try:
                fh.close()
            finally:
                p.unlink(missing_ok=True)
        self.open = {}


def remove_outputs(base: Path, stem: str) -> int:
    n = 0
    for p in list(base.glob(f"state=*/year=*/{stem}.csv.gz")) + list(base.glob(f"state=*/year=*/{stem}.csv.gz.tmp")):
        p.unlink()
        n += 1
    return n


def normalize_file(raw: Path, res: dict, sha256: str, out_root: Path, target_start: date, today: date,
                   encodings: list[str], max_future_days: int = 2) -> dict:
    kind = res["dataset_kind"]
    info = ins.inspect(raw, encodings, res.get("unit"), kind, res["package_name"])
    stem = f"{res['resource_id']}__{sha256[:12]}"
    base = out_root / kind / "partitions"
    qdir = out_root / kind / "quarantine"
    result = {"schema_family": info["schema_family"], "encoding": info["encoding"], "header": info["header"],
              "findings": list(info["findings"]), "unit": info.get("unit"), "unit_source": info.get("unit_source"),
              "date_format": info.get("date_format"), "value_header": info.get("value_header")}
    if info["schema_family"] == "UNKNOWN_SCHEMA":
        result.update(state="UNSUPPORTED_SCHEMA", rows_total=None)
        return result
    if info["schema_family"] == "HEADER_ONLY_NO_ROWS":
        remove_outputs(out_root / kind / "partitions", f"{res['resource_id']}__{sha256[:12]}")
        result.update(state="NO_DATA_ROWS", rows_total=0, rows_before_target=0, rows_normalized=0,
                      rows_quarantined=0, rows_exact_duplicate=0, rows_conflicting_duplicate=0, partitions=[],
                      quarantine_path=None)
        return result
    remove_outputs(base, stem)                                    # re-processing the same bytes replaces outputs
    roles, vi, ni = info["roles"], info["value_index"], info.get("normal_index")
    fmt = info["date_format"]
    obs_type = res.get("observation_type") or ""
    agg = res.get("aggregation") or ""
    if info["schema_family"] == "IMD_STATE_DAILY":
        obs_type, agg = "RAINFALL_STATE_IMD", "STATE_AGGREGATE_IMD"
    # mode/frequency: the value-column header describes the data itself; then the resource name; then package
    mode, freq, mode_source = res.get("mode") or "", res.get("frequency") or "", "package_metadata"
    for src, text in (("value_header", info.get("value_header") or ""), ("resource_name", res.get("resource_name") or "")):
        m_, f_ = mode_freq_from_text(text)
        if m_ or f_:
            if m_ and m_ != mode:
                result["findings"].append(f"mode {m_!r} from {src} differs from recorded {mode!r}: {src} used")
            if f_ and f_ != freq:
                result["findings"].append(f"frequency {f_!r} from {src} differs from recorded {freq!r}: {src} used")
            mode, freq, mode_source = m_ or mode, f_ or freq, src
            break
    if agg == "STATION" and mode in ("Manual", "Telemetry"):
        obs_type = (f"GWL_{mode.upper()}" if kind == "groundwater" else f"RAINFALL_STATION_{mode.upper()}")
    aggregate = info["schema_family"].startswith("IMD_")
    if roles.get("station_id") is not None:
        id_source = "published_name_with_coordinates" if roles.get("station_id") == roles.get("station_name") else "source_id_column"
        if id_source == "published_name_with_coordinates":
            result["findings"].append("no station code column: station key is the published name + coordinates")
    elif aggregate:
        id_source = "aggregate_name"
    elif roles.get("latitude") is not None and roles.get("longitude") is not None:
        # no station id or name is published: the well is keyed by its published village and coordinates
        # (labelled as derived; never presented as an official identifier)
        id_source = "derived_village_coordinates"
        result["findings"].append("no station id or name column: station key derived from village + coordinates")
    else:
        id_source = "aggregate_name"
    pw = PartitionWriter(base, stem)
    qdir.mkdir(parents=True, exist_ok=True)
    qpath = qdir / f"{stem}.csv.gz.tmp"
    qfh = gzip.open(qpath, "wt", encoding="utf-8", newline="")
    qw = csv.writer(qfh)
    qw.writerow(["source_row", "reason", "raw_row_json"])
    stats = Counter()
    reasons = Counter()
    sign = Counter()
    first = last = None
    stations, station_blocks = set(), Counter()
    cur_station = None
    block: dict[str, tuple] = {}
    latest_allowed = today + timedelta(days=max_future_days)
    width = len(info["header"])

    def get(row, role):
        i = roles.get(role)
        return row[i].strip() if i is not None and i < len(row) else ""

    def flush():
        """Write the buffered block of one station: a timestamp with differing values is quarantined entirely
        (no value is chosen); identical repeats were already dropped and counted."""
        nonlocal first, last
        for vhs, entries in block.values():
            if len(vhs) > 1:
                for n_, _, _, _, _, _, raw_row in entries:
                    reasons["CONFLICTING_DUPLICATE"] += 1
                    qw.writerow([n_, "CONFLICTING_DUPLICATE", json.dumps(raw_row, ensure_ascii=False)])
                continue
            n_, d_, v_, skey_, part_, out_row_, _ = entries[0]
            pw.write(part_, d_.year, out_row_)
            if kind == "groundwater":
                sign["negative" if v_ < 0 else "zero" if v_ == 0 else "positive"] += 1
            stations.add(skey_)
            stats["rows_normalized"] += 1
            first = d_ if first is None or d_ < first else first
            last = d_ if last is None or d_ > last else last
        block.clear()

    try:
        with ins.text_stream(raw, info["encoding"]) as fh:
            rd = csv.reader(fh)
            next(rd, None)
            for n, row in enumerate(rd, start=2):
                stats["rows_total"] += 1
                if not any(c.strip() for c in row):
                    stats["blank_rows"] += 1
                    continue
                if len(row) != width:
                    reasons["FIELD_COUNT_MISMATCH"] += 1
                    qw.writerow([n, "FIELD_COUNT_MISMATCH", json.dumps(row, ensure_ascii=False)])
                    continue
                at = get(row, "observed_at")
                dt = ins.parse_date(at, fmt)
                if dt is None:
                    reasons["DATE_UNPARSEABLE"] += 1
                    qw.writerow([n, "DATE_UNPARSEABLE", json.dumps(row, ensure_ascii=False)])
                    continue
                d = dt.date()
                if d < target_start:
                    stats["rows_before_target"] += 1
                    continue
                if d > latest_allowed:
                    reasons["FUTURE_DATE"] += 1
                    qw.writerow([n, "FUTURE_DATE", json.dumps(row, ensure_ascii=False)])
                    continue
                vraw = row[vi].strip()
                if vraw.lower() in MISSING:
                    reasons["VALUE_MISSING"] += 1
                    qw.writerow([n, "VALUE_MISSING", json.dumps(row, ensure_ascii=False)])
                    continue
                v = fnum(vraw)
                if v is None:
                    reasons["VALUE_UNPARSEABLE"] += 1
                    qw.writerow([n, "VALUE_UNPARSEABLE", json.dumps(row, ensure_ascii=False)])
                    continue
                if kind == "rainfall" and v < 0:
                    reasons["NEGATIVE_RAINFALL"] += 1
                    qw.writerow([n, "NEGATIVE_RAINFALL", json.dumps(row, ensure_ascii=False)])
                    continue
                if id_source == "derived_village_coordinates":
                    sid = f"{get(row, 'village')}@{get(row, 'latitude')},{get(row, 'longitude')}"
                elif id_source == "published_name_with_coordinates":
                    # a name is not unique: wells sharing a name are told apart by their published coordinates
                    sid = f"{get(row, 'station_id')}@{get(row, 'latitude')},{get(row, 'longitude')}"
                else:
                    sid = get(row, "station_id") or get(row, "district") or get(row, "state")
                agency = get(row, "agency")
                # the published measuring-point elevation also separates co-located wells in duplicate checks
                skey = (agency, sid, get(row, "district"), get(row, "state"), get(row, "elevation_msl"))
                if skey != cur_station:
                    flush()
                    station_blocks[skey] += 1
                    cur_station = skey
                tkey = dt.isoformat(timespec="minutes")
                vh = hashlib.blake2b(vraw.encode(), digest_size=6).digest()
                lat, lon = fnum(get(row, "latitude")), fnum(get(row, "longitude"))
                cflag = ""
                if lat is None or lon is None:
                    cflag = "MISSING"
                elif lat == 0 and lon == 0:
                    cflag = "ZERO"
                elif not (INDIA_BBOX[0] <= lat <= INDIA_BBOX[1] and INDIA_BBOX[2] <= lon <= INDIA_BBOX[3]):
                    cflag = "OUTSIDE_INDIA_BBOX"
                state_label = get(row, "state")
                normal = row[ni].strip() if ni is not None else ""
                out_row = [
                    "NWDP", kind, obs_type, agg, res["package_name"], res["resource_id"], sha256, n, agency,
                    state_label, get(row, "state_lgd"), get(row, "district"), get(row, "district_lgd"),
                    get(row, "tehsil"), get(row, "block"), get(row, "village"), get(row, "basin"), get(row, "river"),
                    sid, id_source,
                    get(row, "station_name"), get(row, "latitude"), get(row, "longitude"), cflag,
                    get(row, "elevation_msl"), get(row, "measuring_point_height"), get(row, "well_type"),
                    get(row, "well_depth"), at, d.isoformat(), dt.strftime("%H:%M"), vraw, repr(v),
                    info["unit"], info["unit_source"], info["value_header"], mode, freq, normal, mode_source]
                e = block.get(tkey)
                if e is None:
                    block[tkey] = ({vh}, [(n, d, v, skey, safe_part(state_label), out_row, row)])
                elif vh in e[0]:
                    stats["exact_duplicate"] += 1
                else:
                    e[0].add(vh)
                    e[1].append((n, d, v, skey, safe_part(state_label), out_row, row))
            flush()
        parts = pw.commit()
        qfh.close()
        qfinal = qpath.with_name(qpath.name[:-4])
        if sum(reasons.values()):
            os.replace(qpath, qfinal)
        else:
            qpath.unlink()
            qfinal = None
    except BaseException:
        pw.abort()
        qfh.close()
        qpath.unlink(missing_ok=True)
        raise
    noncontig = sum(1 for c in station_blocks.values() if c > 1)
    if noncontig:
        result["findings"].append(f"{noncontig} station(s) appear in non-contiguous blocks: duplicate detection "
                                  "is complete only within each block")
    if kind == "groundwater" and sign.get("negative") and sign.get("positive"):
        result["findings"].append(f"mixed value signs {dict(sign)}: source sign conventions kept as received")
    result.update(state="NORMALIZED", rows_total=stats["rows_total"], rows_before_target=stats["rows_before_target"],
                  rows_normalized=stats["rows_normalized"], rows_quarantined=sum(reasons.values()),
                  rows_exact_duplicate=stats["exact_duplicate"],
                  rows_conflicting_duplicate=reasons["CONFLICTING_DUPLICATE"], blank_rows=stats["blank_rows"],
                  quarantine_reasons=dict(reasons), sign_counts=dict(sign), stations=len(stations),
                  noncontiguous_stations=noncontig, first_date=first.isoformat() if first else None,
                  last_date=last.isoformat() if last else None, partitions=parts,
                  quarantine_path=qfinal.as_posix() if qfinal else None, observation_type=obs_type,
                  aggregation=agg, mode=mode, frequency=freq, mode_source=mode_source)
    return result
