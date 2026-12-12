"""Offline All-India Level 7C zonal covariates for every certified unit polygon in India.

Computes exact Level 7C / Level 7B definitions with zero network use (run in `.venv_geo`):
  - WorldPop 2020 population sum and density per km2 (`static_zonal` pixel-center inside rule)
  - ESA WorldCover cropland share (class 40) & pixel coverage for 2020 v100 and 2021 v200 (`CELL=8`, ~80 m cells)
  - IMD 0.25-deg daily gridded rainfall (2018-2025): annual mm, JJAS monsoon mm, and IMD rainy days (>= 2.5 mm/day)

Reads:
  - `data/processed/geography/nationwide/label_geography_crosswalk.csv` (`geometry_status == 'GEOMETRY_CERTIFIED'`)
  - Block, SubDistrict (Karnataka), and District GeoJSON boundary layers
  - Archived static rasters under `data/raw/static_layers/` & IMD binaries under `data/raw/imd_gridded_rainfall/rf25_binary/`

Writes (atomic, derived, git-ignored):
  - `data/processed/level7c/allindia_certified_zonal_features.csv`
  - `data/processed/level7c/manifest.json`
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level7b_more_data import imd_block_rainfall as ibr  # noqa: E402
from level7b_more_data.imd_download import LAT0, LON0, MISSING, STEP, read_grid  # noqa: E402
from level7c_features import static_zonal as sz  # noqa: E402

CROSSWALK = ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv"
NAT_BOUNDARIES = ROOT / "data/processed/geography/nationwide/boundaries"
M7_BLOCKS = ROOT / "data/processed/geography/block_boundaries/bm_block_2017_4326.geojson"
M7_DISTS = ROOT / "data/processed/geography/district_boundaries/bm_district_current_4326.geojson"
OUT_DIR = ROOT / "data/processed/level7c"
YEARS = tuple(range(2018, 2026))


def _repair_polygon(geom_dict: dict):
    import shapely
    import shapely.geometry as sg
    g = sg.shape(geom_dict)
    repaired = not g.is_valid
    if repaired:
        g = shapely.make_valid(g)
        parts = [x for x in getattr(g, "geoms", [g]) if x.geom_type in ("Polygon", "MultiPolygon")]
        if parts:
            g = shapely.unary_union(parts)
    shapely.prepare(g)
    return g, repaired


def _load_geojson_geoms(path: Path, code_keys: tuple[str, ...]) -> dict[str, dict]:
    out = {}
    if not path.is_file():
        return out
    from offline_followup import step4_h12_dataset as s4
    for feat in s4.iter_features(path):
        props = feat.get("properties") or {}
        code = None
        for k in code_keys:
            v = props.get(k)
            if v is not None and str(v).strip() != "":
                code = str(v).strip()
                break
        if code and feat.get("geometry"):
            out[code] = {"geometry": feat["geometry"], "properties": props, "source": path.relative_to(ROOT).as_posix()}
    return out


def _tag(name: str) -> str:
    import re
    return re.sub(r"[^A-Za-z]+", "_", name).strip("_")


def load_certified_polygons(log=print) -> tuple[list[dict], list[dict]]:
    """Collect every unique geometry-certified assessment unit across all 36 States/UTs."""
    # Preload M7 3-state blocks & current districts, plus lazy nationwide layer caches
    m7_blk = _load_geojson_geoms(M7_BLOCKS, ("block_lgd",))
    m7_dist = _load_geojson_geoms(M7_DISTS, ("dist_lgd",))
    cache: dict[tuple[str, str], dict[str, dict]] = {}

    def get_nw_layer(lid: str, state_name: str, code_keys: tuple[str, ...]) -> dict[str, dict]:
        key = (lid, state_name)
        if key not in cache:
            p = NAT_BOUNDARIES / lid / f"{_tag(state_name)}.geojson"
            cache[key] = _load_geojson_geoms(p, code_keys)
        return cache[key]

    seen: dict[tuple[str, str], dict] = {}
    with CROSSWALK.open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("geometry_status") != "GEOMETRY_CERTIFIED":
                continue
            uid = (r.get("official_unit_id") or "").strip()
            utype_id = (r.get("official_unit_id_type") or "").strip()
            gsrc = (r.get("geometry_source") or "").strip()
            gref = (r.get("geometry_reference") or "").strip()
            state = (r.get("state") or "").strip()
            if not uid and gref:
                # Some legacy M7 references carry identifier when official_unit_id is numeric
                uid = gref.split("=")[-1].strip()
            if not uid:
                continue
            key = (utype_id or gsrc, uid)
            if key not in seen:
                seen[key] = {
                    "poly_key": f"{key[0]}:{uid}",
                    "state": state,
                    "official_unit_id_type": utype_id,
                    "official_unit_id": uid,
                    "official_unit_name": (r.get("official_unit_name") or r.get("unit_name_as_published") or "").strip(),
                    "official_unit_type": (r.get("official_unit_type") or "").strip(),
                    "district_lgd_code": (r.get("district_lgd_code") or "").strip(),
                    "geometry_source": gsrc,
                    "geometry_reference": gref,
                    "assessment_years": set(),
                }
            seen[key]["assessment_years"].add(str(r.get("assessment_year") or ""))

    from pyproj import Geod
    geod = Geod(ellps="WGS84")
    polys, missing = [], []
    for rec in sorted(seen.values(), key=lambda x: (x["state"], x["official_unit_id_type"], x["official_unit_id"])):
        st, uid, utype_id = rec["state"], rec["official_unit_id"], rec["official_unit_id_type"]
        hit = None
        if utype_id == "LGD_BLOCK":
            hit = get_nw_layer("BM_BLOCK_2017", st, ("block_lgd",)).get(uid) or m7_blk.get(uid)
        elif utype_id == "LGD_SUBDISTRICT":
            hit = get_nw_layer("BM_SUBDISTRICT_KARNATAKA", st, ("Subdt_LGD",)).get(uid)
        elif utype_id == "LGD_DISTRICT":
            hit = get_nw_layer("BM_DISTRICT_CURRENT", st, ("dist_lgd",)).get(uid) or m7_dist.get(uid)
        if hit is None:
            missing.append({**rec, "assessment_years": "|".join(sorted(rec["assessment_years"]))})
            continue
        g, repaired = _repair_polygon(hit["geometry"])
        area_km2 = abs(geod.geometry_area_perimeter(g)[0]) / 1e6
        polys.append({
            "poly_key": rec["poly_key"],
            "state": st,
            "official_unit_id_type": utype_id,
            "official_unit_id": uid,
            "official_unit_name": rec["official_unit_name"],
            "official_unit_type": rec["official_unit_type"],
            "district_lgd_code": rec["district_lgd_code"],
            "geometry_source": rec["geometry_source"],
            "geojson_source": hit["source"],
            "assessment_years": "|".join(sorted(rec["assessment_years"])),
            "geom": g,
            "bounds": g.bounds,
            "area_km2": area_km2,
            "repaired": repaired,
        })
    log(f"certified polygons loaded: {len(polys)} unique polygons ({len(missing)} unresolved geometry lookups)")
    return polys, missing


def build_allindia_zonal(log=print) -> dict:
    # Ensure worldpop_2020_1km.npy exists (decoded cleanly without writing outside level7c)
    wp_meta_path = sz.OUT / "worldpop_2020_1km.json"
    wp_npy_path = sz.OUT / "worldpop_2020_1km.npy"
    if not wp_meta_path.is_file() or not wp_npy_path.is_file():
        sz.worldpop_npy()
    wp_meta = json.loads(wp_meta_path.read_text(encoding="utf-8"))
    if sz.sha256_file(wp_npy_path) != wp_meta["npy_sha256"]:
        raise RuntimeError("worldpop npy hash mismatch")

    polys, missing = load_certified_polygons(log=log)
    res = {
        p["poly_key"]: {
            "poly_key": p["poly_key"],
            "state": p["state"],
            "official_unit_id_type": p["official_unit_id_type"],
            "official_unit_id": p["official_unit_id"],
            "official_unit_name": p["official_unit_name"],
            "official_unit_type": p["official_unit_type"],
            "district_lgd_code": p["district_lgd_code"],
            "geometry_source": p["geometry_source"],
            "geojson_source": p["geojson_source"],
            "assessment_years": p["assessment_years"],
            "area_km2": round(p["area_km2"], 4),
            "polygon_repaired": p["repaired"],
        }
        for p in polys
    }

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": {},
        "outputs": {},
        "certified_polygons_total": len(polys),
        "missing_polygon_lookups": len(missing),
    }

    # 1. WorldPop 2020 (1 km UNadj)
    wp = np.load(wp_npy_path)
    manifest["inputs"][wp_meta["source_file"]] = wp_meta["source_sha256"]
    for p in polys:
        (pop,) = sz._sum_inside(p, wp_meta["x0"], wp_meta["y0"], wp_meta["dx"], wp_meta["dy"], wp.shape, [wp])
        r = res[p["poly_key"]]
        r["worldpop_2020_population"] = pop
        r["worldpop_2020_density_per_km2"] = pop / p["area_km2"] if p["area_km2"] > 0 else None
    del wp
    log("WorldPop 2020 zonal aggregation complete")

    # 2. ESA WorldCover 2020 v100 & 2021 v200
    for year, sub in sz.WC.items():
        acc = {p["poly_key"]: [0.0, 0.0] for p in polys}
        files = sorted((sz.RAW / "worldcover" / sub).glob("*_Map.tif"))
        if not files:
            raise RuntimeError(f"no WorldCover {sub} tiles archived")
        for idx, tile in enumerate(files, 1):
            manifest["inputs"][tile.relative_to(ROOT).as_posix()] = sz.sha256_file(tile)
            crop, valid, gr = sz.worldcover_cells(tile)
            tx0, ty0 = gr["x0"], gr["y0"]
            tx1, ty1 = tx0 + gr["dx"] * gr["shape"][1], ty0 - gr["dy"] * gr["shape"][0]
            crop_f = crop.astype(np.float64)
            valid_f = valid.astype(np.float64)
            for p in polys:
                minx, miny, maxx, maxy = p["bounds"]
                if maxx < tx0 or minx > tx1 or maxy < ty1 or miny > ty0:
                    continue
                c, v = sz._sum_inside(p, tx0, ty0, gr["dx"], gr["dy"], gr["shape"], [crop_f, valid_f])
                acc[p["poly_key"]][0] += c
                acc[p["poly_key"]][1] += v
            if idx % 16 == 0 or idx == len(files):
                log(f"WorldCover {sub}: {idx}/{len(files)} tiles")
        for p in polys:
            c, v = acc[p["poly_key"]]
            r = res[p["poly_key"]]
            r[f"worldcover_{year}_cropland_share"] = c / v if v else None
            lat = (p["bounds"][1] + p["bounds"][3]) / 2.0
            px_km2 = (1 / 12000 * 111.32) ** 2 * math.cos(math.radians(lat))
            r[f"worldcover_{year}_pixel_coverage"] = (v * px_km2) / p["area_km2"] if p["area_km2"] else None

    # 3. IMD 0.25-deg daily gridded rainfall (2018-2025)
    inv = ibr.raw_inventory(ROOT)
    grids = {y: read_grid(ROOT / inv[y]["file"], y) for y in sorted(inv) if y in YEARS}
    for y, meta_y in inv.items():
        manifest["inputs"][meta_y["file"]] = meta_y["sha256"]
    land_by_year = {y: ~(g <= MISSING + 0.5).all(axis=0) for y, g in grids.items()}
    land = np.logical_or.reduce(list(land_by_year.values()))

    cw_cache = []
    for p in polys:
        cw = ibr.cell_weights(p["geom"])
        wsum = sum(w for _, _, w, _ in cw)
        land_w = sum(w for j, i, w, _ in cw if land[j, i])
        jj = np.array([c[0] for c in cw], dtype=int)
        ii = np.array([c[1] for c in cw], dtype=int)
        ww = np.array([c[2] for c in cw], dtype=float)
        r = res[p["poly_key"]]
        r["imd_n_cells"] = len(cw)
        r["imd_land_area_fraction"] = (land_w / wsum) if wsum else 0.0
        cw_cache.append((p["poly_key"], jj, ii, ww, wsum))

    for y, g in sorted(grids.items()):
        nd = g.shape[0]
        # JJAS indices for calendar year y (Jun 1 .. Sep 30)
        d0 = date(y, 1, 1)
        jjas_start = (date(y, 6, 1) - d0).days
        jjas_end = (date(y, 10, 1) - d0).days
        for pkey, jj, ii, ww, wsum in cw_cache:
            r = res[pkey]
            if len(jj) == 0 or wsum <= 0:
                r[f"imd_annual_rain_mm_{y}"] = None
                r[f"imd_jjas_rain_mm_{y}"] = None
                r[f"imd_rainy_days_{y}"] = None
                continue
            vals = g[:, jj, ii]  # (nd, k)
            valid_mask = vals > (MISSING + 0.5)
            w_eff = (valid_mask * ww[None, :]).sum(axis=1)
            daily_sum = (np.where(valid_mask, vals, 0.0) * ww[None, :]).sum(axis=1)
            daily_rain = np.where(w_eff > 0, daily_sum / np.where(w_eff > 0, w_eff, 1.0), np.nan)
            ann = float(np.nansum(daily_rain))
            jjas = float(np.nansum(daily_rain[jjas_start:jjas_end]))
            rdays = int(np.sum(np.nan_to_num(daily_rain, nan=-1.0) >= 2.5))
            r[f"imd_annual_rain_mm_{y}"] = ann
            r[f"imd_jjas_rain_mm_{y}"] = jjas
            r[f"imd_rainy_days_{y}"] = rdays
        log(f"IMD {y}: processed {len(cw_cache)} certified polygons ({nd} days)")

    for pkey, _, _, _, _ in cw_cache:
        r = res[pkey]
        anns = [r.get(f"imd_annual_rain_mm_{y}") for y in YEARS if r.get(f"imd_annual_rain_mm_{y}") is not None]
        r["imd_mean_annual_rain_mm_2018_2025"] = (sum(anns) / len(anns)) if anns else None

    # Write atomic CSV + manifest
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(res.values())
    csv_path = OUT_DIR / "allindia_certified_zonal_features.csv"
    tmp_csv = csv_path.with_suffix(".csv.tmp")
    fields = list(rows[0].keys())
    with tmp_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({
                k: (f"{v:.6f}" if isinstance(v, float) else ("" if v is None else v))
                for k, v in r.items()
            })
    os.replace(tmp_csv, csv_path)

    by_state = {}
    for r in rows:
        by_state[r["state"]] = by_state.get(r["state"], 0) + 1
    manifest["outputs"]["allindia_certified_zonal_features.csv"] = sz.sha256_file(csv_path)
    manifest["polygons_by_state"] = dict(sorted(by_state.items()))
    man_path = OUT_DIR / "manifest.json"
    tmp_man = man_path.with_suffix(".json.tmp")
    tmp_man.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    os.replace(tmp_man, man_path)
    return {k: v for k, v in manifest.items() if k != "inputs"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.parse_args(argv)
    out = build_allindia_zonal()
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
