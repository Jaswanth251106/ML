"""Four-state comparison of NWDP observations with the India-WRIS observations collected so far.

India-WRIS data are read only from the immutable raw response archives of the running collectors
(``data/raw/groundwater/collection/responses/data``, ``data/raw/rainfall/collection/rainfall``); their
checkpoints are read through a SQLite backup snapshot (read-only on the source). Nothing of theirs is written.

Comparison unit: station-day, per measurement mode (MANUAL / TELEMETRIC). Stations of the two sources are
paired only by evidence: coordinates within ``COORD_TOL`` degrees and the same mode (``COORD``), or else the same
normalized name in the same resolved district and mode (``NAME_SAME_DISTRICT``, uncertain). Unpaired stations
stay separate. Identical values never prove identity; values are compared only at identical timestamps.
District rainfall aggregates (IMD) are never compared with station rainfall.
"""
from __future__ import annotations

import gzip
import json
import math
import sqlite3
import urllib.parse
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .coverage import canonical_state, iter_rows, months_between
from .geo import Districts, name_key

COORD_TOL = 0.001          # degrees (~110 m)
VALUE_TOL = 0.0051


def mode_of(s: str | None) -> str:
    s = (s or "").strip().lower()
    if s.startswith("tele"):
        return "TELEMETRIC"
    if s.startswith("man"):
        return "MANUAL"
    return "UNKNOWN_MODE"


# --------------------------------------------------------------------------------- India-WRIS readers
def wris_index(root: Path, kind: str, states: list[str]) -> dict[str, list[tuple[Path, int, int]]]:
    """{state: [(body_path, start_year, end_year)]} for successful data pages of the pilot states."""
    out: dict[str, list] = defaultdict(list)
    if kind == "groundwater":
        metas = (root / "data/raw/groundwater/collection/responses/data").glob("*/*.meta.json")
    else:
        metas = (root / "data/raw/rainfall/collection/rainfall").rglob("*.meta.json")
    for m in metas:
        try:
            meta = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if meta.get("http_status") != 200 or meta.get("kind") not in (None, "data"):
            continue
        if kind == "rainfall" and meta.get("classification") not in (None, "OK"):
            continue
        q = (meta.get("request") or {}).get("query") or {}
        st = q.get("stateName")
        if st not in states:
            continue
        if kind == "groundwater":
            body = root / "data/raw/groundwater/collection" / meta["body_file"]
        else:
            body = m.with_name(m.name[:-len(".meta.json")] + ".json.gz")
        if not body.is_file():
            continue
        try:
            y0, y1 = int(q["startdate"][:4]), int(q["enddate"][:4])
        except (KeyError, ValueError):
            continue
        out[st].append((body, y0, y1))
    return out


def wris_records(body: Path):
    b = body.read_bytes()
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    try:
        doc = json.loads(b.decode("utf-8"))
    except ValueError:
        return []
    data = doc.get("data") if isinstance(doc, dict) else doc
    return data if isinstance(data, list) else []


def wris_status_snapshot(root: Path, snap_dir: Path) -> dict:
    """Window status counts per state from consistent backups of the live checkpoints (read-only on them)."""
    snap_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for kind in ("groundwater", "rainfall"):
        src = root / f"data/checkpoints/{kind}.sqlite"
        if not src.is_file():
            out[kind] = "UNKNOWN (checkpoint absent)"
            continue
        dst = snap_dir / f"{kind}_snapshot.sqlite"
        dst.unlink(missing_ok=True)
        s = sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True, timeout=60)
        d = sqlite3.connect(dst)
        try:
            s.backup(d)
        finally:
            s.close()
        try:
            if kind == "groundwater":
                rows = d.execute("SELECT state_name, status, COUNT(*) FROM windows GROUP BY 1,2").fetchall()
            else:
                cols = [c[1] for c in d.execute("PRAGMA table_info(units)")]
                scol = next((c for c in ("state_name", "state") if c in cols), None)
                rows = d.execute(f"SELECT u.{scol}, w.status, COUNT(*) FROM windows w JOIN units u "
                                 f"USING(unit_id) GROUP BY 1,2").fetchall() if scol else \
                    [("ALL", s_, n) for s_, n in d.execute("SELECT status, COUNT(*) FROM windows GROUP BY 1")]
            res: dict = defaultdict(dict)
            for st, status, n in rows:
                res[st][status] = n
            out[kind] = dict(res)
        finally:
            d.close()
            dst.unlink(missing_ok=True)
    return out


# --------------------------------------------------------------------------------- station registries
class Station:
    __slots__ = ("key", "name", "district", "lgd", "mode", "lat", "lon", "agency", "dtype", "unit")

    def __init__(self, key, name, district, lgd, mode, lat, lon, agency, dtype, unit):
        self.key, self.name, self.district, self.lgd, self.mode = key, name, district, lgd, mode
        self.lat, self.lon, self.agency, self.dtype, self.unit = lat, lon, agency, dtype, unit


def _f(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def pair_stations(wris: dict, nwdp: dict) -> dict:
    """{wris_key: (nwdp_key, rule)} one-to-one, nearest first."""
    cands = []
    grid = defaultdict(list)
    for n in nwdp.values():
        if n.lat is not None and n.lon is not None:
            grid[(round(n.lat, 2), round(n.lon, 2), n.mode)].append(n)
    for w in wris.values():
        if w.lat is None or w.lon is None:
            continue
        for dy in (-0.01, 0, 0.01):
            for dx in (-0.01, 0, 0.01):
                for n in grid.get((round(w.lat + dy, 2), round(w.lon + dx, 2), w.mode), []):
                    dist = max(abs(n.lat - w.lat), abs(n.lon - w.lon))
                    if dist <= COORD_TOL:
                        # co-located wells: prefer the same name, then the same agency, then the nearest
                        cands.append(((name_key(n.name) != name_key(w.name), n.agency != w.agency, dist),
                                      w.key, n.key, "COORD"))
    by_name = defaultdict(list)
    for n in nwdp.values():
        by_name[(name_key(n.name), n.lgd, n.mode)].append(n)
    for w in wris.values():
        for n in by_name.get((name_key(w.name), w.lgd, w.mode), []):
            if w.lgd:
                cands.append(((True, True, 1.0), w.key, n.key, "NAME_SAME_DISTRICT_UNCERTAIN"))
    cands.sort(key=lambda c: c[0])
    used_w, used_n, out = set(), set(), {}
    for _, wk, nk, rule in cands:
        if wk in used_w or nk in used_n:
            continue
        used_w.add(wk)
        used_n.add(nk)
        out[wk] = (nk, rule)
    return out


# --------------------------------------------------------------------------------- comparison
def compare_state(kind: str, state: str, wfiles: list, nwdp_parts: dict[int, list[Path]], districts: Districts,
                  target_start: date, snapshot_day: date) -> dict:
    """Two passes: station registries, then station-day comparison year by year (memory-bounded)."""
    wst: dict = {}
    nst: dict = {}
    years = sorted({y for y in nwdp_parts} | {y for _, a, b in wfiles for y in range(max(a, target_start.year),
                                                                                       b + 1)})
    years = [y for y in years if target_start.year <= y <= snapshot_day.year]

    def wris_iter(year):
        for body, a, b in wfiles:
            if a <= year <= b:
                for r in wris_records(body):
                    t = str(r.get("dataTime") or "")
                    if t[:4] == str(year):
                        yield r

    def nwdp_iter(year):
        for r in iter_rows(nwdp_parts.get(year, [])):
            if kind == "rainfall" and r["aggregation"] != "STATION":
                continue
            yield r

    # pass 1: registries
    for y in years:
        for r in wris_iter(y):
            k = (r.get("agencyName") or "", r.get("stationCode") or r.get("stationName") or "")
            if k not in wst:
                code, _ = districts.resolve(state, r.get("district") or "")
                wst[k] = Station(k, r.get("stationName") or "", r.get("district") or "", code,
                                 mode_of(r.get("dataAcquisitionMode")), _f(r.get("latitude")), _f(r.get("longitude")),
                                 r.get("agencyName") or "", r.get("datatypeCode") or "", r.get("unit") or "")
        for r in nwdp_iter(y):
            k = (r["agency"], r["station_id"], r["district_label"])
            if k not in nst:
                code, _ = districts.resolve(state, r["district_label"], r["district_lgd"] or None)
                nst[k] = Station(k, r["station_name"] or r["station_id"], r["district_label"], code,
                                 mode_of(r["mode"]), _f(r["latitude"]) if not r["coord_flag"] else None,
                                 _f(r["longitude"]) if not r["coord_flag"] else None, r["agency"],
                                 r["quantity"], r["unit"])
    pairs = pair_stations(wst, nst)
    n_to_w = {nk: wk for wk, (nk, _) in pairs.items()}
    # pass 2: station-days
    acc: dict = defaultdict(Counter)                      # (district_code_or_label, mode) -> counters
    months: dict = defaultdict(lambda: {"wris": set(), "nwdp": set()})
    units: dict = defaultdict(lambda: {"wris": Counter(), "nwdp": Counter()})
    ranges: dict = defaultdict(lambda: {"wris": [None, None], "nwdp": [None, None]})

    def dkey(st: Station):
        return (st.lgd or f"UNRESOLVED:{st.district}", st.mode)

    def rng(k, src, d):
        r = ranges[k][src]
        r[0] = d if r[0] is None or d < r[0] else r[0]
        r[1] = d if r[1] is None or d > r[1] else r[1]

    diff_examples: list = []
    for y in years:
        W: dict = defaultdict(dict)
        for r in wris_iter(y):
            k = (r.get("agencyName") or "", r.get("stationCode") or r.get("stationName") or "")
            t = str(r.get("dataTime"))
            v = _f(r.get("dataValue"))
            if v is None:
                continue
            W[(k, t[:10])][t[11:16]] = v
        N: dict = defaultdict(dict)
        for r in nwdp_iter(y):
            k = (r["agency"], r["station_id"], r["district_label"])
            v = _f(r["value"])
            if v is not None:
                N[(k, r["obs_date"])][r["obs_time"]] = v
        for (wk, d), times in W.items():
            st = wst[wk]
            key = dkey(st)
            months[key]["wris"].add(d[:7])
            units[key]["wris"][st.unit] += 1
            rng(key, "wris", d)
            acc[key]["wris_station_days"] += 1
            acc[key]["wris_records"] += len(times)
            pair = pairs.get(wk)
            if not pair:
                acc[key]["wris_only_station_days_unpaired_station"] += 1
                continue
            other = N.get((pair[0], d))
            if not other:
                acc[key]["wris_only_station_days_paired_station"] += 1
                continue
            acc[key]["both_station_days"] += 1
            acc[key][f"both_station_days_{pair[1]}"] += 1
            for tm, v in times.items():
                if tm in other:
                    if abs(other[tm] - v) <= VALUE_TOL:
                        acc[key]["same_timestamp_same_value"] += 1
                        continue
                    acc[key]["same_timestamp_different_value"] += 1
                    if abs(other[tm] + v) <= VALUE_TOL:
                        acc[key]["same_timestamp_opposite_sign"] += 1
                    if len(diff_examples) < 50:
                        ns = nst[pair[0]]
                        diff_examples.append({
                            "date": d, "time": tm, "mode": st.mode, "pair_rule": pair[1],
                            "wris_station": st.name, "wris_agency": st.agency, "wris_lat": st.lat,
                            "wris_lon": st.lon, "wris_value": v, "nwdp_station": ns.name, "nwdp_agency": ns.agency,
                            "nwdp_lat": ns.lat, "nwdp_lon": ns.lon, "nwdp_value": other[tm]})
        for (nk, d), times in N.items():
            st = nst[nk]
            wk = n_to_w.get(nk)
            key = dkey(wst[wk]) if wk else dkey(st)
            months[key]["nwdp"].add(d[:7])
            units[key]["nwdp"][st.unit] += 1
            rng(key, "nwdp", d)
            acc[key]["nwdp_station_days"] += 1
            acc[key]["nwdp_records"] += len(times)
            if not wk:
                acc[key]["nwdp_only_station_days_unpaired_station"] += 1
            elif (wk, d) not in W:
                acc[key]["nwdp_only_station_days_paired_station"] += 1
        del W, N
    # station counts per district/mode
    for st in wst.values():
        acc[dkey(st)]["wris_stations"] += 1
        if st.key in pairs:
            acc[dkey(st)]["paired_stations"] += 1
    for st in nst.values():
        k = dkey(wst[n_to_w[st.key]]) if st.key in n_to_w else dkey(st)
        acc[k]["nwdp_stations"] += 1
    expected = months_between(target_start, snapshot_day)
    rows, gaps = [], []
    names = districts.names(state)
    for (dc, mode), c in sorted(acc.items()):
        mw, mn = months[(dc, mode)]["wris"], months[(dc, mode)]["nwdp"]
        rows.append({
            "dataset": kind, "state": state, "lgd_district_code": dc if not dc.startswith("UNRESOLVED") else "",
            "district": names.get(dc, dc.replace("UNRESOLVED:", "")), "mode": mode,
            "nwdp_stations": c["nwdp_stations"], "wris_stations": c["wris_stations"],
            "paired_stations": c["paired_stations"], "nwdp_records": c["nwdp_records"],
            "wris_records": c["wris_records"], "nwdp_station_days": c["nwdp_station_days"],
            "wris_station_days": c["wris_station_days"], "both_station_days": c["both_station_days"],
            "both_station_days_coord_paired": c["both_station_days_COORD"],
            "both_station_days_name_paired_uncertain": c["both_station_days_NAME_SAME_DISTRICT_UNCERTAIN"],
            "nwdp_only_station_days": c["nwdp_only_station_days_unpaired_station"]
            + c["nwdp_only_station_days_paired_station"],
            "wris_only_station_days": c["wris_only_station_days_unpaired_station"]
            + c["wris_only_station_days_paired_station"],
            "same_timestamp_same_value": c["same_timestamp_same_value"],
            "same_timestamp_different_value": c["same_timestamp_different_value"],
            "same_timestamp_opposite_sign": c["same_timestamp_opposite_sign"],
            "nwdp_first": ranges[(dc, mode)]["nwdp"][0], "nwdp_last": ranges[(dc, mode)]["nwdp"][1],
            "wris_first": ranges[(dc, mode)]["wris"][0], "wris_last": ranges[(dc, mode)]["wris"][1],
            "nwdp_units": ";".join(units[(dc, mode)]["nwdp"]), "wris_units": ";".join(units[(dc, mode)]["wris"]),
            "months_nwdp": len(mn), "months_wris": len(mw), "months_both": len(mn & mw),
            "months_only_wris": len(mw - mn), "months_only_nwdp": len(mn - mw),
            "months_neither": len(set(expected) - mn - mw), "months_expected": len(expected)})
        gaps.append({"state": state, "district": names.get(dc, dc), "lgd_district_code": dc, "mode": mode,
                     "months_in_wris_not_nwdp": sorted(mw - mn), "months_in_neither": sorted(set(expected) - mn - mw)})
    pair_rules = Counter(rule for _, rule in pairs.values())
    return {"rows": rows, "gaps": gaps, "pairs": dict(pair_rules), "wris_stations": len(wst),
            "value_difference_examples": diff_examples,
            "nwdp_stations": len(nst), "wris_pages": len(wfiles),
            "unresolved_districts": sorted({d for d, _ in acc if d.startswith("UNRESOLVED")})}
