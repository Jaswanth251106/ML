"""Expand IMD 0.25-degree daily gridded rainfall (2018-2025) to all 36 States & UTs offline.

Reads ONLY the archived all-India IMD binaries (`data/raw/imd_gridded_rainfall/rf25_binary/`)
and BharatMaps GeoJSON polygons, reusing `level7b_more_data.imd_block_rainfall` weighting/writers.
Writes to its own release `data/processed/rainfall_imd_gridded/imd_rf25_nationwide_v1` so the
5-state Level 7B release stays untouched.

Run with `.venv_geo`:
    .venv_geo\\Scripts\\python.exe -B -u -m level7b_more_data.imd_nationwide_rainfall build
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import shapely

from level7b_more_data import imd_block_rainfall as ibr
from level7b_more_data.imd_download import LAT0, LON0, MISSING, SOURCE_ID, STEP, read_grid

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "imd_rf25_nationwide_v1"
OUT = f"data/processed/rainfall_imd_gridded/{RELEASE}"
NATIONWIDE_DISTRICTS_DIR = "data/processed/geography/nationwide/boundaries/BM_DISTRICT_CURRENT"
FOUR_STATE_DISTRICTS = "data/processed/geography/district_boundaries/bm_district_current_4326.geojson"
NATIONWIDE_BLOCKS_DIR = "data/processed/geography/nationwide/boundaries/BM_BLOCK_2017"


def _repair_geom(geom_dict: dict) -> tuple[object, bool]:
    g = shapely.geometry.shape(geom_dict)
    made_valid = not g.is_valid
    if made_valid:
        g = shapely.make_valid(g)
        parts = [x for x in getattr(g, "geoms", [g]) if x.geom_type in ("Polygon", "MultiPolygon")]
        if parts:
            g = shapely.unary_union(parts)
    return g, made_valid


def load_all_districts(root: Path) -> list[dict]:
    out = []
    seen = set()
    for path in sorted((root / NATIONWIDE_DISTRICTS_DIR).glob("*.geojson")):
        st_fallback = path.stem.replace("_", " ")
        rel = path.relative_to(root).as_posix()
        for feat in ibr.iter_geojson(path):
            p = feat["properties"]
            st = (p.get("aquaviz_state") or p.get("stname") or st_fallback).strip()
            dlgd = str(p.get("dist_lgd") or "")
            dname = (p.get("dtname") or p.get("New_Name") or "").strip()
            key = (st, dlgd, dname)
            if key in seen:
                continue
            seen.add(key)
            g, made_valid = _repair_geom(feat["geometry"])
            out.append({
                "state": st,
                "dist_lgd": dlgd,
                "district_name": dname,
                "state_lgd": str(p.get("state_lgd") or ""),
                "polygon_source": rel,
                "geometry": g,
                "made_valid": made_valid,
            })

    for feat in ibr.iter_geojson(root / FOUR_STATE_DISTRICTS):
        p = feat["properties"]
        st = (p.get("aquaviz_state") or p.get("stname") or "").strip()
        dlgd = str(p.get("dist_lgd") or "")
        dname = (p.get("dtname") or p.get("New_Name") or "").strip()
        key = (st, dlgd, dname)
        if key in seen:
            continue
        seen.add(key)
        g, made_valid = _repair_geom(feat["geometry"])
        out.append({
            "state": st,
            "dist_lgd": dlgd,
            "district_name": dname,
            "state_lgd": str(p.get("state_lgd") or ""),
            "polygon_source": FOUR_STATE_DISTRICTS,
            "geometry": g,
            "made_valid": made_valid,
        })
    return out


def load_remaining_blocks(root: Path) -> list[dict]:
    out = []
    for path in sorted((root / NATIONWIDE_BLOCKS_DIR).glob("*.geojson")):
        if path.stem == "Kerala":
            continue  # already built in level7b_imd_rf25_block_daily_v1
        st_fallback = path.stem.replace("_", " ")
        rel = path.relative_to(root).as_posix()
        for feat in ibr.iter_geojson(path):
            p = feat["properties"]
            st = (p.get("state") or st_fallback).strip()
            # Match folder title casing cleanly where BM properties are ALL CAPS
            if st.isupper():
                st = st_fallback
            g, made_valid = _repair_geom(feat["geometry"])
            out.append({
                "state": st,
                "block_lgd": str(p.get("block_lgd") or ""),
                "block_name": (p.get("block_name") or "").strip(),
                "district": (p.get("district") or "").strip(),
                "dist_lgd": str(p.get("Dist_LGD") or ""),
                "object_id": str(p.get("OBJECTID") or ""),
                "polygon_source": rel,
                "geometry": g,
                "made_valid": made_valid,
            })
    return out


def _process_unit_set(
    units: list[dict],
    unit_id_field: str,
    grids: dict[int, np.ndarray],
    land: np.ndarray,
    tmp: Path,
    reg_name: str,
    weights_name: str,
    daily_subdir: str,
    daily_prefix: str,
    log=print,
) -> tuple[dict, dict, int]:
    reg = []
    wrows = []
    per_unit = []
    for u in units:
        cw = ibr.cell_weights(u["geometry"])
        wsum = sum(w for _, _, w, _ in cw)
        land_w = sum(w for j, i, w, _ in cw if land[j, i])
        area_km2 = wsum * (ibr.KM_PER_DEG ** 2)
        row = {
            k: u[k]
            for k in u
            if k != "geometry"
        }
        row.update({
            "approx_area_km2": f"{area_km2:.2f}",
            "n_cells": len(cw),
            "n_imd_land_cells": sum(1 for j, i, _, _ in cw if land[j, i]),
            "imd_land_area_fraction": f"{(land_w / wsum) if wsum > 0 else 0:.4f}",
        })
        reg.append(row)
        uid = u[unit_id_field]
        for j, i, w, frac in cw:
            wrows.append([
                u["state"], uid, j, i, ibr.fmt(LAT0 + j * STEP), ibr.fmt(LON0 + i * STEP),
                f"{(w / wsum) if wsum > 0 else 0:.6f}", f"{frac:.6f}", bool(land[j, i]),
            ])
        jj = np.array([c[0] for c in cw], dtype=int)
        ii = np.array([c[1] for c in cw], dtype=int)
        ww = np.array([c[2] for c in cw], dtype=float)
        per_unit.append((u, jj, ii, ww))

    reg_fields = list(reg[0].keys())
    with open(tmp / reg_name, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=reg_fields)
        w.writeheader()
        w.writerows(reg)
    nw, wh = ibr._csv_gz(
        tmp / weights_name,
        ["state", unit_id_field, "lat_index", "lon_index", "cell_lat", "cell_lon", "weight", "cell_fraction_covered", "imd_land_cell"],
        wrows,
    )
    outputs = {
        reg_name: {"sha256": ibr.sha256(tmp / reg_name), "rows": len(reg)},
        weights_name: {"sha256": wh, "rows": nw},
    }

    states = sorted({u["state"] for u in units})
    daily_fields = ["source_id", "state", unit_id_field, "date", "rain_mm", "valid_area_fraction", "n_valid_cells"]
    summary = {}
    for y, g in grids.items():
        nd = g.shape[0]
        d0 = date(y, 1, 1)
        for st in states:
            def rows_gen():
                for u, jj, ii, ww in per_unit:
                    if u["state"] != st:
                        continue
                    uid = u[unit_id_field]
                    if len(ww) == 0:
                        for k in range(nd):
                            yield [SOURCE_ID, st, uid, (d0 + timedelta(days=k)).isoformat(), "", "0.0000", 0]
                        continue
                    v = g[:, jj, ii].astype(float)
                    ok = v > MISSING + 0.5
                    wv = np.where(ok, ww, 0.0)
                    sw = wv.sum(axis=1)
                    num = (np.where(ok, v, 0.0) * wv).sum(axis=1)
                    nv = ok.sum(axis=1)
                    tot = ww.sum()
                    for k in range(nd):
                        rain = ibr.fmt(num[k] / sw[k]) if sw[k] > 0 else ""
                        yield [SOURCE_ID, st, uid, (d0 + timedelta(days=k)).isoformat(), rain, f"{(sw[k] / tot) if tot > 0 else 0:.4f}", int(nv[k])]

            rel = f"{daily_subdir}/state={st.replace(' ', '_')}/{daily_prefix}_{y}.csv.gz"
            n, h = ibr._csv_gz(tmp / rel, daily_fields, rows_gen())
            outputs[rel] = {"sha256": h, "rows": n}
            summary[f"{st}|{y}"] = n
        log(f"{daily_subdir} {y}: written ({len(states)} states)", flush=True)
    return outputs, summary, len(reg)


def build(root: Path, out_rel: str = OUT, log=print) -> dict:
    final = root / out_rel
    if final.exists() and any(final.iterdir()):
        raise RuntimeError(f"{final} exists; releases are never overwritten")
    tmp = final.with_name(final.name + ".__building__")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)

    inv = ibr.raw_inventory(root)
    log(f"raw years available: {sorted(inv)}", flush=True)
    grids = {y: read_grid(root / inv[y]["file"], y) for y in sorted(inv)}
    land = np.logical_or.reduce([~(g <= MISSING + 0.5).all(axis=0) for g in grids.values()])

    districts = load_all_districts(root)
    blocks_rem = load_remaining_blocks(root)
    log(f"Loaded {len(districts)} districts (all states/UTs) and {len(blocks_rem)} remaining blocks", flush=True)

    d_out, d_sum, d_cnt = _process_unit_set(
        districts, "dist_lgd", grids, land, tmp,
        "district_registry.csv", "district_cell_weights.csv.gz",
        "daily_district", "imd_district_daily", log=log,
    )
    b_out, b_sum, b_cnt = _process_unit_set(
        blocks_rem, "block_lgd", grids, land, tmp,
        "block_remaining_registry.csv", "block_remaining_cell_weights.csv.gz",
        "daily_block_remaining", "imd_block_daily", log=log,
    )

    manifest = {
        "release": RELEASE,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **ibr.STATUS,
        "years_built": sorted(inv),
        "district_count": d_cnt,
        "district_states": sorted({d["state"] for d in districts}),
        "remaining_block_count": b_cnt,
        "remaining_block_states": sorted({b["state"] for b in blocks_rem}),
        "code_sha256": ibr.sha256(Path(__file__)),
        "outputs": {**d_out, **b_out},
        "district_rows_total": sum(d_sum.values()),
        "remaining_block_rows_total": sum(b_sum.values()),
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    if final.exists():
        final.rmdir()
    os.replace(tmp, final)
    log(f"published {final}", flush=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["build"])
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args(argv)
    m = build(ROOT, args.out)
    print(
        json.dumps(
            {
                "years_built": m["years_built"],
                "district_count": m["district_count"],
                "district_states_count": len(m["district_states"]),
                "remaining_block_count": m["remaining_block_count"],
                "remaining_block_states_count": len(m["remaining_block_states"]),
                "district_rows_total": m["district_rows_total"],
                "remaining_block_rows_total": m["remaining_block_rows_total"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
