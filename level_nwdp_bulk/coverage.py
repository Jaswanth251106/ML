"""Coverage of the normalized NWDP observations (from the rows actually present, never from file titles).

Reads only the partitions of the latest processed version of each resource. Produces per state-label and
observation type: rows, distinct dates, first/last date, years, months, stations, agencies, districts
(resolved to LGD where a local reference exists), coordinate flags and coordinate/label disagreements, and
records repeated identically across different resources (possible duplicate publications).
"""
from __future__ import annotations

import csv
import re
import gzip
import hashlib
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .catalogue import STATES_UTS, ALIASES
from .geo import Districts, StatePolygons, name_key


def canonical_state(label: str) -> str | None:
    """Canonical state/UT for a source label; None for regions, the country, or unknown labels."""
    lab = re.sub(r"\(\s*ut\s*\)\s*$", "", (label or "").strip(), flags=re.I)
    if ":" in lab:                                    # IMD 'REGION : ...' / 'COUNTRY : INDIA' aggregates
        return None
    k = name_key(lab)
    if k == "chhatisgarh":
        return "Chhattisgarh"
    if k in ("dadraandnagarhavelianddamananddiu", "dadranagarhavelianddamananddiu"):
        return "Dadra And Nagar Haveli And Daman And Diu"
    for s in STATES_UTS:
        if name_key(s) == k:
            return s
    for a, s in ALIASES.items():
        if name_key(a) == k:
            return s
    if k in ("andamanandnicobar", "andamannicobar", "andamannicobarislands"):
        return "Andaman And Nicobar Islands"
    if k in ("dadranagarhaveli", "damananddiu", "dadraandnagarhaveli", "dnhanddd"):
        return "Dadra And Nagar Haveli And Daman And Diu"
    if k in ("jammuandkashmir", "jammukashmir"):
        return "Jammu And Kashmir"
    if k in ("nctofdelhi", "delhinct"):
        return "Delhi"
    return None


def iter_rows(paths: list[Path]):
    for p in paths:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
            yield from csv.DictReader(fh)


class Agg:
    def __init__(self):
        self.rows = 0
        self.dates: set[str] = set()
        self.months: set[str] = set()
        self.stations: set[tuple] = set()
        self.agencies: Counter = Counter()
        self.districts: Counter = Counter()
        self.resources: set[str] = set()
        self.freq: set[str] = set()
        self.units: Counter = Counter()
        self.coord: Counter = Counter()
        self.first = self.last = None

    def add(self, r: dict) -> None:
        self.rows += 1
        d = r["obs_date"]
        self.dates.add(d)
        self.months.add(d[:7])
        self.stations.add((r["agency"], r["station_id"], r["district_label"]))
        self.agencies[r["agency"]] += 1
        self.districts[r["district_label"]] += 1
        self.resources.add(r["resource_id"])
        self.freq.add(r["frequency"])
        self.units[f"{r['unit']} ({r['unit_source']})"] += 1
        self.coord[r["coord_flag"] or "OK"] += 1
        self.first = d if self.first is None or d < self.first else self.first
        self.last = d if self.last is None or d > self.last else self.last


def months_between(a: date, b: date) -> list[str]:
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def coverage(kind: str, partitions: list[Path], target_start: date, today: date, polygons: StatePolygons,
             districts: Districts) -> dict:
    by_type: dict[tuple, Agg] = defaultdict(Agg)
    by_year: dict[tuple, Agg] = defaultdict(Agg)
    station_pts: dict[tuple, tuple] = {}
    lgd_hits: dict[tuple, Counter] = defaultdict(Counter)
    for r in iter_rows(partitions):
        st = r["state_label"]
        key = (st, r["observation_type"])
        by_type[key].add(r)
        by_year[(st, r["observation_type"], r["obs_date"][:4])].add(r)
        skey = (st, r["agency"], r["station_id"], r["district_label"])
        if skey not in station_pts and not r["coord_flag"]:
            try:
                station_pts[skey] = (float(r["latitude"]), float(r["longitude"]))
            except ValueError:
                pass
        cs = canonical_state(st)
        if cs in districts.states:
            code, rule = districts.resolve(cs, r["district_label"], r["district_lgd"] or None)
            lgd_hits[(st, r["observation_type"])][(code or "", r["district_label"], rule)] += 1
    # coordinates vs labelled state (only where local polygons exist)
    coord_check: dict[str, Counter] = defaultdict(Counter)
    mismatches = []
    for (st, ag, sid, dist), (lat, lon) in station_pts.items():
        cs = canonical_state(st)
        if not polygons.states:
            coord_check[st]["UNKNOWN_NO_POLYGONS"] += 1
            continue
        loc = polygons.locate(lat, lon)
        if cs in polygons.covered:
            if loc == cs:
                coord_check[st]["INSIDE_LABELLED_STATE"] += 1
            else:
                coord_check[st]["OUTSIDE_LABELLED_STATE"] += 1
                mismatches.append({"state_label": st, "agency": ag, "station_id": sid, "district_label": dist,
                                   "latitude": lat, "longitude": lon, "located_in_pilot_state": loc or ""})
        elif loc:
            coord_check[st]["INSIDE_A_PILOT_STATE_BUT_LABELLED_OTHER"] += 1
            mismatches.append({"state_label": st, "agency": ag, "station_id": sid, "district_label": dist,
                               "latitude": lat, "longitude": lon, "located_in_pilot_state": loc})
        else:
            coord_check[st]["UNKNOWN_NO_LOCAL_POLYGON"] += 1
    rows = []
    for (st, ot), a in sorted(by_type.items()):
        exp = months_between(target_start, min(today, date.fromisoformat(a.last))) if a.last else []
        res = lgd_hits.get((st, ot), Counter())
        resolved = {k[0] for k in res if k[0]}
        unresolved = sorted({k[1] for k in res if not k[0]})
        cs = canonical_state(st)
        all_d = districts.names(cs) if cs in districts.states else {}
        rows.append({
            "dataset": kind, "state_label": st, "canonical_state": cs or "UNRESOLVED_STATE_LABEL",
            "observation_type": ot, "rows": a.rows, "distinct_dates": len(a.dates), "earliest": a.first,
            "latest": a.last, "years": ";".join(sorted({d[:4] for d in a.months})),
            "months_with_data": len(a.months), "months_since_target_start_to_latest": len(exp),
            "stations": len(a.stations), "agencies": ";".join(f"{k}:{v}" for k, v in a.agencies.most_common()),
            "district_labels": len(a.districts),
            "lgd_districts_resolved": len(resolved) if all_d else "UNKNOWN (no local LGD reference)",
            "lgd_districts_in_state": len(all_d) if all_d else "UNKNOWN",
            "lgd_districts_missing": ";".join(sorted(v for c, v in all_d.items() if c not in resolved)) if all_d else "",
            "unresolved_district_labels": ";".join(unresolved),
            "frequencies": ";".join(sorted(x for x in a.freq if x)), "units": ";".join(a.units),
            "resources": len(a.resources),
            "coordinate_flags": ";".join(f"{k}:{v}" for k, v in sorted(a.coord.items())),
            "coordinate_vs_label": ";".join(f"{k}:{v}" for k, v in sorted(coord_check.get(st, {}).items())),
        })
    years = [{"dataset": kind, "state_label": st, "observation_type": ot, "year": y, "rows": a.rows,
              "distinct_dates": len(a.dates), "months_with_data": len(a.months), "stations": len(a.stations),
              "earliest": a.first, "latest": a.last}
             for (st, ot, y), a in sorted(by_year.items())]
    present = {canonical_state(r["state_label"]) for r in rows if r["rows"]}
    states = [{"dataset": kind, "state_or_ut": s, "status": "OBSERVATIONS_PRESENT" if s in present
               else "NO_OBSERVATIONS_IN_PROCESSED_FILES"} for s in STATES_UTS]
    return {"rows": rows, "years": years, "states": states, "coordinate_mismatches": mismatches,
            "unresolved_state_labels": sorted({r["state_label"] for r in rows
                                               if r["canonical_state"] == "UNRESOLVED_STATE_LABEL"})}


def cross_resource_duplicates(partition_dirs: list[Path], allowed: set[Path]) -> list[dict]:
    """Identical (station, date, time, value) records published in more than one resource, per partition."""
    out = []
    for d in partition_dirs:
        files = sorted(p for p in d.glob("*.csv.gz") if p in allowed)
        if len(files) < 2:
            continue
        first: dict[int, int] = {}
        pairs: Counter = Counter()
        for i, p in enumerate(files):
            for r in iter_rows([p]):
                h = int.from_bytes(hashlib.blake2b(
                    f"{r['station_id'].strip().upper()}|{r['obs_date']}|{r['obs_time']}|{r['value']}".encode(),
                    digest_size=8).digest(), "big")
                j = first.setdefault(h, i)
                if j != i:
                    pairs[(j, i)] += 1
        for (i, j), n in pairs.items():
            out.append({"partition": d.as_posix(), "resource_a": files[i].name.split("__")[0],
                        "resource_b": files[j].name.split("__")[0], "identical_records": n})
        del first
    return out
