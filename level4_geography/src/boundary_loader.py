"""Boundary layers: stored Esri JSON pages -> features, exact Web Mercator -> WGS84 conversion, geometry checks.

No geometry library is installed in the project environment (and the collectors' environment is not changed), so
this module works in pure Python:
- EPSG:3857 -> EPSG:4326 uses the closed-form inverse spherical Mercator (exact for this projection);
- Esri rings are grouped into polygons by orientation (Esri outer rings are clockwise) and hole containment;
- checks: geometry present, rings closed, >= 4 points, non-zero ring area, finite coordinates, coordinates inside
  India's extent, orphan holes, duplicate identifiers and duplicate geometries.
  Self-intersection and polygon overlap are NOT tested (needs a geometry library) and are reported as such.
Original pages are never modified; GeoJSON analysis copies are written separately.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

R = 6378137.0
INDIA_EXTENT = (68.0, 6.0, 98.0, 37.5)      # lon_min, lat_min, lon_max, lat_max (generous)


def merc_to_wgs84(x: float, y: float) -> tuple[float, float]:
    lon = math.degrees(x / R)
    lat = math.degrees(2.0 * math.atan(math.exp(y / R)) - math.pi / 2.0)
    return lon, lat


def signed_area(ring: list) -> float:
    """Shoelace area; > 0 counter-clockwise (y up)."""
    s = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        s += x1 * y2 - x2 * y1
    return s / 2.0


def point_in_ring(pt, ring) -> bool:
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-300) + x1:
            inside = not inside
    return inside


def load_layer_features(layer_dir: Path) -> tuple[list[dict], list[dict]]:
    """Features of all stored pages under layer_dir/<state>/features_*.json, with the source page of each."""
    feats, pages = [], []
    for p in sorted(x for x in layer_dir.glob("*/features_*.json") if not x.name.endswith(".meta.json")):
        body = p.read_bytes()
        j = json.loads(body)
        sr = (j.get("spatialReference") or {})
        pages.append({"file": p, "sha256": hashlib.sha256(body).hexdigest(), "features": len(j.get("features", [])),
                      "wkid": sr.get("latestWkid") or sr.get("wkid"), "geometryType": j.get("geometryType")})
        for f in j.get("features", []):
            feats.append({"attributes": f.get("attributes", {}), "geometry": f.get("geometry"),
                          "source_page": p, "wkid": sr.get("latestWkid") or sr.get("wkid")})
    return feats, pages


def esri_polygon_to_geojson(geom: dict | None, wkid) -> tuple[dict | None, list[str]]:
    """Esri polygon (native CRS) -> GeoJSON Polygon/MultiPolygon in EPSG:4326, plus check flags."""
    flags = []
    if not geom or not geom.get("rings"):
        return None, ["GEOMETRY_MISSING_OR_EMPTY"]
    if wkid not in (3857, 102100, 102113, 900913):
        return None, [f"UNSUPPORTED_CRS_{wkid}"]
    outers, holes = [], []
    for ring in geom["rings"]:
        if any(not (isinstance(c, (list, tuple)) and len(c) >= 2 and all(map(math.isfinite, c[:2]))) for c in ring):
            flags.append("NON_FINITE_COORDINATE")
            continue
        if len(ring) < 4:
            flags.append("RING_FEWER_THAN_4_POINTS")
            continue
        if ring[0][:2] != ring[-1][:2]:
            flags.append("RING_NOT_CLOSED")
            ring = ring + [ring[0]]
        a = signed_area([c[:2] for c in ring])
        if a == 0:
            flags.append("ZERO_AREA_RING")
            continue
        ll = [list(merc_to_wgs84(c[0], c[1])) for c in ring]
        (outers if a < 0 else holes).append(ll)          # Esri: outer rings clockwise
    if not outers:
        return None, flags + ["NO_OUTER_RING"]
    polys = [[o] for o in outers]
    for h in holes:
        host = next((p for p in polys if point_in_ring(h[0], p[0])), None)
        if host is None:
            flags.append("HOLE_WITHOUT_CONTAINING_OUTER_RING")
            continue
        host.append(h)
    # RFC 7946 orientation: outer counter-clockwise, holes clockwise
    for p in polys:
        p[0] = p[0] if signed_area(p[0]) > 0 else p[0][::-1]
        for i in range(1, len(p)):
            p[i] = p[i] if signed_area(p[i]) < 0 else p[i][::-1]
    lons = [c[0] for p in polys for r in p for c in r]
    lats = [c[1] for p in polys for r in p for c in r]
    if min(lons) < INDIA_EXTENT[0] or max(lons) > INDIA_EXTENT[2] or min(lats) < INDIA_EXTENT[1] or max(lats) > INDIA_EXTENT[3]:
        flags.append("COORDINATES_OUTSIDE_INDIA_EXTENT")
    g = {"type": "Polygon", "coordinates": polys[0]} if len(polys) == 1 else {"type": "MultiPolygon", "coordinates": polys}
    return g, sorted(set(flags))


def geometry_hash(geom: dict | None) -> str | None:
    if geom is None:
        return None
    return hashlib.sha256(json.dumps(geom.get("rings"), separators=(",", ":")).encode()).hexdigest()[:16]


def bbox(g: dict) -> list[float]:
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    xs = [c[0] for p in polys for r in p for c in r]
    ys = [c[1] for p in polys for r in p for c in r]
    return [min(xs), min(ys), max(xs), max(ys)]


def vertex_count(g: dict | None) -> int:
    if g is None:
        return 0
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    return sum(len(r) for p in polys for r in p)


def write_geojson(path: Path, features: list[dict], meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"type":"FeatureCollection","name":' + json.dumps(path.stem) + ',"aquaviz_metadata":'
                 + json.dumps(meta, ensure_ascii=False) + ',"features":[\n')
        for i, f in enumerate(features):
            fh.write(("," if i else "") + json.dumps(f, ensure_ascii=False, separators=(",", ":")) + "\n")
        fh.write("]}\n")


def polygons_of(g: dict) -> list:
    return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]


def contains(g: dict, pt) -> bool:
    return any(point_in_ring(pt, p[0]) and not any(point_in_ring(pt, h) for h in p[1:]) for p in polygons_of(g))


def representative_point(g: dict):
    """Area centroid of the largest outer ring, used only if it lies inside the polygon (else None)."""
    big = max(polygons_of(g), key=lambda p: abs(signed_area(p[0])))[0]
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(big, big[1:]):
        c = x1 * y2 - x2 * y1
        a, cx, cy = a + c, cx + (x1 + x2) * c, cy + (y1 + y2) * c
    if a == 0:
        return None
    pt = (cx / (3 * a), cy / (3 * a))
    return pt if contains(g, pt) else None
