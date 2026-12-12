"""Daily block-level rainfall from IMD 0.25-degree gridded rainfall (Level 7B). Run with .venv_geo (shapely).

NEW source `IMD_RF25_GRIDDED`. It is written to its own release folder and never merged with India-WRIS station
rainfall (data/raw/rainfall, step3_mps_daily_v3).

Method (area weighting):
  * Polygons: Bharat Maps BLOCK 2017. MP, Odisha, Rajasthan, Tamil Nadu from the four-state layer used by Step 4
    (bm_block_2017_4326.geojson); Kerala from the nationwide BM_BLOCK_2017/Kerala.geojson (the layer its 104
    certified units were certified against). Invalid rings are repaired with shapely.make_valid (recorded).
  * Cell (j, i) is the 0.25 x 0.25 degree box centred on (6.5 + 0.25 j N, 66.5 + 0.25 i E).
  * Weight of a cell in a block = area(block intersect cell) in degree^2 x cos(cell-centre latitude) (local
    equal-area factor; only ratios within one block are used).
  * Block rainfall on a day = sum(w * rain) / sum(w) over the cells that have a value (> -999) that day.
    valid_area_fraction = sum(w over cells with a value) / sum(w over all intersecting cells). Days with no valid
    cell are written with an empty rain_mm, never zero.
  * Date = the IMD record date (record 1 = 1 January). The 24 h accumulation period (ending 08:30 IST) is taken from
    the source documentation and is not re-verified here (status label IMD_DAY_ATTRIBUTION_DOCUMENTED_NOT_VERIFIED).

    .venv_geo\\Scripts\\python.exe -m level7b_more_data.imd_block_rainfall build
"""
from __future__ import annotations

import argparse
import calendar
import csv
import gzip
import hashlib
import io
import json
import math
import os
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import shapely
import shapely.geometry as sg

from level7b_more_data.imd_download import LAT0, LON0, MISSING, NLAT, NLON, SOURCE_ID, STEP, read_grid

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "level7b_imd_rf25_block_daily_v1"
OUT = f"data/processed/rainfall_imd_gridded/{RELEASE}"
RAW_DIR = "data/raw/imd_gridded_rainfall/rf25_binary"
FOUR_STATE_BLOCKS = "data/processed/geography/block_boundaries/bm_block_2017_4326.geojson"
KERALA_BLOCKS = "data/processed/geography/nationwide/boundaries/BM_BLOCK_2017/Kerala.geojson"
STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu", "Kerala")
YEARS = tuple(range(2018, 2027))
KM_PER_DEG = 111.32
STATUS = {"source_id": SOURCE_ID, "polygon_vintage": "2017",
          "day_attribution": "IMD_DAY_ATTRIBUTION_DOCUMENTED_NOT_VERIFIED",
          "publication_date": "UNKNOWN_PER_YEAR_FILE (ADR-0019 D3 registry entry required before use as a feature)",
          "never_mix_with": "India-WRIS station rainfall (data/raw/rainfall, data/processed/rainfall/*)"}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def iter_geojson(path: Path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    yield from doc["features"]


def load_blocks(root: Path) -> list[dict]:
    """[{state, block_lgd, block_name, district, dist_lgd, source, geometry, made_valid}] for the five states."""
    out = []
    for f in iter_geojson(root / FOUR_STATE_BLOCKS):
        p = f["properties"]
        if p["aquaviz_state"] in STATES:
            out.append({"state": p["aquaviz_state"], "block_lgd": str(p["block_lgd"]), "block_name": p.get("block_name") or "",
                        "district": p.get("district") or "", "dist_lgd": str(p.get("Dist_LGD") or ""),
                        "polygon_source": FOUR_STATE_BLOCKS, "geom": f["geometry"]})
    for f in iter_geojson(root / KERALA_BLOCKS):
        p = f["properties"]
        out.append({"state": "Kerala", "block_lgd": str(p["block_lgd"]), "block_name": p.get("block_name") or "",
                    "district": p.get("district") or "", "dist_lgd": str(p.get("Dist_LGD") or ""),
                    "polygon_source": KERALA_BLOCKS, "geom": f["geometry"]})
    keys = [(b["block_lgd"]) for b in out]
    if len(keys) != len(set(keys)):
        raise RuntimeError("duplicate block_lgd across the polygon layers")
    for b in out:
        g = sg.shape(b.pop("geom"))
        b["made_valid"] = not g.is_valid
        if not g.is_valid:
            g = shapely.make_valid(g)
            g = shapely.unary_union([x for x in getattr(g, "geoms", [g]) if x.geom_type in ("Polygon", "MultiPolygon")])
        b["geometry"] = g
    return out


def cell_weights(g) -> list[tuple[int, int, float, float]]:
    """[(j_lat, i_lon, weight, fraction_of_cell_covered)] for every grid cell the polygon intersects."""
    x0, y0, x1, y1 = g.bounds
    i0, i1 = math.floor((x0 - LON0 + STEP / 2) / STEP), math.floor((x1 - LON0 + STEP / 2) / STEP)
    j0, j1 = math.floor((y0 - LAT0 + STEP / 2) / STEP), math.floor((y1 - LAT0 + STEP / 2) / STEP)
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
    ii, jj = ii.ravel(), jj.ravel()
    cx, cy = LON0 + ii * STEP, LAT0 + jj * STEP
    boxes = shapely.box(cx - STEP / 2, cy - STEP / 2, cx + STEP / 2, cy + STEP / 2)
    inter = shapely.area(shapely.intersection(g, boxes))
    out = []
    for i, j, a, y in zip(ii, jj, inter, cy):
        if a > 0:
            if not (0 <= i < NLON and 0 <= j < NLAT):
                raise RuntimeError(f"polygon extends outside the IMD grid at cell ({j}, {i})")
            out.append((int(j), int(i), float(a) * math.cos(math.radians(y)), float(a) / (STEP * STEP)))
    return out


def _csv_gz(path: Path, fields: list[str], rows) -> tuple[int, str]:
    """Deterministic gzip CSV (mtime 0, no file name), written to .part then renamed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    n = 0
    with open(tmp, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for r in rows:
            w.writerow(r); n += 1
    os.replace(tmp, path)
    return n, sha256(path)


def raw_inventory(root: Path) -> dict[int, dict]:
    """Years whose ARCHIVED raw file exists and whose SHA-256 equals the download manifest."""
    man = root / RAW_DIR / "download_manifest.jsonl"
    rec = {}
    for line in man.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["event"] == "ARCHIVED":
            rec[r["year"]] = r
    out = {}
    for y in YEARS:
        p = root / RAW_DIR / f"ind{y}_rfp25.grd"
        if y in rec and p.exists():
            h = sha256(p)
            if h != rec[y]["sha256"]:
                raise RuntimeError(f"{p}: sha256 {h} != download manifest {rec[y]['sha256']}")
            out[y] = {"file": f"{RAW_DIR}/{p.name}", "sha256": h, "bytes": p.stat().st_size}
    return out


def fmt(x: float) -> str:
    return f"{x:.3f}"


def build(root: Path, out_rel: str = OUT, log=print) -> dict:
    final = root / out_rel
    if final.exists() and any(final.iterdir()):
        raise RuntimeError(f"{final} exists; releases are never overwritten")
    tmp = final.with_name(final.name + ".__building__")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    inv = raw_inventory(root)
    log(f"raw years available: {sorted(inv)}")
    grids = {y: read_grid(root / inv[y]["file"], y) for y in sorted(inv)}
    land_by_year = {y: ~(g <= MISSING + 0.5).all(axis=0) for y, g in grids.items()}
    land = np.logical_or.reduce(list(land_by_year.values()))
    land_diff = {y: int((m != land).sum()) for y, m in land_by_year.items()}

    blocks = load_blocks(root)
    log(f"blocks: {len(blocks)}")
    reg, wrows, per_block = [], [], []
    for b in blocks:
        cw = cell_weights(b["geometry"])
        wsum = sum(w for _, _, w, _ in cw)
        land_w = sum(w for j, i, w, _ in cw if land[j, i])
        area_km2 = wsum * KM_PER_DEG ** 2
        reg.append({"state": b["state"], "block_lgd": b["block_lgd"], "block_name": b["block_name"],
                    "district": b["district"], "dist_lgd": b["dist_lgd"], "polygon_source": b["polygon_source"],
                    "made_valid": b["made_valid"], "approx_area_km2": f"{area_km2:.2f}", "n_cells": len(cw),
                    "n_imd_land_cells": sum(1 for j, i, _, _ in cw if land[j, i]),
                    "imd_land_area_fraction": f"{(land_w / wsum) if wsum else 0:.4f}"})
        for j, i, w, frac in cw:
            wrows.append([b["state"], b["block_lgd"], j, i, fmt(LAT0 + j * STEP), fmt(LON0 + i * STEP),
                          f"{w / wsum:.6f}", f"{frac:.6f}", bool(land[j, i])])
        jj = np.array([c[0] for c in cw], dtype=int)
        ii = np.array([c[1] for c in cw], dtype=int)
        ww = np.array([c[2] for c in cw], dtype=float)
        per_block.append((b, jj, ii, ww))

    rfields = ["state", "block_lgd", "block_name", "district", "dist_lgd", "polygon_source", "made_valid",
               "approx_area_km2", "n_cells", "n_imd_land_cells", "imd_land_area_fraction"]
    with open(tmp / "block_registry.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rfields); w.writeheader(); w.writerows(reg)
    nw, wh = _csv_gz(tmp / "block_cell_weights.csv.gz",
                     ["state", "block_lgd", "lat_index", "lon_index", "cell_lat", "cell_lon", "weight",
                      "cell_fraction_covered", "imd_land_cell"], wrows)

    outputs = {"block_registry.csv": {"sha256": sha256(tmp / "block_registry.csv"), "rows": len(reg)},
               "block_cell_weights.csv.gz": {"sha256": wh, "rows": nw}}
    daily_fields = ["source_id", "state", "block_lgd", "date", "rain_mm", "valid_area_fraction", "n_valid_cells"]
    summary = {}
    for y, g in grids.items():
        nd = g.shape[0]
        d0 = date(y, 1, 1)
        for st in STATES:
            def rows():
                for b, jj, ii, ww in per_block:
                    if b["state"] != st:
                        continue
                    v = g[:, jj, ii].astype(float)                 # (days, cells)
                    ok = v > MISSING + 0.5
                    wv = np.where(ok, ww, 0.0)
                    sw = wv.sum(axis=1)
                    num = (np.where(ok, v, 0.0) * wv).sum(axis=1)
                    nv = ok.sum(axis=1)
                    tot = ww.sum()
                    for k in range(nd):
                        rain = fmt(num[k] / sw[k]) if sw[k] > 0 else ""
                        yield [SOURCE_ID, st, b["block_lgd"], (d0 + timedelta(days=k)).isoformat(), rain,
                               f"{sw[k] / tot:.4f}", int(nv[k])]
            rel = f"daily/state={st.replace(' ', '_')}/imd_block_daily_{y}.csv.gz"
            n, h = _csv_gz(tmp / rel, daily_fields, rows())
            outputs[rel] = {"sha256": h, "rows": n}
            summary[f"{st}|{y}"] = n
        log(f"{y}: written")
    manifest = {
        "release": RELEASE, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **STATUS, "states": list(STATES), "years_built": sorted(inv),
        "years_authorized_not_available": [y for y in YEARS if y not in inv],
        "method": __doc__.split("Method (area weighting):", 1)[1].split("    .venv_geo", 1)[0].strip(),
        "inputs": {"raw_imd": {str(y): v for y, v in inv.items()},
                   FOUR_STATE_BLOCKS: sha256(root / FOUR_STATE_BLOCKS), KERALA_BLOCKS: sha256(root / KERALA_BLOCKS)},
        "code_sha256": sha256(Path(__file__)),
        "imd_land_cells_union": int(land.sum()), "land_mask_cells_differing_from_union_by_year": land_diff,
        "blocks_by_state": {st: sum(1 for r in reg if r["state"] == st) for st in STATES},
        "blocks_made_valid": [r["block_lgd"] for r in reg if r["made_valid"]],
        "blocks_without_imd_land_cell": [r["block_lgd"] for r in reg if r["n_imd_land_cells"] == 0],
        "outputs": outputs, "rows_by_state_year": summary,
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    if final.exists():
        final.rmdir()
    os.replace(tmp, final)
    log(f"published {final}")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["build"])
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    m = build(ROOT, a.out)
    print(json.dumps({k: m[k] for k in ("years_built", "blocks_by_state", "blocks_made_valid",
                                        "blocks_without_imd_land_cell", "imd_land_cells_union")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
