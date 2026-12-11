"""Level 7C: block-level static covariates from the archived static layers (no network).

  worldpop-npy  (.venv_ml, Pillow) decode the archived WorldPop GeoTIFF to a derived float32 array + geotransform
  zonal         (.venv_geo, shapely/pyproj) per BLOCK polygon (MP, OD, RJ: BM_BLOCK_2017; Kerala: the 2017 layer its
                units were certified against):
                  - WorldPop 2020 population (sum of 1 km pixels whose centre lies in the block) and density per km2;
                  - ESA WorldCover cropland share (class 40) for 2020 v100 and 2021 v200: exact full-resolution class
                    counts summed over 8 x 8-pixel cells (~80 m); a cell belongs to the block containing its centre.
                    share = cropland pixels / pixels with any class (class 0 = no data is excluded).

Outputs (derived, git-ignored): data/interim/level7c/static/{worldpop_2020_1km.npy, worldpop_2020_1km.json,
block_static_covariates.csv, manifest.json}.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from level7c_features import static_download as sd  # noqa: E402

RAW = ROOT / "data/raw/static_layers"
OUT = ROOT / "data/interim/level7c/static"
WORLDPOP_TIF = RAW / "worldpop/ind_ppp_2020_1km_Aggregated_UNadj.tif"
BLOCKS_3 = ROOT / "data/processed/geography/block_boundaries/bm_block_2017_4326.geojson"
BLOCKS_KL = ROOT / "data/processed/geography/nationwide/boundaries/BM_BLOCK_2017/Kerala.geojson"
STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Kerala")
WC = {"2020": "v100_2020", "2021": "v200_2021"}
CROPLAND = 40
CELL = 8                       # full-resolution pixels per cell side (10 m pixels -> ~80 m cells)


def sha256_file(p: Path) -> str:
    return sd.sha256_file(p)


# ------------------------------------------------------------------------------------------------ WorldPop decode
def worldpop_npy() -> dict:
    from PIL import Image
    ifds, _ = sd.parse_ifds(_LocalReader(WORLDPOP_TIF))
    g = ifds[0]
    sx, sy = g["pixel_scale"][0], g["pixel_scale"][1]
    x0, y0 = g["tiepoint"][3], g["tiepoint"][4]
    a = np.array(Image.open(WORLDPOP_TIF), dtype=np.float32)
    nodata = float(g.get("nodata", "-99999"))
    a[a <= nodata + 1] = np.nan
    OUT.mkdir(parents=True, exist_ok=True)
    np.save(OUT / "worldpop_2020_1km.npy", a)
    meta = {"source_file": WORLDPOP_TIF.relative_to(ROOT).as_posix(), "source_sha256": sha256_file(WORLDPOP_TIF),
            "x0": x0, "y0": y0, "dx": sx, "dy": sy, "shape": list(a.shape), "nodata": nodata,
            "total_population": float(np.nansum(a)),
            "npy_sha256": sha256_file(OUT / "worldpop_2020_1km.npy")}
    (OUT / "worldpop_2020_1km.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


class _LocalReader(sd.RangeReader):
    def __init__(self, path: Path):
        self.data, self.ranges = path.read_bytes(), []

    def read(self, start: int, length: int) -> bytes:
        return self.data[start:start + length]


# ------------------------------------------------------------------------------------------------ blocks
def load_blocks() -> list[dict]:
    import shapely
    import shapely.geometry as sg
    from pyproj import Geod
    from offline_followup import step4_h12_dataset as s4
    geod = Geod(ellps="WGS84")
    out = []
    for path, key in ((BLOCKS_3, "aquaviz_state"), (BLOCKS_KL, None)):
        for f in s4.iter_features(path):
            p = f["properties"]
            st = p.get(key) if key else "Kerala"
            if st not in STATES:
                continue
            g = sg.shape(f["geometry"])
            repaired = not g.is_valid
            if repaired:
                g = shapely.make_valid(g)
            shapely.prepare(g)
            area = abs(geod.geometry_area_perimeter(g)[0]) / 1e6
            out.append({"block_lgd": str(p["block_lgd"]), "state": st, "geom": g, "bounds": g.bounds,
                        "area_km2": area, "repaired": repaired})
    ids = [b["block_lgd"] for b in out]
    if len(ids) != len(set(ids)):
        raise RuntimeError("duplicate block_lgd across the block layers")
    return out


def _sum_inside(b: dict, x0: float, y0: float, dx: float, dy: float, shape, arrays: list[np.ndarray]) -> list[float]:
    """Sum each array over the cells whose centre lies inside the block (grid: x0,y0 = top-left corner)."""
    import shapely
    minx, miny, maxx, maxy = b["bounds"]
    j0, j1 = max(0, math.floor((minx - x0) / dx)), min(shape[1], math.ceil((maxx - x0) / dx))
    i0, i1 = max(0, math.floor((y0 - maxy) / dy)), min(shape[0], math.ceil((y0 - miny) / dy))
    if j0 >= j1 or i0 >= i1:
        return [0.0] * len(arrays)
    xs = x0 + (np.arange(j0, j1) + 0.5) * dx
    ys = y0 - (np.arange(i0, i1) + 0.5) * dy
    X, Y = np.meshgrid(xs, ys)
    m = shapely.contains_xy(b["geom"], X, Y)
    return [float(np.nansum(a[i0:i1, j0:j1][m])) for a in arrays]


# ------------------------------------------------------------------------------------------------ WorldCover
def worldcover_cells(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """(cropland cell counts, valid cell counts) at CELL x CELL aggregation, plus the grid geometry."""
    rr = _LocalReader(path)
    ifds, _ = sd.parse_ifds(rr)
    g = ifds[0]
    W, H, tw, th = g["width"][0], g["height"][0], g["tile_w"][0], g["tile_h"][0]
    if g["compression"][0] != 8 or g["predictor"][0] != 1 or g["bits"][0] != 8:
        raise RuntimeError(f"{path.name}: unexpected encoding {g['compression']}, {g['predictor']}, {g['bits']}")
    if W % CELL or H % CELL or tw % CELL or th % CELL:
        raise RuntimeError(f"{path.name}: tile/cell sizes not divisible")
    nx = math.ceil(W / tw)
    crop = np.zeros((H // CELL, W // CELL), dtype=np.uint8)
    valid = np.zeros_like(crop)
    data = rr.data
    for k, (off, cnt) in enumerate(zip(g["tile_offsets"], g["tile_counts"])):
        r, c = divmod(k, nx)
        if cnt == 0:
            continue
        t = np.frombuffer(zlib.decompress(data[off:off + cnt]), dtype=np.uint8).reshape(th, tw)
        h, w = min(th, H - r * th), min(tw, W - c * tw)
        t = t[:h, :w]
        cr = (t == CROPLAND).reshape(h // CELL, CELL, w // CELL, CELL).sum(axis=(1, 3))
        va = (t != 0).reshape(h // CELL, CELL, w // CELL, CELL).sum(axis=(1, 3))
        crop[r * th // CELL:r * th // CELL + h // CELL, c * tw // CELL:c * tw // CELL + w // CELL] = cr
        valid[r * th // CELL:r * th // CELL + h // CELL, c * tw // CELL:c * tw // CELL + w // CELL] = va
    grid = {"x0": g["tiepoint"][3], "y0": g["tiepoint"][4], "dx": g["pixel_scale"][0] * CELL,
            "dy": g["pixel_scale"][1] * CELL, "shape": crop.shape}
    return crop, valid, grid


def zonal() -> dict:
    blocks = load_blocks()
    res = {b["block_lgd"]: {"block_lgd": b["block_lgd"], "state": b["state"], "area_km2": b["area_km2"],
                            "polygon_repaired": b["repaired"]} for b in blocks}
    manifest = {"inputs": {}, "outputs": {}}
    # WorldPop
    meta = json.loads((OUT / "worldpop_2020_1km.json").read_text(encoding="utf-8"))
    if sha256_file(OUT / "worldpop_2020_1km.npy") != meta["npy_sha256"]:
        raise RuntimeError("worldpop npy hash mismatch")
    wp = np.load(OUT / "worldpop_2020_1km.npy")
    manifest["inputs"][meta["source_file"]] = meta["source_sha256"]
    for b in blocks:
        (pop,) = _sum_inside(b, meta["x0"], meta["y0"], meta["dx"], meta["dy"], wp.shape, [wp])
        r = res[b["block_lgd"]]
        r["worldpop_2020_population"] = pop
        r["worldpop_2020_density_per_km2"] = pop / b["area_km2"] if b["area_km2"] > 0 else None
    del wp
    # WorldCover
    for year, sub in WC.items():
        acc = {b["block_lgd"]: [0.0, 0.0] for b in blocks}
        files = sorted((RAW / "worldcover" / sub).glob("*_Map.tif"))
        if not files:
            raise RuntimeError(f"no WorldCover {sub} tiles archived")
        for p in files:
            manifest["inputs"][p.relative_to(ROOT).as_posix()] = sha256_file(p)
            crop, valid, gr = worldcover_cells(p)
            tx0, ty0 = gr["x0"], gr["y0"]
            tx1, ty1 = tx0 + gr["dx"] * gr["shape"][1], ty0 - gr["dy"] * gr["shape"][0]
            for b in blocks:
                minx, miny, maxx, maxy = b["bounds"]
                if maxx < tx0 or minx > tx1 or maxy < ty1 or miny > ty0:
                    continue
                c, v = _sum_inside(b, tx0, ty0, gr["dx"], gr["dy"], gr["shape"],
                                   [crop.astype(np.float64), valid.astype(np.float64)])
                acc[b["block_lgd"]][0] += c
                acc[b["block_lgd"]][1] += v
            print(f"{sub} {p.name} done", flush=True)
        for b in blocks:
            c, v = acc[b["block_lgd"]]
            r = res[b["block_lgd"]]
            r[f"worldcover_{year}_cropland_share"] = c / v if v else None
            # valid pixels x (10 m)^2 approx (equal-angle pixels; latitude-corrected) vs polygon area: coverage check
            lat = (b["bounds"][1] + b["bounds"][3]) / 2
            px_km2 = (1 / 12000 * 111.32) ** 2 * math.cos(math.radians(lat))
            r[f"worldcover_{year}_pixel_coverage"] = (v * px_km2) / b["area_km2"] if b["area_km2"] else None
    rows = list(res.values())
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "block_static_covariates.csv"
    fields = list(rows[0])
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6f}" if isinstance(v, float) else ("" if v is None else v)) for k, v in r.items()})
    manifest["outputs"]["block_static_covariates.csv"] = sha256_file(path)
    manifest["blocks"] = len(rows)
    manifest["population_by_state"] = {s: round(sum(r["worldpop_2020_population"] for r in rows if r["state"] == s))
                                       for s in STATES}
    manifest["cell_size_pixels"] = CELL
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("worldpop-npy", "zonal"))
    a = ap.parse_args(argv)
    out = worldpop_npy() if a.cmd == "worldpop-npy" else zonal()
    print(json.dumps({k: v for k, v in out.items() if k != "inputs"}, indent=1, default=str)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
