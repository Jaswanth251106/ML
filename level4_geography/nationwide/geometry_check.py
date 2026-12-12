"""Geometry validity of the converted Bharat Maps polygons (run with .venv_geo, which has shapely; read only).

    .venv_geo\\Scripts\\python.exe -B level4_geography\\nationwide\\geometry_check.py

For every feature of processed/nationwide/boundaries/<layer>/<state>.geojson (one feature per line): shapely validity
and reason, geodesic-free planar area in km2 (equal-area approximation via cos(lat)), and for blocks the share of the
2017 block polygon inside the current district polygon that carries the block's 2017 district LGD code. Writes
audit/geometry_nationwide/geometry_validity.csv. Nothing is repaired in place.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

from shapely.geometry import shape
from shapely.validation import explain_validity, make_valid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from collection_parallel.procs import free_ram_mib  # noqa: E402  (the collectors' own measure)

START_MIB, ABORT_MIB = 1300, 1150   # same thresholds as the label re-verification and the build


def ram_check(where: str, start: bool = False) -> None:
    a, need = free_ram_mib(), (START_MIB if start else ABORT_MIB)
    if a is not None and a < need:
        raise MemoryError(f"RAM guard at {where}: {a:.0f} MiB available < {need} MiB; deferred")


CFG = json.loads((ROOT / "config" / "geography_nationwide_config.json").read_text(encoding="utf-8"))
BASE = ROOT / CFG["storage"]["processed_dir"] / "boundaries"


def features(path: Path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip().lstrip(",")
            if line.startswith('{"type": "Feature"') or line.startswith('{"type":"Feature"'):
                yield json.loads(line)


def km2(g) -> float:
    c = g.centroid
    return abs(g.area) * (111.32 ** 2) * math.cos(math.radians(c.y))


def main() -> int:
    out = []
    ram_check("start", start=True)
    for state_file in sorted((BASE / "BM_DISTRICT_CURRENT").glob("*.geojson")):
        ram_check(state_file.name)
        dist = {}
        for ft in features(state_file):
            g = shape(ft["geometry"])
            ok = g.is_valid
            code = ft["properties"].get("dist_lgd")
            out.append({"layer_id": "BM_DISTRICT_CURRENT", "state_file": state_file.name, "code": code,
                        "valid": "YES" if ok else "NO", "reason": "" if ok else explain_validity(g),
                        "area_km2": round(km2(g), 2), "share_inside_district_pct": ""})
            dist[code] = g if ok else make_valid(g)
        bf = BASE / "BM_BLOCK_2017" / state_file.name
        if bf.is_file():
            for ft in features(bf):
                g = shape(ft["geometry"])
                ok = g.is_valid
                gv = g if ok else make_valid(g)
                d = dist.get(ft["properties"].get("Dist_LGD"))
                share = round(100 * gv.intersection(d).area / gv.area, 2) if d is not None and gv.area > 0 else ""
                out.append({"layer_id": "BM_BLOCK_2017", "state_file": bf.name, "code": ft["properties"].get("block_lgd"),
                            "valid": "YES" if ok else "NO", "reason": "" if ok else explain_validity(g),
                            "area_km2": round(km2(g), 2), "share_inside_district_pct": share})
        sf = BASE / "BM_SUBDISTRICT_KARNATAKA" / state_file.name
        if sf.is_file():
            for ft in features(sf):
                g = shape(ft["geometry"])
                ok = g.is_valid
                gv = g if ok else make_valid(g)
                d = dist.get(ft["properties"].get("Dist_LGD"))
                share = round(100 * gv.intersection(d).area / gv.area, 2) if d is not None and gv.area > 0 else ""
                out.append({"layer_id": "BM_SUBDISTRICT_KARNATAKA", "state_file": sf.name,
                            "code": ft["properties"].get("Subdt_LGD"),
                            "valid": "YES" if ok else "NO", "reason": "" if ok else explain_validity(g),
                            "area_km2": round(km2(g), 2), "share_inside_district_pct": share})
        print(state_file.name, len(out), flush=True)
    p = ROOT / CFG["storage"]["audit_dir"] / "geometry_validity.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} features -> {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
