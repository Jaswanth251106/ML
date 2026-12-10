"""Spatial alignment of stations to certified geography (runs in the isolated .venv_geo: shapely + STRtree).

Rules:
- coordinates are validated (numeric, finite, not 0/0, inside the India bounding box); CRS assumed EPSG:4326
  (config spatial.assumed_station_crs) because the source serves decimal degrees without a CRS field;
- a station is assigned to a block or district polygon only by point-in-polygon. A point within the edge
  tolerance of a polygon boundary is EDGE_AMBIGUOUS, a point inside two polygons is MULTIPLE_MATCH_AMBIGUOUS, a
  point inside none is OUTSIDE_ALL. None of these is ever assigned to the nearest polygon;
- a station whose distinct coordinate pairs fall in different polygons is COORD_INCONSISTENT and not assigned;
- a station without usable coordinates gets district membership only through its request district, resolved
  through the certified India-WRIS crosswalk keyed by (state, name) (cross-state duplicate names never collide),
  and never a block;
- block polygons are the LGD 2017 Bharat Maps layer (5 invalid polygons replaced by their documented repairs);
  district polygons are the current Bharat Maps layer. The boundary version is recorded on every assignment.
"""
from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path

try:
    from shapely.geometry import Point, shape
    from shapely.strtree import STRtree
    HAVE_SHAPELY = True
except ImportError:                                        # pragma: no cover - collectors' .venv has no shapely
    HAVE_SHAPELY = False

BLOCK_VERSION = "BM_BLOCK_2017 (LGD 2017 vintage, Bharat Maps)"
DISTRICT_VERSION = "BM_DISTRICT_CURRENT (Bharat Maps current)"


def norm_district(s) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", str(s or "").upper())).strip()


class DistrictResolver:
    """(state, district name[, India-WRIS id]) -> LGD district code, only through certified crosswalk rows."""

    def __init__(self, crosswalk_rows: list[dict], lgd_rows: list[dict]):
        self.by_id: dict[tuple[str, str], dict] = {}
        self.by_name: dict[tuple[str, str], set] = defaultdict(set)
        for r in crosswalk_rows:
            if r.get("corrected_match_status") != "CERTIFIED" or not r.get("corrected_lgd_district_code"):
                continue
            self.by_id[(r["state"], str(r["india_wris_district_id"]))] = r
            self.by_name[(r["state"], norm_district(r["india_wris_district_name"]))].add(r["corrected_lgd_district_code"])
        self.lgd_name: dict[tuple[str, str], set] = defaultdict(set)
        for r in lgd_rows:
            names = [r["district_name"]] + [x.split("[")[0] for x in (r.get("alternate_official_names") or "").split("|")]
            for n in names:
                if n.strip():
                    self.lgd_name[(r["state"], norm_district(n))].add(r["lgd_district_code"])

    def resolve(self, state: str, name: str, wris_id=None) -> tuple[str | None, str]:
        key = (state, norm_district(name))
        if wris_id not in (None, ""):
            r = self.by_id.get((state, str(wris_id)))
            if r is not None and norm_district(r["india_wris_district_name"]) == key[1]:
                return r["corrected_lgd_district_code"], "CROSSWALK_ID_AND_NAME"
        codes = self.by_name.get(key, set())
        if len(codes) == 1:
            return next(iter(codes)), "CROSSWALK_NAME_IN_STATE"
        if len(codes) > 1:
            return None, "AMBIGUOUS_CROSSWALK_NAME"
        codes = self.lgd_name.get(key, set())
        if len(codes) == 1:
            return next(iter(codes)), "LGD_OFFICIAL_NAME_IN_STATE"
        return None, ("AMBIGUOUS_LGD_NAME" if codes else "UNRESOLVED")


def load_csv(p: Path) -> list[dict]:
    with p.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class PolygonIndex:
    """STRtree over polygons with an id per polygon."""

    def __init__(self, items: list[tuple[str, object]], version: str):
        self.ids = [i for i, _ in items]
        self.geoms = [g for _, g in items]
        self.tree = STRtree(self.geoms) if self.geoms else None
        self.version = version

    def classify(self, lon: float, lat: float, tol_m: float) -> tuple[str, str | None, list[str]]:
        """-> (status, id or None, candidate ids). status INSIDE / EDGE_AMBIGUOUS / MULTIPLE_MATCH_AMBIGUOUS /
        OUTSIDE_ALL."""
        if self.tree is None:
            return "OUTSIDE_ALL", None, []
        pt = Point(lon, lat)
        # tolerance in degrees, conservative (the larger of the latitude and longitude scale)
        tol = tol_m / (111320.0 * max(0.1, math.cos(math.radians(lat))))
        near = [int(i) for i in self.tree.query(pt.buffer(tol))]
        inside = [i for i in near if self.geoms[i].covers(pt)]
        edge = [i for i in near if self.geoms[i].boundary.distance(pt) <= tol]
        cands = sorted({self.ids[i] for i in set(inside) | set(edge)})
        if len({self.ids[i] for i in inside}) > 1:
            return "MULTIPLE_MATCH_AMBIGUOUS", None, cands
        if edge:
            return "EDGE_AMBIGUOUS", None, cands
        if inside:
            return "INSIDE", self.ids[inside[0]], cands
        return "OUTSIDE_ALL", None, cands


def _features(p: Path) -> list[dict]:
    return json.loads(p.read_text(encoding="utf-8"))["features"]


def load_indexes(root: Path, cfg: dict) -> dict:
    if not HAVE_SHAPELY:
        raise RuntimeError("shapely is not available: run M8 with .venv_geo\\Scripts\\python.exe")
    P = cfg["paths"]
    repaired = {}
    rp = root / P["block_polygons_repaired"]
    if rp.is_file():
        for f in _features(rp):
            repaired[str(f["properties"]["block_lgd"])] = shape(f["geometry"])
    blocks, block_district, repairs_used = [], {}, []
    for f in _features(root / P["block_polygons"]):
        code = str(f["properties"]["block_lgd"])
        g = repaired.get(code)
        if g is not None:
            repairs_used.append(code)
        else:
            g = shape(f["geometry"])
        blocks.append((code, g))
        block_district[code] = str(f["properties"].get("Dist_LGD"))
    districts, district_state = [], {}
    for f in _features(root / P["district_polygons"]):
        code = str(f["properties"]["dist_lgd"])
        districts.append((code, shape(f["geometry"])))
        district_state[code] = f["properties"].get("aquaviz_state") or f["properties"].get("stname")
    states = []
    sp = root / P["state_polygons"]
    if sp.is_file():
        for f in _features(sp):
            states.append((f["properties"].get("aquaviz_state") or f["properties"].get("STNAME"), shape(f["geometry"])))
    return {"block": PolygonIndex(blocks, BLOCK_VERSION), "district": PolygonIndex(districts, DISTRICT_VERSION),
            "state": PolygonIndex(states, "BM_STATE_CURRENT"), "block_district_2017": block_district,
            "district_state": district_state, "repaired_blocks_used": sorted(repairs_used)}


def parse_coord(lat_text, lon_text, bbox) -> tuple[str, float | None, float | None]:
    if lat_text in (None, "") or lon_text in (None, ""):
        return "NO_COORDINATES", None, None
    try:
        lat, lon = float(lat_text), float(lon_text)
    except (TypeError, ValueError):
        return "INVALID_COORDINATES", None, None
    if not (math.isfinite(lat) and math.isfinite(lon)) or (lat == 0 and lon == 0):
        return "INVALID_COORDINATES", None, None
    if not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
        return "INVALID_COORDINATES", None, None
    return "VALID", lat, lon


def assign_station(st: dict, idx: dict, resolver: DistrictResolver, cfg: dict, source: str) -> dict:
    tol = float(cfg["spatial"]["edge_tolerance_m"])
    bbox = cfg["spatial"]["india_bbox"]
    out = {"source": source, "station_key": st["station_key"], "request_state": st.get("request_state"),
           "request_district": st.get("request_district"), "coord_status": None, "latitude": None, "longitude": None,
           "block_status": None, "block_lgd_code": None, "block_candidates": "", "block_boundary_version": None,
           "district_status": None, "district_polygon_lgd_code": None, "district_boundary_version": None,
           "request_district_lgd_code": None, "request_district_method": None,
           "district_lgd_code": None, "district_membership_source": None, "flags": list(st.get("flags", []))}
    rc, how = resolver.resolve(st.get("request_state") or "", st.get("request_district") or "",
                               st.get("request_district_id"))
    out["request_district_lgd_code"], out["request_district_method"] = rc, how
    coords = [c for c in st.get("coordinates", [])]
    parsed = [parse_coord(c[0], c[1], bbox) for c in coords]
    valid = [(lat, lon) for s, lat, lon in parsed if s == "VALID"]
    if not valid:
        out["coord_status"] = "INVALID_COORDINATES" if any(s == "INVALID_COORDINATES" for s, _, _ in parsed) \
            else "NO_COORDINATES"
    else:
        out["coord_status"] = "VALID" if len(valid) == 1 else "VALID_MULTIPLE_PAIRS"
        out["latitude"], out["longitude"] = valid[0]
        if len(valid) < len(parsed):
            out["flags"].append("SOME_COORDINATE_PAIRS_INVALID")
        bres = {idx["block"].classify(lon, lat, tol)[:2] for lat, lon in valid}
        dres = {idx["district"].classify(lon, lat, tol)[:2] for lat, lon in valid}
        if len(bres) > 1:
            out["block_status"] = "COORD_INCONSISTENT"
        else:
            out["block_status"], out["block_lgd_code"] = next(iter(bres))
        out["block_candidates"] = ";".join(sorted({c for lat, lon in valid for c in idx["block"].classify(lon, lat, tol)[2]}))
        out["block_boundary_version"] = idx["block"].version
        if len(dres) > 1:
            out["district_status"] = "COORD_INCONSISTENT"
        else:
            out["district_status"], out["district_polygon_lgd_code"] = next(iter(dres))
        out["district_boundary_version"] = idx["district"].version
        sres = {idx["state"].classify(lon, lat, tol)[:2] for lat, lon in valid}
        if len(sres) == 1:
            s_status, s_name = next(iter(sres))
            if s_status == "INSIDE" and st.get("request_state") and s_name != st.get("request_state"):
                out["flags"].append("POINT_IN_OTHER_STATE_THAN_REQUEST")
    if out["district_status"] == "INSIDE":
        out["district_lgd_code"], out["district_membership_source"] = out["district_polygon_lgd_code"], "POLYGON"
        if rc and rc != out["district_polygon_lgd_code"]:
            out["flags"].append("POLYGON_DISTRICT_DIFFERS_FROM_REQUEST_DISTRICT")
    elif out["coord_status"] in ("NO_COORDINATES", "INVALID_COORDINATES") and rc:
        out["district_lgd_code"], out["district_membership_source"] = rc, "REQUEST_DISTRICT_CROSSWALK"
    else:
        out["district_membership_source"] = "NONE"
    out["flags"] = ";".join(sorted(set(out["flags"])))
    return out


def unit_stations(assignments: list[dict]) -> tuple[dict, dict]:
    """block code -> [station keys] (INSIDE only) and district code -> [station keys]."""
    blk, dst = defaultdict(list), defaultdict(list)
    for a in assignments:
        if a["block_status"] == "INSIDE" and a["block_lgd_code"]:
            blk[a["block_lgd_code"]].append(a["station_key"])
        if a["district_lgd_code"]:
            dst[a["district_lgd_code"]].append(a["station_key"])
    return {k: sorted(v) for k, v in blk.items()}, {k: sorted(v) for k, v in dst.items()}
