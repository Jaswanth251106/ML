"""Read-only geographic references (M7 outputs) for identity checks: pilot-state polygons and LGD districts.

Pure Python (no shapely in the collectors' .venv): ray-casting point-in-polygon with bounding-box filters.
Only the polygons present locally are used (the four pilot states); elsewhere the result is UNKNOWN.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path


def name_key(s: str | None) -> str:
    s = (s or "").lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "", s)


class StatePolygons:
    def __init__(self, path: Path):
        self.states: list[tuple[str, tuple, list]] = []
        if not path.is_file():
            return
        doc = json.loads(path.read_text(encoding="utf-8"))
        for f in doc.get("features", []):
            name = f["properties"].get("aquaviz_state") or f["properties"].get("STNAME")
            g = f["geometry"]
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            xs = [x for poly in polys for ring in poly for x, _ in ring]
            ys = [y for poly in polys for ring in poly for _, y in ring]
            self.states.append((name, (min(xs), min(ys), max(xs), max(ys)), polys))

    @property
    def covered(self) -> set[str]:
        return {s for s, _, _ in self.states}

    @staticmethod
    def _in_ring(x: float, y: float, ring) -> bool:
        inside, j = False, len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-300) + xi:
                inside = not inside
            j = i
        return inside

    def locate(self, lat: float, lon: float) -> str | None:
        for name, (x0, y0, x1, y1), polys in self.states:
            if not (x0 <= lon <= x1 and y0 <= lat <= y1):
                continue
            for poly in polys:
                if self._in_ring(lon, lat, poly[0]) and not any(self._in_ring(lon, lat, h) for h in poly[1:]):
                    return name
        return None


class Districts:
    """LGD districts of the states present in the M7 crosswalk, keyed by state and normalized name."""

    def __init__(self, lgd_csv: Path, wris_crosswalk: Path | None = None):
        self.by_name: dict[tuple[str, str], dict] = {}
        self.by_code: dict[str, dict] = {}
        self.states: set[str] = set()
        if lgd_csv.is_file():
            with open(lgd_csv, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    self.states.add(r["state"])
                    self.by_code[r["lgd_district_code"]] = r
                    names = [r["district_name"]] + [n.split("[")[0].strip() for n in
                                                    (r.get("alternate_official_names") or "").split(";") if n.strip()]
                    for n in names:
                        self.by_name.setdefault((r["state"], name_key(n)), r)
        if wris_crosswalk and wris_crosswalk.is_file():
            with open(wris_crosswalk, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    if r.get("match_status") == "MATCHED" and r.get("lgd_district_code") in self.by_code:
                        self.by_name.setdefault((r["state"], name_key(r["india_wris_district_name"])),
                                                self.by_code[r["lgd_district_code"]])

    def resolve(self, state: str, district_label: str, lgd_code: str | None = None) -> tuple[str | None, str]:
        """(lgd_district_code, rule) or (None, reason)."""
        if state not in self.states:
            return None, "STATE_NOT_IN_LOCAL_LGD_REFERENCE"
        if lgd_code and lgd_code in self.by_code and self.by_code[lgd_code]["state"] == state:
            nm = self.by_code[lgd_code]["district_name"]
            if name_key(nm) == name_key(district_label) or not district_label:
                return lgd_code, "SOURCE_LGD_CODE_AND_NAME"
            r = self.by_name.get((state, name_key(district_label)))
            if r and r["lgd_district_code"] == lgd_code:
                return lgd_code, "SOURCE_LGD_CODE_AND_ALTERNATE_NAME"
            return lgd_code, "SOURCE_LGD_CODE_NAME_DIFFERS"
        r = self.by_name.get((state, name_key(district_label)))
        if r:
            return r["lgd_district_code"], "NAME_MATCH"
        return None, "UNRESOLVED_DISTRICT_NAME"

    def names(self, state: str) -> dict[str, str]:
        return {c: r["district_name"] for c, r in self.by_code.items() if r["state"] == state}
