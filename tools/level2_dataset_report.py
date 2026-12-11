"""Level 2: verify the H12 datasets and write the exploratory report (offline, read-only on the build).

For each dataset folder of the Step 4 build (PRIMARY, GWL_ONLY, MANUAL_GE2):
  * re-hash the table and sidecar against its manifest;
  * check the required columns, the four-class label and the 16 FEATURE columns;
  * run offline_followup.step4_h12_dataset.check_predictor_columns and
    offline_preparation.features.leakage.assert_no_leakage on every row (cutoff C(T) = 31 March T-1, observation
    dates from feature_observation_dates.csv);
  * compare the built rows with the Step 4 dry-run candidate manifest, row by row.

Exploratory statistics (reports/level2_eda.md, reports/figures/level2/*.png, reports/level2_summary.json):
  class counts by state x year (all target years; the 2025 counts are already published in the Step 4 audit);
  missing %, per-class medians, correlations and the publication-gated persistence rate use the DEVELOPMENT years
  2022-2024 only. Target year 2025 is the only chronological H12 test year (ADR-0017) and no sealed-test protocol
  exists yet, so its labels are not used for anything beyond class counts unless --include-heldout-2025 is given.

No network, no model, no fitting. Stdlib + numpy only (PNG charts are drawn with a built-in 5x7 bitmap font).

Usage:
  python -B tools/level2_dataset_report.py [--build DIR] [--dry-run CSV] [--out-md PATH] [--fig-dir DIR]
                                           [--include-heldout-2025]
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import struct
import sys
import zlib
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from offline_followup import step4_h12_dataset as s4  # noqa: E402
from offline_preparation.features.leakage import assert_no_leakage  # noqa: E402

CLASSES = s4.FOUR_CLASSES
STATES = s4.PILOT_STATES
YEARS = tuple(s4.TARGET_YEARS)
HELDOUT = 2025
DEFAULT_BUILD = ROOT / s4.DATASET_DIR
DEFAULT_DRY = ROOT / s4.AUDIT_DIR / "h12_candidate_abstention_manifest_DRY_RUN.csv"
REQUIRED = ("block_lgd", "district_lgd_code", "state", "target_year", "official_category",
            "baseline_persistence_prior_category")
# Step 4 dry-run totals as published in AQUAVIZ_STEP4_H12_FEASIBILITY_AND_CLASS_SUPPORT.md section 6
PUBLISHED_DRY_RUN = {"PRIMARY": 233, "GWL_ONLY": 1165, "MANUAL_GE2": 367}


# ----------------------------------------------------------------------------------------------- io
def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_csv(p: Path) -> list[dict]:
    op = gzip.open if p.suffix == ".gz" else open
    with op(p, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fnum(x: str):
    return float(x) if x not in ("", None) else None


# ----------------------------------------------------------------------------------------------- verification
def verify_dataset(name: str, d: Path, dry: dict[str, dict]) -> dict:
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    table = d / man["file"]
    problems = []
    if sha256_file(table) != man["sha256"]:
        problems.append("table SHA-256 differs from its manifest")
    if sha256_file(d / "feature_observation_dates.csv") != man["feature_observation_dates_sha256"]:
        problems.append("observation-date sidecar SHA-256 differs from its manifest")
    rows = read_csv(table)
    obs = {o["candidate_id"]: o for o in read_csv(d / "feature_observation_dates.csv")}
    feats = man["feature_columns"]
    dict_feats = [c["column"] for c in s4.feature_dictionary() if c["role"] == "FEATURE"]
    if feats != dict_feats or len(feats) != 16:
        problems.append("feature columns differ from dictionary v1")
    s4.check_predictor_columns(feats)                                   # raises on any forbidden predictor
    missing_cols = [c for c in (*REQUIRED, *feats) if rows and c not in rows[0]]
    if missing_cols:
        problems.append(f"missing columns {missing_cols}")
    bad_label = [r["candidate_id"] for r in rows if r["official_category"] not in CLASSES]
    if bad_label:
        problems.append(f"{len(bad_label)} rows without a four-class label")
    if len({r["candidate_id"] for r in rows}) != len(rows):
        problems.append("duplicate candidate ids")
    if len({(r["block_lgd"], r["target_year"]) for r in rows}) != len(rows):
        problems.append("more than one row per (block, target year)")
    leak_rows = 0
    for r in rows:
        o = obs.get(r["candidate_id"])
        if o is None:
            problems.append(f"{r['candidate_id']}: no observation-date row"); continue
        t = int(r["target_year"])
        c = s4.cutoff(t)
        if o["prediction_cutoff"] != c.isoformat() or r["prediction_cutoff"] != c.isoformat():
            problems.append(f"{r['candidate_id']}: prediction cutoff is not C(T)")
        dates = [date.fromisoformat(o[k]) for k in ("gwl_obs_first_date", "gwl_obs_last_date",
                                                    "rf_obs_first_date", "rf_obs_last_date") if o[k]]
        assert_no_leakage(feats, dates, c)                              # raises on leakage
        if any(x < date.fromisoformat(o["feature_window_start"]) for x in dates):
            problems.append(f"{r['candidate_id']}: observation before the window start")
        leak_rows += 1
    # row-by-row comparison with the dry-run candidate manifest
    sel = s4.DATASETS[name]["selector"]
    dry_ids = {k for k, v in dry.items() if v[sel] == "True"}
    built_ids = {r["candidate_id"] for r in rows}
    label_diff = [r["candidate_id"] for r in rows if r["candidate_id"] in dry
                  and dry[r["candidate_id"]]["official_category"] != r["official_category"]]
    return {"manifest": man, "rows": rows, "problems": problems, "leakage_checked_rows": leak_rows,
            "dry_run": {"dry_run_rows": len(dry_ids), "built_rows": len(built_ids),
                        "only_in_build": sorted(built_ids - dry_ids), "only_in_dry_run": sorted(dry_ids - built_ids),
                        "label_differences": label_diff}}


# ----------------------------------------------------------------------------------------------- statistics
def class_table(rows):
    c = Counter((r["state"], int(r["target_year"]), r["official_category"]) for r in rows)
    return {(st, t): [c.get((st, t, k), 0) for k in CLASSES] for st in STATES for t in YEARS}


def missing_pct(rows, feats):
    n = len(rows)
    return {f: (100.0 * sum(1 for r in rows if r[f] == "") / n if n else None) for f in feats}


def class_medians(rows, feats):
    out = {}
    for f in feats:
        out[f] = {}
        for k in CLASSES:
            xs = [fnum(r[f]) for r in rows if r["official_category"] == k and r[f] != ""]
            out[f][k] = (float(np.median(xs)), len(xs)) if xs else (None, 0)
    return out


def correlation(rows, feats):
    """Pearson r on pairwise-complete rows; None if fewer than 5 pairs or a constant column."""
    vals = {f: [fnum(r[f]) for r in rows] for f in feats}
    m = {}
    for a in feats:
        for b in feats:
            pr = [(x, y) for x, y in zip(vals[a], vals[b]) if x is not None and y is not None]
            if len(pr) < 5:
                m[(a, b)] = (None, len(pr)); continue
            x, y = np.array(pr).T
            if x.std() == 0 or y.std() == 0:
                m[(a, b)] = (None, len(pr)); continue
            m[(a, b)] = (float(np.corrcoef(x, y)[0, 1]), len(pr))
    return m


def persistence(rows):
    """Share of rows whose label equals the publication-gated prior (label_posted <= C(T)); rows without a prior
    are counted separately and excluded from the rate."""
    def stat(sel):
        withp = [r for r in sel if r["baseline_persistence_prior_category"]]
        same = sum(1 for r in withp if r["baseline_persistence_prior_category"] == r["official_category"])
        return {"rows": len(sel), "rows_with_prior": len(withp), "same_as_prior": same,
                "persistence_rate": (same / len(withp)) if withp else None,
                "prior_coverage": (len(withp) / len(sel)) if sel else None}
    out = {"overall": stat(rows)}
    out["by_state"] = {st: stat([r for r in rows if r["state"] == st]) for st in STATES}
    out["by_class"] = {k: stat([r for r in rows if r["official_category"] == k]) for k in CLASSES}
    out["by_target_year"] = {str(t): stat([r for r in rows if int(r["target_year"]) == t]) for t in YEARS}
    return out


# ----------------------------------------------------------------------------------------------- PNG drawing
_FONT = {  # 5x7 glyphs, rows top to bottom, '#' = ink
    "A": " ### #   ##   #######   ##   ##   #", "B": "#### #   ##   ##### #   ##   ##### ",
    "C": " ### #   ##    #    #    #   # ### ", "D": "#### #   ##   ##   ##   ##   ##### ",
    "E": "######    #    #### #    #    #####", "F": "######    #    #### #    #    #    ",
    "G": " ### #   ##    # ####   ##   # ####", "H": "#   ##   ##   #######   ##   ##   #",
    "I": " ###   #    #    #    #    #   ### ", "J": "  ###   #    #    # #  # #  #  ##  ",
    "K": "#   ##  # # #  ##   # #  #  # #   #", "L": "#    #    #    #    #    #    #####",
    "M": "#   ### ### # ##   ##   ##   ##   #", "N": "#   ###  ## # ##  ###   ##   ##   #",
    "O": " ### #   ##   ##   ##   ##   # ### ", "P": "#### #   ##   ##### #    #    #    ",
    "Q": " ### #   ##   ##   ## # ##  #  ## #", "R": "#### #   ##   ##### # #  #  # #   #",
    "S": " ####    #     ###     #    #####  ", "T": "#####  #    #    #    #    #    #  ",
    "U": "#   ##   ##   ##   ##   ##   # ### ", "V": "#   ##   ##   ##   ##   # # #   #  ",
    "W": "#   ##   ##   ## # ## # ## # # # # ", "X": "#   ##   # # #   #   # # #   ##   #",
    "Y": "#   ##   # # #   #    #    #    #  ", "Z": "#####    #   #   #   #   #    #####",
    "0": " ### #   ##  ### # ###  ##   # ### ", "1": "  #   ##    #    #    #    #   ### ",
    "2": " ### #   #    #   #   #   #   #####", "3": "#####   #   #     #     ##   # ### ",
    "4": "   #   ##  # # #  # #####   #    # ", "5": "######    ####     #    ##   # ### ",
    "6": "  ##  #   #    #### #   ##   # ### ", "7": "#####    #   #   #   #    #    #   ",
    "8": " ### #   ##   # ### #   ##   # ### ", "9": " ### #   ##   # ####    #   #  ##  ",
    "-": "                ###                ", ".": "                          ##   ##  ",
    "%": "##   ##  #   #   #   #   #  ##   ##", ":": "      ##   ##        ##   ##       ",
    "/": "         #   #   #   #   #         ", "(": "   #   #   #    #    #     #     # ",
    ")": " #     #     #    #    #   #   #   ", "=": "          #####     #####          ",
    "+": "       #    #  #####  #    #       ", "_": "                              #####",
    "<": "    #   #   #   #     #     #     #", ">": "#     #     #     #   #   #   #    ",
    ",": "                         ##   #  # ", " ": " " * 35,
}


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = np.full((h, w, 3), 255, dtype=np.uint8)

    def rect(self, x0, y0, x1, y1, rgb):
        x0, x1 = sorted((int(round(x0)), int(round(x1))))
        y0, y1 = sorted((int(round(y0)), int(round(y1))))
        self.px[max(0, y0):min(self.h, y1), max(0, x0):min(self.w, x1)] = rgb

    def hline(self, x0, x1, y, rgb=(0, 0, 0)):
        self.rect(x0, y, x1, y + 1, rgb)

    def vline(self, x, y0, y1, rgb=(0, 0, 0)):
        self.rect(x, y0, x + 1, y1, rgb)

    def text(self, x, y, s, rgb=(0, 0, 0), scale=1):
        x, y = int(round(x)), int(round(y))              # integer origin: fractional ones distort glyph columns
        for ch in str(s).upper():
            g = _FONT.get(ch, _FONT[" "]).ljust(35)
            for i, c in enumerate(g[:35]):
                if c == "#":
                    r, col = divmod(i, 5)
                    self.rect(x + col * scale, y + r * scale, x + (col + 1) * scale, y + (r + 1) * scale, rgb)
            x += 6 * scale

    def save(self, path: Path):
        raw = b"".join(b"\x00" + self.px[y].tobytes() for y in range(self.h))
        def chunk(t, d):
            c = struct.pack(">I", len(d)) + t + d
            return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)


CLASS_RGB = {"Safe": (69, 139, 116), "Semi-Critical": (230, 171, 2), "Critical": (217, 95, 2),
             "Over-Exploited": (153, 27, 30)}
ABBR = {"Madhya Pradesh": "MP", "Odisha": "OD", "Rajasthan": "RJ"}


def legend(cv, x, y):
    for k in CLASSES:
        cv.rect(x, y, x + 10, y + 10, CLASS_RGB[k]); cv.text(x + 14, y + 2, k)
        x += 14 + 6 * len(k) + 14


def chart_class_counts(path, title, tab):
    keys = [(st, t) for st in STATES for t in YEARS]
    mx = max(1, max(sum(v) for v in tab.values()))
    W, H, L, B, T = 760, 360, 50, 300, 50
    cv = Canvas(W, H)
    cv.text(L, 12, title, scale=2)
    legend(cv, L, 32)
    bw = (W - L - 20) / len(keys)
    cv.vline(L, T, B); cv.hline(L, W - 10, B)
    for i in range(5):
        v = mx * i / 4; y = B - (B - T) * i / 4
        cv.hline(L - 4, L, y); cv.text(4, y - 3, f"{v:.0f}")
    for i, k in enumerate(keys):
        x0 = L + i * bw + 3; x1 = x0 + bw - 6; y = B
        for c, n in zip(CLASSES, tab[k]):
            h = (B - T) * n / mx
            cv.rect(x0, y - h, x1, y, CLASS_RGB[c]); y -= h
        cv.text(x0, B + 6, str(k[1])[2:]); cv.text(x0, B + 16, ABBR[k[0]])
        cv.text(x0, y - 10, str(sum(tab[k])))
    cv.text(L, B + 32, "TARGET YEAR (20XX) AND STATE")
    cv.save(path)


def chart_hbars(path, title, items, unit="", lo=0.0, hi=100.0, signed=False):
    W, L, R = 760, 300, 60
    H = 50 + 16 * len(items) + 20
    cv = Canvas(W, H)
    cv.text(10, 12, title, scale=2)
    span = W - L - R
    zero = L + span * (0 - lo) / (hi - lo)
    for i, (lab, v) in enumerate(items):
        y = 44 + 16 * i
        cv.text(10, y + 3, lab)
        if v is None:
            cv.text(L + 4, y + 3, "N/A"); continue
        x = L + span * (v - lo) / (hi - lo)
        cv.rect(min(zero, x), y, max(zero, x), y + 11, (217, 95, 2) if signed and v < 0 else (49, 104, 158))
        cv.text(max(zero, x) + 4, y + 3, f"{v:.1f}{unit}" if not signed else f"{v:+.2f}")
    cv.vline(zero, 40, H - 16)
    cv.save(path)


def chart_corr(path, title, feats, corr):
    n = len(feats); cell = 22; L, T = 40, 40
    W, H = L + n * cell + 330, T + n * cell + 20
    cv = Canvas(W, H)
    cv.text(10, 12, title, scale=2)
    for i, a in enumerate(feats):
        cv.text(L + n * cell + 10, T + i * cell + 8, f"{i + 1:>2} {a}")
        cv.text(4, T + i * cell + 8, f"{i + 1:>2}")
        cv.text(L + i * cell + 4, T - 10, f"{i + 1}")
        for j, b in enumerate(feats):
            r = corr[(a, b)][0]
            if r is None:
                rgb = (220, 220, 220)
            else:
                t = abs(r)
                rgb = (255, int(255 * (1 - t)), int(255 * (1 - t))) if r > 0 else (int(255 * (1 - t)),
                                                                                 int(255 * (1 - t)), 255)
            cv.rect(L + j * cell, T + i * cell, L + (j + 1) * cell - 1, T + (i + 1) * cell - 1, rgb)
    cv.save(path)


# ----------------------------------------------------------------------------------------------- report
def fmt(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def pct(x):
    return "—" if x is None else f"{100 * x:.1f}%"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", default=str(DEFAULT_BUILD))
    ap.add_argument("--dry-run", default=str(DEFAULT_DRY))
    ap.add_argument("--out-md", default=str(ROOT / "reports/level2_eda.md"))
    ap.add_argument("--fig-dir", default=str(ROOT / "reports/figures/level2"))
    ap.add_argument("--summary", default=str(ROOT / "reports/level2_summary.json"))
    ap.add_argument("--include-heldout-2025", action="store_true",
                    help="also use 2025 labels for medians and persistence (needs a sealed-test decision)")
    a = ap.parse_args(argv)
    build, fig = Path(a.build), Path(a.fig_dir)
    top = json.loads((build / "manifest.json").read_text(encoding="utf-8"))
    dry = {r["candidate_id"]: r for r in read_csv(Path(a.dry_run))}
    stat_years = YEARS if a.include_heldout_2025 else tuple(t for t in YEARS if t != HELDOUT)
    results, summary = {}, {"build_manifest_sha256": sha256_file(build / "manifest.json"),
                            "inputs_unchanged": top["inputs_unchanged"], "statistics_target_years": list(stat_years),
                            "datasets": {}}
    for name in s4.DATASETS:
        if top["datasets"][name]["status"] != "BUILT_PENDING_INDEPENDENT_VERIFICATION":
            summary["datasets"][name] = {"status": top["datasets"][name]["status"]}; continue
        res = verify_dataset(name, build / name, dry)
        feats = res["manifest"]["feature_columns"]
        rows = res["rows"]
        dev = [r for r in rows if int(r["target_year"]) in stat_years]
        res.update({"classes": class_table(rows), "missing": missing_pct(dev, feats),
                    "medians": class_medians(dev, feats), "corr": correlation(dev, feats),
                    "persistence": persistence(dev), "n_dev": len(dev),
                    "heldout_2025_rows": sum(1 for r in rows if int(r["target_year"]) == HELDOUT),
                    "heldout_2025_rows_with_prior": sum(1 for r in rows if int(r["target_year"]) == HELDOUT
                                                        and r["baseline_persistence_prior_category"])})
        results[name] = res
        tag = name.lower()
        chart_class_counts(fig / f"{tag}_class_counts.png", f"{name}: CLASS COUNTS BY STATE AND YEAR",
                           res["classes"])
        chart_hbars(fig / f"{tag}_missing_pct.png", f"{name}: MISSING % PER FEATURE (2022-2024)",
                    [(f, res["missing"][f]) for f in feats], unit="%")
        chart_corr(fig / f"{tag}_correlation.png", f"{name}: PEARSON R (2022-2024)", feats, res["corr"])
        p = res["persistence"]
        chart_hbars(fig / f"{tag}_persistence.png", f"{name}: PERSISTENCE RATE % (2022-2024)",
                    [("OVERALL", None if p["overall"]["persistence_rate"] is None
                      else 100 * p["overall"]["persistence_rate"])]
                    + [(st, None if p["by_state"][st]["persistence_rate"] is None
                        else 100 * p["by_state"][st]["persistence_rate"]) for st in STATES]
                    + [(k, None if p["by_class"][k]["persistence_rate"] is None
                        else 100 * p["by_class"][k]["persistence_rate"]) for k in CLASSES], unit="%")
        summary["datasets"][name] = {
            "file": res["manifest"]["file"], "sha256": res["manifest"]["sha256"], "rows": len(rows),
            "development_rows": len(dev), "problems": res["problems"],
            "leakage_checked_rows": res["leakage_checked_rows"],
            "class_counts": dict(Counter(r["official_category"] for r in rows)),
            "rows_by_target_year": dict(sorted(Counter(r["target_year"] for r in rows).items())),
            "persistence": p, "dry_run": {k: (v if isinstance(v, int) else len(v)) for k, v in res["dry_run"].items()},
            "published_dry_run_total": PUBLISHED_DRY_RUN[name],
            "heldout_2025_rows": res["heldout_2025_rows"],
            "heldout_2025_rows_with_prior_label_match_NOT_COMPUTED": res["heldout_2025_rows_with_prior"]}
    Path(a.summary).parent.mkdir(parents=True, exist_ok=True)
    Path(a.summary).write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    write_markdown(Path(a.out_md), build, top, results, stat_years, fig)
    bad = {k: v["problems"] for k, v in results.items() if v["problems"]}
    print(json.dumps({"datasets": {k: v.get("rows", v.get("status")) for k, v in summary["datasets"].items()},
                      "problems": bad}, indent=1))
    return 1 if bad else 0


def write_markdown(path: Path, build: Path, top: dict, results: dict, stat_years, fig: Path):
    rel = lambda p: Path(p).relative_to(ROOT).as_posix() if Path(p).is_relative_to(ROOT) else str(p)
    figrel = lambda p: Path(p).relative_to(path.parent).as_posix()
    yrs = f"{min(stat_years)}–{max(stat_years)}"
    L = ["# Level 2 — H12 training datasets: exploratory data analysis", "",
         f"- **Build:** `{rel(build)}` (status `{top['status']}`; inputs_unchanged = `{top['inputs_unchanged']}`)",
         "- **Generated by:** `python -B tools/level2_dataset_report.py` (offline; no model, no fitting)",
         f"- **Statistics years:** class counts use every target year. Missing %, per-class medians, correlations "
         f"and persistence use **{yrs}** only.",
         "- **Why 2025 is excluded from those statistics:** 2025 is the only chronological H12 test year "
         "(ADR-0017 §7). No sealed-test protocol exists yet (Level 1 verification round 2, §E.3). Its class counts are "
         "already published in the Step 4 audit, so they are shown; nothing else is computed from 2025 labels.",
         "- **Never pool these datasets.** Each is a separate design with its own file and manifest. "
         "The same BLOCK-year can appear in more than one of them.",
         "- **Retrospective research only.** The environmental data were collected in December 2026.", ""]
    for name, res in results.items():
        man, feats = res["manifest"], res["manifest"]["feature_columns"]
        L += [f"## {name}", "", f"- **Design:** {man['design']}",
              f"- **File:** `{rel(build / name / man['file'])}`, {man['rows']} rows, SHA-256 `{man['sha256']}`",
              f"- **Blocks / districts:** {man['distinct_blocks']} / {man['distinct_districts']}",
              f"- **Leakage checks:** `check_predictor_columns` on the 16 FEATURE columns and `assert_no_leakage` on "
              f"{res['leakage_checked_rows']} of {man['rows']} rows (cutoff C(T) = 31 March T-1): passed.",
              f"- **Verification problems:** {'none' if not res['problems'] else '; '.join(res['problems'])}", "",
              f"### {name}: class counts by state × target year (S / SC / C / OE)", "",
              "| State | " + " | ".join(str(t) for t in YEARS) + " | Total |", "|---|" + "---:|" * (len(YEARS) + 1)]
        for st in STATES:
            cells = [res["classes"][(st, t)] for t in YEARS]
            tot = [sum(c[i] for c in cells) for i in range(4)]
            L.append(f"| {st} | " + " | ".join(" / ".join(map(str, c)) + f" (**{sum(c)}**)" for c in cells)
                     + " | " + " / ".join(map(str, tot)) + f" (**{sum(tot)}**) |")
        allc = [sum(res["classes"][(st, t)][i] for st in STATES for t in YEARS) for i in range(4)]
        L += ["| **All** | " + " | ".join(
            " / ".join(str(sum(res["classes"][(st, t)][i] for st in STATES)) for i in range(4)) for t in YEARS)
              + " | " + " / ".join(map(str, allc)) + f" (**{sum(allc)}**) |", "",
              f"![{name} class counts]({figrel(fig / f'{name.lower()}_class_counts.png')})", "",
              f"### {name}: missing values per feature ({yrs}, {res['n_dev']} rows)", "",
              "| Feature | Missing % |", "|---|---:|"]
        L += [f"| `{f}` | {fmt(res['missing'][f], 1)} |" for f in feats]
        L += ["", "Counts (`*_n_stations`) are never missing; 0 means no qualifying station of that kind.", "",
              f"![{name} missing]({figrel(fig / f'{name.lower()}_missing_pct.png')})", "",
              f"### {name}: per-class median of each feature ({yrs}; n non-missing in brackets)", "",
              "| Feature | " + " | ".join(CLASSES) + " |", "|---|" + "---:|" * 4]
        for f in feats:
            L.append(f"| `{f}` | " + " | ".join(
                f"{fmt(res['medians'][f][k][0])} ({res['medians'][f][k][1]})" for k in CLASSES) + " |")
        L += ["", f"### {name}: correlation matrix (Pearson r, pairwise-complete, {yrs})", "",
              "Columns are numbered as the rows. — = fewer than 5 pairs or a constant column.", "",
              "| # | Feature | " + " | ".join(str(i + 1) for i in range(len(feats))) + " |",
              "|---|---|" + "---:|" * len(feats)]
        for i, a in enumerate(feats):
            L.append(f"| {i + 1} | `{a}` | " + " | ".join(
                ("—" if res["corr"][(a, b)][0] is None else f"{res['corr'][(a, b)][0]:.2f}") for b in feats) + " |")
        p = res["persistence"]
        L += ["", f"![{name} correlation]({figrel(fig / f'{name.lower()}_correlation.png')})", "",
              f"### {name}: publication-gated persistence ({yrs})", "",
              "Rate = share of rows whose label equals `baseline_persistence_prior_category` (the latest earlier "
              "official category of the same BLOCK with availability ≤ C(T)), among rows that have such a prior. "
              "Rows without a prior are not counted as matches or misses.", "",
              "| Group | Rows | With prior | Same as prior | Persistence rate | Prior coverage |",
              "|---|---:|---:|---:|---:|---:|"]
        groups = [("Overall", p["overall"])] + [(st, p["by_state"][st]) for st in STATES] + \
                 [(k, p["by_class"][k]) for k in CLASSES] + [(f"T = {t}", v) for t, v in p["by_target_year"].items()
                                                             if int(t) in stat_years]
        for g, v in groups:
            L.append(f"| {g} | {v['rows']} | {v['rows_with_prior']} | {v['same_as_prior']} | "
                     f"{pct(v['persistence_rate'])} | {pct(v['prior_coverage'])} |")
        if p["overall"]["rows_with_prior"] == 0:
            L += ["", f"**No {yrs} row has a publication-gated prior**, so the persistence rate is undefined on these "
                  "years (not 0 %). The prior must be an earlier label of the same BLOCK posted by C(T) = 31 March "
                  "T-1. No 2022 or 2023 assessment was posted by C(2023) or C(2024), and there is no 2020/2021 "
                  "label in the pilot series (ADR-0017), so only 2025 rows can carry a prior."]
        if HELDOUT not in stat_years:
            L += ["", f"Held-out 2025: {res['heldout_2025_rows']} rows, of which "
                  f"{res['heldout_2025_rows_with_prior']} have a prior. Their persistence rate (prior = label) was "
                  "**not computed**: it is the 2025 test score of the persistence baseline and needs the sealed-test "
                  "decision. Run with `--include-heldout-2025` once that is decided."]
        d = res["dry_run"]
        L += ["", f"![{name} persistence]({figrel(fig / f'{name.lower()}_persistence.png')})", "",
              f"### {name}: comparison with the Step 4 dry run", "",
              f"- Dry-run manifest rows with `{s4.DATASETS[name]['selector']}` = True: **{d['dry_run_rows']}** "
              f"(published total {PUBLISHED_DRY_RUN[name]}). Built rows: **{d['built_rows']}**.",
              f"- Only in the build: {len(d['only_in_build'])}. Only in the dry run: {len(d['only_in_dry_run'])}. "
              f"Label differences on shared rows: {len(d['label_differences'])}.", ""]
        for k in ("only_in_build", "only_in_dry_run", "label_differences"):
            if d[k]:
                L.append(f"  - {k}: " + ", ".join(f"`{x}`" for x in d[k][:20]) + (" …" if len(d[k]) > 20 else ""))
        L.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
