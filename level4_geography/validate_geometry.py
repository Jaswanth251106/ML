"""Geometry validation of the M7 boundary layers with Shapely and pyproj (offline, read-only on all inputs).

Runs ONLY in the isolated environment .venv_geo (shapely, pyproj); the collectors' .venv is not touched:

  .venv_geo\\Scripts\\python.exe -B level4_geography\\validate_geometry.py

Checks per feature: geometry present, type, CRS (the stored EPSG:3857 source vertices are re-projected with pyproj
and compared with the M7 conversion), ring closure, vertex count, validity with the GEOS reason (self-intersection,
ring self-intersection, too few points, ...), empty, geodesic area (WGS84 ellipsoid), zero area, duplicate geometry,
duplicate identifier. Per layer: overlaps between features (geodesic overlap area). Across layers: block within its
district (current district of the block's LGD district code) and district within state.
Nothing is overwritten. Invalid features are repaired (shapely.make_valid, method 'structure') into separate derived
files under data/processed/geography/derived_repaired/, with every operation and the area change recorded.
Outputs: data/audit/m7/geometry_validity_report.csv, geometry_overlaps.csv, geometry_containment.csv,
geometry_repairs.csv, geometry_validation_summary.json.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyproj
import shapely
from shapely.geometry import shape, mapping
from shapely.strtree import STRtree
from shapely.validation import explain_validity

ROOT = Path(__file__).resolve().parents[1]
GEO = ROOT / "data/processed/geography"
RAW = ROOT / "data/raw/geography/official_boundaries/bharatmaps"
AUDIT = ROOT / "data/audit/m7"
DERIVED = GEO / "derived_repaired"
GEOD = pyproj.Geod(ellps="WGS84")
R = 6378137.0
OVERLAP_MIN_KM2 = 0.01          # below this an "overlap" is digitising noise along a shared edge

LAYERS = {
    "BM_STATE_CURRENT": (GEO / "state_boundaries/bm_state_current_4326.geojson", "State_LGD"),
    "BM_DISTRICT_CURRENT": (GEO / "district_boundaries/bm_district_current_4326.geojson", "dist_lgd"),
    "BM_DISTRICT_2017": (GEO / "district_boundaries/bm_district_2017_4326.geojson", "Dist_LGD"),
    "BM_BLOCK_2017": (GEO / "block_boundaries/bm_block_2017_4326.geojson", "block_lgd"),
}


def merc_to_wgs84(x, y):
    return math.degrees(x / R), math.degrees(2.0 * math.atan(math.exp(y / R)) - math.pi / 2.0)


def read_features(path: Path) -> list[dict]:
    feats = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().rstrip(",")
            if line.startswith(",{"):
                line = line[1:]
            if line.startswith('{"type":"Feature"'):
                feats.append(json.loads(line))
    return feats


def geod_area_km2(g) -> float:
    if g is None or g.is_empty:
        return 0.0
    a, _ = GEOD.geometry_area_perimeter(g)
    return abs(a) / 1e6


def crs_check(layer_id: str) -> dict:
    """Re-project every stored source vertex (EPSG:3857) with pyproj and compare with the M7 closed-form inverse."""
    tr = pyproj.Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    n, worst, wkids = 0, 0.0, Counter()
    for p in sorted(x for x in (RAW / layer_id).glob("*/features_*.json") if not x.name.endswith(".meta.json")):
        j = json.loads(p.read_bytes())
        sr = j.get("spatialReference") or {}
        wkids[sr.get("latestWkid") or sr.get("wkid")] += 1
        xs, ys = [], []
        for f in j.get("features", []):
            for ring in (f.get("geometry") or {}).get("rings", []):
                for c in ring:
                    xs.append(c[0])
                    ys.append(c[1])
        if not xs:
            continue
        lon, lat = tr.transform(xs, ys)
        for x, y, a, b in zip(xs, ys, lon, lat):
            m = merc_to_wgs84(x, y)
            worst = max(worst, abs(m[0] - a), abs(m[1] - b))
        n += len(xs)
    return {"layer_id": layer_id, "source_wkids": {str(k): v for k, v in wkids.items()}, "vertices_compared": n,
            "max_abs_difference_deg": worst, "max_difference_m_approx": worst * 111320,
            "result": "PASS" if n and worst < 1e-9 and set(wkids) <= {3857, 102100} else "FAIL"}


def ring_closure(gj: dict) -> tuple[bool, int, int]:
    polys = [gj["coordinates"]] if gj["type"] == "Polygon" else gj["coordinates"]
    closed = all(r[0] == r[-1] for p in polys for r in p)
    return closed, sum(len(r) for p in polys for r in p), sum(len(p) for p in polys)


def main() -> int:
    AUDIT.mkdir(parents=True, exist_ok=True)
    DERIVED.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    crs = [crs_check(lid) for lid in LAYERS]
    report, repairs, overlaps, contain = [], [], [], []
    geoms = {}                                    # layer -> list of (feature key, lgd code, shapely geom (valid))
    for lid, (path, idf) in LAYERS.items():
        feats = read_features(path)
        hashes = Counter()
        ids = Counter(str(f["properties"].get(idf)) for f in feats)
        rows, repaired = [], []
        for f in feats:
            pr = f["properties"]
            gj = f.get("geometry")
            key = f"{lid}:{pr.get('OBJECTID')}"
            code = pr.get(idf)
            name = (pr.get("block_name") or pr.get("dtname") or pr.get("D_Pan_Name") or pr.get("STNAME") or "")
            row = {"layer_id": lid, "feature_key": key, "objectid": pr.get("OBJECTID"), "state": pr.get("aquaviz_state"),
                   "name": name, "lgd_code": code, "geometry_present": "YES" if gj else "NO",
                   "geometry_type": gj["type"] if gj else "", "crs": "EPSG:4326 (from EPSG:3857)",
                   "crs_check": next(c["result"] for c in crs if c["layer_id"] == lid)}
            if not gj:
                row.update(validity="NO_GEOMETRY", status="GEOMETRY_MISSING")
                rows.append(row)
                continue
            closed, nv, nr = ring_closure(gj)
            g = shape(gj)
            valid = g.is_valid
            reason = "" if valid else explain_validity(g)
            area = geod_area_km2(g)                 # original rings as stored (also for invalid ones)
            h = hashlib.sha256(shapely.to_wkb(shapely.normalize(g))).hexdigest()[:16]
            hashes[h] += 1
            row.update({"rings_closed": "YES" if closed else "NO", "vertex_count": nv, "ring_count": nr,
                        "polygon_parts": len(getattr(g, "geoms", [g])), "is_empty": "YES" if g.is_empty else "NO",
                        "is_valid": "YES" if valid else "NO", "validity_reason": reason,
                        "self_intersection": "YES" if "Self-intersection" in reason or "Ring Self-intersection" in reason else "NO",
                        "geodesic_area_km2": round(area, 4), "zero_area": "YES" if area <= 0 else "NO",
                        "geometry_hash": h, "m7_flags": pr.get("aquaviz_geometry_flags") or ""})
            vg = g
            if not valid:
                vg = shapely.make_valid(g, method="structure", keep_collapsed=False)
                vg = shapely.union_all([p for p in getattr(vg, "geoms", [vg]) if p.geom_type in ("Polygon", "MultiPolygon")]) \
                    if vg.geom_type == "GeometryCollection" else vg
                a2 = geod_area_km2(vg)
                rep = {"layer_id": lid, "feature_key": key, "lgd_code": code, "name": name,
                       "validity_reason": reason, "operation": "shapely.make_valid(method='structure', "
                       "keep_collapsed=False); polygonal parts kept", "geometry_type_after": vg.geom_type,
                       "area_before_km2_original_rings": round(area, 4), "area_after_km2": round(a2, 4),
                       "area_change_pct": round((a2 - area) / area * 100, 6) if area else "",
                       "is_valid_after": "YES" if vg.is_valid else "NO",
                       "derived_file": str((DERIVED / f"{lid.lower()}_repaired_4326.geojson").relative_to(ROOT))}
                repairs.append(rep)
                repaired.append({"type": "Feature", "geometry": mapping(vg),
                                 "properties": {**pr, "aquaviz_repair": rep["operation"],
                                                "aquaviz_original_validity": reason}})
            geoms.setdefault(lid, []).append((key, code, vg, name, pr))
            rows.append(row)
        for row in rows:
            flags = []
            if row["geometry_present"] == "NO":
                flags.append("GEOMETRY_MISSING")
            else:
                if row["rings_closed"] == "NO":
                    flags.append("RING_NOT_CLOSED")
                if row["is_empty"] == "YES":
                    flags.append("EMPTY")
                if row["zero_area"] == "YES":
                    flags.append("ZERO_AREA")
                if row["is_valid"] == "NO":
                    flags.append("INVALID:" + row["validity_reason"].split("[")[0].strip().replace(" ", "_").upper())
                if hashes[row["geometry_hash"]] > 1:
                    flags.append("DUPLICATE_GEOMETRY")
            if str(row["lgd_code"]) in ("0", "None", "") :
                flags.append("NO_LGD_CODE_IN_SOURCE")
            elif ids[str(row["lgd_code"])] > 1:
                flags.append("DUPLICATE_LGD_CODE")
            row["validity_flags"] = ";".join(flags)
            row["status"] = ("VALID" if not [x for x in flags if x != "NO_LGD_CODE_IN_SOURCE"]
                             else "REPAIRED_COPY_AVAILABLE" if row.get("is_valid") == "NO" else "FLAGGED")
        report += rows
        if repaired:
            with (DERIVED / f"{lid.lower()}_repaired_4326.geojson").open("w", encoding="utf-8", newline="\n") as fh:
                json.dump({"type": "FeatureCollection", "name": f"{lid.lower()}_repaired_4326",
                           "aquaviz_metadata": {"derived_from": str(path.relative_to(ROOT)), "created_utc": started,
                                                "note": "only features that were invalid; originals are unchanged; "
                                                        "see data/audit/m7/geometry_repairs.csv"},
                           "features": repaired}, fh, ensure_ascii=False)
    # overlaps within each layer
    for lid, items in geoms.items():
        tree = STRtree([g for _, _, g, _, _ in items])
        for i, (k1, c1, g1, n1, _) in enumerate(items):
            for j in tree.query(g1, predicate="intersects"):
                if j <= i:
                    continue
                k2, c2, g2, n2, _ = items[j]
                inter = g1.intersection(g2)
                a = geod_area_km2(inter) if inter.geom_type in ("Polygon", "MultiPolygon", "GeometryCollection") else 0.0
                if a >= OVERLAP_MIN_KM2:
                    small = min(geod_area_km2(g1), geod_area_km2(g2))
                    overlaps.append({"layer_id": lid, "feature_a": k1, "name_a": n1, "lgd_a": c1, "feature_b": k2,
                                     "name_b": n2, "lgd_b": c2, "overlap_km2": round(a, 4),
                                     "overlap_pct_of_smaller": round(a / small * 100, 4) if small else "",
                                     "assessment": "SIGNIFICANT_OVERLAP" if small and a / small > 0.01 else
                                     "MINOR_EDGE_OVERLAP"})
    # containment: block (2017) in the current district of its LGD district code; district in state
    dist = {str(c): (k, g, n) for k, c, g, n, _ in geoms["BM_DISTRICT_CURRENT"]}
    state = {str(c): (k, g, n) for k, c, g, n, _ in geoms["BM_STATE_CURRENT"]}
    for k, c, g, n, pr in geoms["BM_BLOCK_2017"]:
        d = dist.get(str(pr.get("Dist_LGD")))
        a = geod_area_km2(g)
        if not d:
            contain.append({"child_layer": "BM_BLOCK_2017", "child": k, "child_name": n, "child_lgd": c,
                            "parent_layer": "BM_DISTRICT_CURRENT", "parent_lgd": pr.get("Dist_LGD"), "parent_name": "",
                            "share_inside_pct": "", "result": "PARENT_POLYGON_NOT_FOUND"})
            continue
        share = geod_area_km2(g.intersection(d[1])) / a * 100 if a else 0
        contain.append({"child_layer": "BM_BLOCK_2017", "child": k, "child_name": n, "child_lgd": c,
                        "parent_layer": "BM_DISTRICT_CURRENT", "parent_lgd": pr.get("Dist_LGD"), "parent_name": d[2],
                        "share_inside_pct": round(share, 3),
                        "result": "WITHIN" if share >= 99 else "MOSTLY_WITHIN" if share >= 90 else
                        "PARTLY_WITHIN_DISTRICT_REORGANISED_OR_MISMATCH" if share >= 1 else "OUTSIDE"})
    for k, c, g, n, pr in geoms["BM_DISTRICT_CURRENT"]:
        s = state.get(str(pr.get("state_lgd")))
        a = geod_area_km2(g)
        share = geod_area_km2(g.intersection(s[1])) / a * 100 if s and a else 0
        contain.append({"child_layer": "BM_DISTRICT_CURRENT", "child": k, "child_name": n, "child_lgd": c,
                        "parent_layer": "BM_STATE_CURRENT", "parent_lgd": pr.get("state_lgd"),
                        "parent_name": s[2] if s else "", "share_inside_pct": round(share, 3),
                        "result": "WITHIN" if share >= 99 else "MOSTLY_WITHIN" if share >= 90 else "PARTLY_WITHIN"})

    def write(name, rows):
        cols = []
        for r in rows:
            cols += [k for k in r if k not in cols]
        with (AUDIT / name).open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols or ["none"])
            w.writeheader()
            w.writerows(rows)

    write("geometry_validity_report.csv", report)
    write("geometry_overlaps.csv", overlaps)
    write("geometry_containment.csv", contain)
    write("geometry_repairs.csv", repairs)
    summary = {"generated_utc": started, "environment": {"python": sys.version.split()[0], "shapely": shapely.__version__,
               "geos": shapely.geos_version_string, "pyproj": pyproj.__version__, "proj": pyproj.proj_version_str,
               "venv": ".venv_geo (isolated; the collectors' .venv unchanged)"},
               "crs_checks": crs,
               "features_by_layer_status": {lid: dict(Counter(r["status"] for r in report if r["layer_id"] == lid))
                                            for lid in LAYERS},
               "validity_flags": dict(Counter(f for r in report for f in r["validity_flags"].split(";") if f)),
               "overlaps": dict(Counter((o["layer_id"] + "|" + o["assessment"]) for o in overlaps)),
               "containment": dict(Counter(c["child_layer"] + "|" + c["result"] for c in contain)),
               "repairs": len(repairs), "overlap_threshold_km2": OVERLAP_MIN_KM2}
    (AUDIT / "geometry_validation_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
