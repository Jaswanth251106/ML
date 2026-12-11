"""Level 7C: H12 feature tables v2 (operator-approved 2026-12-11). No model training.

Rows: the Level 7B GWL + IMD design (GWL-only eligible BLOCK-years of MP, OD, RJ and Kerala; the IMD gate never
binds), rebuilt with the unchanged Step 4 code on the Level 7B label file. Two tables, never pooled:
  GWL_IMD_PRIMARY        all v2 columns
  GWL_ONLY_SENSITIVITY   same rows, without the IMD rainfall columns

Columns (see h12_feature_dictionary_v2.csv for source, vintage, publication date, unit and availability):
  v1 GWL depth features (Step 4 code, reproduced against the Level 2 table); station counts as QUALITY only;
  prior_published_category (ADR-0019 D1, approved dates; MISSING otherwise); years_since_prior (ADR-0019 D1 forbids
  it as a predictor: kept as an ADR_BLOCKED column); Sen's slope of pre-/post-monsoon depth 2020..T-2 per mode;
  IMD monsoon and water-year totals and anomalies (publication dates UNKNOWN: not predictors until evidenced);
  WorldCover cropland share (latest vintage published <= C(T)); WorldPop 2020 density; state; state-year z-scores.

    .venv_geo\\Scripts\\python.exe -m level7c_features.build_v2
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from level7b_more_data import h12_extension as hx  # noqa: E402
from level7c_features import checks  # noqa: E402
from offline_followup import step3_v3_corrections as v3  # noqa: E402
from offline_followup import step4_h12_dataset as s4  # noqa: E402
from tools.level7a_prior_category_coverage import prior as prior_rule  # noqa: E402

RELEASE = "level7c_features_v2_20261211"
OUT = ROOT / "data/processed/h12" / RELEASE
AUDIT = ROOT / "data/audit/level7c"
APPROVED = ROOT / "config/label_availability_approved.json"
PRIOR_ONLY = ROOT / "data/processed/groundwater_labels/level7a_prior_only_20261211/prior_only_labels.csv"
STATIC = ROOT / "data/interim/level7c/static/block_static_covariates.csv"
STATIC_MANIFEST = ROOT / "data/interim/level7c/static/manifest.json"
LEVEL2_GWL_ONLY = ROOT / "data/processed/h12/step4_h12_20261210/GWL_ONLY/h12_feature_table_gwl_only_sensitivity.csv.gz"
L7B_MANIFEST = ROOT / "data/audit/level7b/level7b_candidate_manifest.csv.gz"
LABEL_MANIFEST = ROOT / hx.LABEL_OUT / "manifest.json"
IMD_DIR = ROOT / hx.IMD
SELECTOR = "sensitivity_gwl_only_eligible_NOT_AUTHORIZED"
MODES = ("manual", "telemetric")
DEPTH = ("pre_monsoon_depth_m", "post_monsoon_depth_m", "fluctuation_m", "window_median_depth_m",
         "march_recession_depth_m")
TREND_FIRST_YEAR = 2020
IMD_FIRST_YEAR = 2018
WORLDCOVER = [("2020", "2021-10-20"), ("2021", "2022-10-28")]       # (map year, publication date)
WORLDPOP_PUB = "2020-06-20"
TABLES = {"GWL_IMD_PRIMARY": "h12_v2_feature_table_gwl_imd_primary.csv.gz",
          "GWL_ONLY_SENSITIVITY": "h12_v2_feature_table_gwl_only_sensitivity.csv.gz"}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fmt(x, nd: int = 4) -> str:
    return "" if x is None else f"{x:.{nd}f}"


def _f(s: str):
    return float(s) if s not in ("", None) else None


# ------------------------------------------------------------------------------------------------ dictionary
GWL_SRC = "India-WRIS GWL reconciled_five_state_v1 (Step 3 v3 / Step 4 gates), GGZ/HGZ strict depth, sign-restricted"
OBS = "OK_OBSERVATION_DATE_LE_CUTOFF"


def dictionary() -> list[dict]:
    R = []

    def add(col, role, definition, unit="", span="", source="", vintage="", pub="", avail="", tables="BOTH"):
        R.append({"column": col, "role": role, "definition": definition, "unit": unit, "time_span": span,
                  "source": source, "vintage": vintage, "publication_date": pub, "availability_status": avail,
                  "allowed_as_predictor": role == "FEATURE", "tables": tables})

    for c, role, d in (("candidate_id", "ID", "block_lgd|target_year|source_record_id (Step 4)"),
                       ("state", "ID", "state of the label row"),
                       ("target_year", "ID", "official assessment year T (target date 31 March T)"),
                       ("block_lgd", "ID", "LGD block code (certified identity; BM_BLOCK_2017 polygon)"),
                       ("district_lgd_code", "GROUP", "LGD district: grouping key for district-held-out evaluation"),
                       ("official_category", "TARGET", "four-class GEC category of the cited official document"),
                       ("prediction_cutoff", "AUDIT_ONLY", "C(T) = 31 March T-1"),
                       ("label_availability_approved", "AUDIT_ONLY",
                        "availability of this row's own label under config/label_availability_approved.json"),
                       ("fit_eligible_heldout_2023", "AUDIT_ONLY", "T < 2023 and own label available by C(2023)"),
                       ("fit_eligible_heldout_2024", "AUDIT_ONLY", "T < 2024 and own label available by C(2024)"),
                       ("fit_eligible_heldout_2025", "AUDIT_ONLY", "T < 2025 and own label available by C(2025)"),
                       ("source_record_id", "AUDIT_ONLY", "Step 2 v2 record id of the label"),
                       ("source_document_sha256", "AUDIT_ONLY", "SHA-256 of the cited label document")):
        add(c, role, d)
    for m in MODES:
        src = f"{GWL_SRC}, {m.title()} mode, stations passing the >= 4 same-cycle gate"
        add(f"gwl_{m}_n_stations", "QUALITY", f"{src}: stations in the block (v1 feature; removed as predictor in v2)",
            "count", "1 Apr T-2 .. 31 Mar T-1", "India-WRIS GWL", "collected Dec 2026", "", OBS)
        for col, d, span in (
                ("pre_monsoon_depth_m", "median over stations of the station median depth", "1 Apr-31 May T-2"),
                ("post_monsoon_depth_m", "median over stations of the station median depth", "1 Oct-31 Dec T-2"),
                ("fluctuation_m", "median over stations of (pre - post); positive = shallower after monsoon",
                 "T-2 cycle"),
                ("window_median_depth_m", "median over stations of the station median depth", "1 Apr T-2 .. 31 Mar T-1"),
                ("march_recession_depth_m", "median over stations of their March median", "1-31 Mar T-1")):
            add(f"gwl_{m}_{col}", "FEATURE", f"{src}: {d} (v1, unchanged)", "m", span, "India-WRIS GWL",
                "observations in the window", "", OBS)
            add(f"gwl_{m}_{col}_state_year_z", "FEATURE",
                f"z-score of gwl_{m}_{col} within (state, target year) over this table's rows (sample sd); missing "
                "if fewer than 5 values or zero spread", "sd", span, "derived", "", "", OBS)
        for season in ("pre_monsoon", "post_monsoon"):
            add(f"gwl_{m}_{season}_trend_m_per_yr", "FEATURE",
                f"{GWL_SRC}, {m.title()} mode: median over the block's stations of the station Theil-Sen slope of "
                f"its yearly {season.replace('_', '-')} median depth (Apr-May / Oct-Dec of year Y) over Y = 2020..T-2; "
                "a station needs >= 2 years; positive = deepening; missing if no station qualifies",
                "m/year", "Apr 2020 .. Dec T-2", "India-WRIS GWL", "observations <= C(T)", "", OBS)
        add(f"gwl_{m}_trend_n_stations", "QUALITY", f"{m.title()}: stations contributing to the pre-monsoon trend",
            "count", "", "derived", "", "", OBS)
        add(f"gwl_{m}_trend_max_years", "QUALITY", f"{m.title()}: most years any contributing station has (pre)",
            "count", "", "derived", "", "", OBS)
    add("prior_published_category", "FEATURE",
        "ADR-0019 D1: the most recent official category of the same certified block with approved availability "
        "<= C(T) (Step 2 v2 + Kerala rows, 2017/2020 PRIOR-ONLY rows); MISSING otherwise",
        "category", "labels published <= C(T)", "CGWB GEC assessments", "2017-2025",
        "config/label_availability_approved.json", "OK_APPROVED_LABEL_DATE_LE_CUTOFF")
    add("years_since_prior", "ADR_BLOCKED",
        "T minus the assessment year of prior_published_category. ADR-0019 D1 forbids the prior's age as an input; "
        "kept for audit until the operator amends ADR-0019. Under the approved dates it is a near-constant of T "
        "(2023: 3, 2024: 2, 2025: 2)", "years", "", "derived", "", "", "FORBIDDEN_BY_ADR_0019_D1")
    imd = "IMD 0.25-degree gridded daily rainfall (IMD_RF25_GRIDDED, Level 7B block release), area-weighted"
    pend = ("UNKNOWN_PUBLICATION_DATE: ADR-0019 D3 needs the vintage published <= C(T); the yearly files holding "
            "Jan-Mar T-1 cannot have been published by C(T); no release dates evidenced")
    for col, d, unit, span in (
            ("imd_monsoon_jjas_total_mm", "Jun-Sep T-2 total", "mm", "1 Jun-30 Sep T-2"),
            ("imd_water_year_total_mm", "1 Apr T-2 .. 31 Mar T-1 total", "mm", "1 Apr T-2 .. 31 Mar T-1"),
            ("imd_water_year_anomaly_pct", "water-year total vs the block's mean water-year total over 2018-19 .. "
             "(T-2)-(T-1), in percent", "%", "Apr 2018 .. 31 Mar T-1"),
            ("imd_monsoon_anomaly_pct", "JJAS total vs the block's mean JJAS total over 2018 .. T-2, in percent", "%",
             "Jun 2018 .. Sep T-2")):
        add(col, "FEATURE_PENDING_AVAILABILITY", f"{imd}: {d}", unit, span, "IMD Pune (imdpune.gov.in)",
            "yearly files 2018-2025, downloaded Dec 2026", "UNKNOWN", pend, tables="GWL_IMD_PRIMARY")
    add("imd_land_area_fraction", "QUALITY", "share of the block area covered by IMD land cells", "fraction", "",
        "IMD grid", "", "", "", tables="GWL_IMD_PRIMARY")
    add("worldcover_cropland_share", "FEATURE",
        "ESA WorldCover cropland (class 40) pixels / pixels with any class, full 10 m resolution summed over ~80 m "
        "cells assigned by cell centre; vintage = latest map published <= C(T): none for T=2022, 2020 v100 for "
        "T=2023, 2021 v200 for T>=2024 (algorithm changed between versions)", "fraction", "map year",
        "ESA WorldCover (doi 10.5281/zenodo.5571936; 10.5281/zenodo.7254221)", "2020 v100; 2021 v200",
        "2021-10-20; 2022-10-28", "OK_VINTAGE_PUBLISHED_LE_CUTOFF")
    add("worldcover_vintage", "QUALITY", "WorldCover map year used for the row (empty = none published by C(T))")
    add("worldpop_density_per_km2", "FEATURE",
        "WorldPop 2020 1 km UN-adjusted population (pixels whose centre lies in the block) / geodesic block area",
        "persons/km2", "2020", "WorldPop (doi 10.5258/SOTON/WP00671)", "2020", WORLDPOP_PUB,
        "OK_VINTAGE_PUBLISHED_LE_CUTOFF")
    add("state_categorical", "FEATURE", "state as a categorical input (ADR-0019 D2)", "category", "", "LGD", "", "",
        "OK_STATIC_ADMINISTRATIVE")
    add("kerala_label_review_pending", "QUALITY", "True for Kerala rows: Level 7B section 7.3 (Step 2 conflict / "
        "urban reviews may not cover Kerala) is unresolved")
    add("status_assembly", "STATUS", s4.RETROSPECTIVE)
    return R


# ------------------------------------------------------------------------------------------------ helpers
def approved_dates() -> dict:
    y = json.loads(APPROVED.read_text(encoding="utf-8"))["assessment_years"]
    return {k: v["availability_date"] for k, v in y.items()}


def label_availability(row: dict, appr: dict) -> str | None:
    d = appr.get(row["assessment_year"])
    if d == "STEP2_V2":
        return row["earliest_verified_availability"] or None
    return d


def prior_index(labels: list[dict], appr: dict) -> dict:
    idx = defaultdict(list)
    for r in labels:
        if r["training_eligibility"] == "YES" and r["unit_identity"]:
            idx[r["unit_identity"]].append((int(r["assessment_year"]), r["official_category"],
                                            label_availability(r, appr)))
    with open(PRIOR_ONLY, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            idx[r["unit_identity"]].append((int(r["assessment_year"]), r["official_category"],
                                            appr.get(r["assessment_year"])))
    return idx


def station_trends(gs: dict, gw_elig: dict, gw_qa: dict) -> dict:
    """(block, T, mode) -> {season: slope, n_stations, max_years}."""
    per_station = defaultdict(lambda: defaultdict(dict))     # (st, ag, md, sc, block) -> season -> {Y: median}
    for k, sv in gs["vals"].items():
        st, t, md, ag, sc = k
        q = gw_qa.get((st, ag, md, sc))
        if not (q and q["usable_for_block_matching"] and gw_elig[k]["sign_restricted"]):
            continue
        y = t - 2
        for season, key in (("pre_monsoon", "pre_monsoon_AM"), ("post_monsoon", "post_monsoon_OND")):
            if len(sv[key]):
                per_station[(st, ag, md, sc, q["block_lgd"])][season][y] = statistics.median(sv[key])
    out = {}
    for (st, ag, md, sc, b), seasons in per_station.items():
        for t in s4.TARGET_YEARS:
            for season, series in seasons.items():
                pts = [(y, v) for y, v in series.items() if TREND_FIRST_YEAR <= y <= t - 2]
                s = checks.sen_slope(pts) if len(pts) >= 2 else None
                if s is None:
                    continue
                o = out.setdefault((b, t, md.lower()), {"pre_monsoon": [], "post_monsoon": [], "years": []})
                o[season].append(s)
                if season == "pre_monsoon":
                    o["years"].append(len(pts))
    return out


def imd_features(blocks: set[str]) -> dict:
    """(block, T) -> IMD columns, from the Level 7B daily block release (hash-checked)."""
    man = json.loads((IMD_DIR / "manifest.json").read_text(encoding="utf-8"))
    wy = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))     # block -> water year y -> [days, mm]
    js = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))     # block -> year -> JJAS [days, mm]
    for st in hx.STATES4:
        for y in range(IMD_FIRST_YEAR, 2026):
            rel = f"daily/state={st.replace(' ', '_')}/imd_block_daily_{y}.csv.gz"
            p = IMD_DIR / rel
            if sha256(p) != man["outputs"][rel]["sha256"]:
                raise RuntimeError(f"{rel} does not match the IMD release manifest")
            with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    b = r["block_lgd"]
                    if b not in blocks or r["rain_mm"] == "":
                        continue
                    d = date.fromisoformat(r["date"])
                    mm = float(r["rain_mm"])
                    w = wy[b][d.year if d.month >= 4 else d.year - 1]
                    w[0] += 1; w[1] += mm
                    if 6 <= d.month <= 9:
                        j = js[b][d.year]
                        j[0] += 1; j[1] += mm
    reg = {r["block_lgd"]: r for r in csv.DictReader(open(IMD_DIR / "block_registry.csv", encoding="utf-8"))}
    out = {}
    for b in blocks:
        for t in s4.TARGET_YEARS:
            y = t - 2
            full_wy = {yy: v[1] for yy, v in wy[b].items()
                       if v[0] == (date(yy + 1, 4, 1) - date(yy, 4, 1)).days and IMD_FIRST_YEAR <= yy <= y}
            full_js = {yy: v[1] for yy, v in js[b].items() if v[0] == 122 and IMD_FIRST_YEAR <= yy <= y}
            cur_w, cur_j = full_wy.get(y), full_js.get(y)
            mw = statistics.fmean(full_wy.values()) if full_wy else None
            mj = statistics.fmean(full_js.values()) if full_js else None
            out[(b, t)] = {
                "imd_monsoon_jjas_total_mm": _fmt(cur_j, 1), "imd_water_year_total_mm": _fmt(cur_w, 1),
                "imd_water_year_anomaly_pct": _fmt(100 * (cur_w - mw) / mw if cur_w is not None and mw else None, 2),
                "imd_monsoon_anomaly_pct": _fmt(100 * (cur_j - mj) / mj if cur_j is not None and mj else None, 2),
                "imd_land_area_fraction": reg[b]["imd_land_area_fraction"] if b in reg else ""}
    return out


def static_covariates() -> tuple[dict, dict]:
    man = json.loads(STATIC_MANIFEST.read_text(encoding="utf-8"))
    if sha256(STATIC) != man["outputs"]["block_static_covariates.csv"]:
        raise RuntimeError("block_static_covariates.csv does not match its manifest")
    with open(STATIC, encoding="utf-8", newline="") as f:
        return {r["block_lgd"]: r for r in csv.DictReader(f)}, man


def static_row(st: dict | None, t: int) -> dict:
    v = checks.latest_vintage(WORLDCOVER, t)
    if st is None:
        return {"worldcover_cropland_share": "", "worldcover_vintage": v or "", "worldpop_density_per_km2": ""}
    if date.fromisoformat(WORLDPOP_PUB) > checks.cutoff(t):
        raise RuntimeError("WorldPop vintage published after C(T)")
    return {"worldcover_cropland_share": st[f"worldcover_{v}_cropland_share"] if v else "",
            "worldcover_vintage": v or "", "worldpop_density_per_km2": st["worldpop_2020_density_per_km2"]}


# ------------------------------------------------------------------------------------------------ build
def build(log=print) -> dict:
    if OUT.exists():
        raise RuntimeError(f"{OUT} exists; a release is never overwritten")
    tmp = OUT.with_name(OUT.name + ".__building__")
    if tmp.exists():
        shutil.rmtree(tmp)
    fd = dictionary()
    probs = checks.dictionary_problems(fd)
    if probs:
        raise RuntimeError("dictionary check failed: " + "; ".join(probs))
    lab_man = json.loads(LABEL_MANIFEST.read_text(encoding="utf-8"))
    inp = s4.Inputs(root=ROOT, labels=hx.LABEL_FILE, pilot_states=hx.STATES4,
                    pins={**{k: v for k, v in s4.PINS.items() if k != s4.STEP2_V2},
                          hx.LABEL_FILE: lab_man["output_sha256"]})
    log(f"[{_now()}] verifying pinned inputs")
    hashes = s4.verify_inputs(inp)
    states, blocks, _ = hx.load_layers(ROOT, inp)
    log(f"[{_now()}] streaming GWL with values (4 states)")
    gs = s4.stream_gwl(inp, collect_values=True)
    gw_elig = s4.gwl_window_eligibility(gs)
    log(f"[{_now()}] streaming station rainfall (needed by station QA)")
    rs = s4.stream_rain(inp)
    gw_qa, rf_qa = s4.run_station_qa(inp, gs, rs, states, blocks)
    gwb, rfb = s4.block_index(gw_qa, gw_elig, rf_qa, rs)
    labels = s4.load_label_candidates(inp)
    cands = s4.build_candidates(inp, labels, blocks, gwb, rfb, gw_qa)
    sel = [c for c in cands if c[SELECTOR] is True]
    # row set must equal Level 7B GWL + IMD
    with gzip.open(L7B_MANIFEST, "rt", encoding="utf-8", newline="") as f:
        ref = {r["candidate_id"] for r in csv.DictReader(f)
               if r[SELECTOR] == "True" and r["imd_eligible"] == "True"}
    if {c["candidate_id"] for c in sel} != ref:
        raise RuntimeError(f"row set differs from Level 7B GWL + IMD ({len(sel)} vs {len(ref)})")
    log(f"[{_now()}] {len(sel)} rows (= Level 7B GWL + IMD)")
    gw_by_block = defaultdict(list)
    for k, e in gw_elig.items():
        st, t, md, ag, sc = k
        q = gw_qa[(st, ag, md, sc)]
        if q["usable_for_block_matching"] and e["sign_restricted"] and e["primary_ge4_same_cycle"]:
            gw_by_block[(q["block_lgd"], t, md)].append(s4.gwl_station_features(gs["vals"][k]))
    v1_cols = [f"gwl_{m}_{c}" for m in MODES for c in DEPTH]
    trends = station_trends(gs, gw_elig, gw_qa)
    del gs
    imd = imd_features({c["block_lgd"] for c in sel})
    stat, stat_man = static_covariates()
    appr = approved_dates()
    pidx = prior_index(labels, appr)
    lab_by_rid = {r["source_record_id"]: r for r in labels}
    id_cols = ["candidate_id", "state", "target_year", "block_lgd", "district_lgd_code", "official_category",
               "prediction_cutoff", "source_record_id", "source_document_sha256"]
    rows, obs = [], []
    for c in sel:
        r, o = s4._feature_row(c, id_cols, {"primary": gw_by_block}, {}, "primary", False, v1_cols)
        t, b = int(c["target_year"]), c["block_lgd"]
        own = label_availability(lab_by_rid[c["source_record_id"]], appr)
        r["label_availability_approved"] = own or "UNKNOWN"
        for h in (2023, 2024, 2025):
            r[f"fit_eligible_heldout_{h}"] = bool(t < h and own and date.fromisoformat(own) <= checks.cutoff(h))
        cat, py, _note = prior_rule(pidx, b, t)
        if cat != "MISSING":
            got = [a for yy, cc, a in pidx[b] if yy == int(py)]
            if not got or any(a is None or date.fromisoformat(a) > checks.cutoff(t) for a in got):
                raise RuntimeError(f"{c['candidate_id']}: prior availability check failed")
        r["prior_published_category"] = cat
        r["years_since_prior"] = str(t - int(py)) if cat != "MISSING" else ""
        for m in MODES:
            tr = trends.get((b, t, m))
            r[f"gwl_{m}_pre_monsoon_trend_m_per_yr"] = _fmt(statistics.median(tr["pre_monsoon"])) \
                if tr and tr["pre_monsoon"] else ""
            r[f"gwl_{m}_post_monsoon_trend_m_per_yr"] = _fmt(statistics.median(tr["post_monsoon"])) \
                if tr and tr["post_monsoon"] else ""
            r[f"gwl_{m}_trend_n_stations"] = len(tr["pre_monsoon"]) if tr else 0
            r[f"gwl_{m}_trend_max_years"] = max(tr["years"]) if tr and tr["years"] else 0
        r.update(imd[(b, t)])
        r.update(static_row(stat.get(b), t))
        r["state_categorical"] = c["state"]
        r["kerala_label_review_pending"] = c["state"] == "Kerala"
        r["status_assembly"] = s4.RETROSPECTIVE
        rows.append(r)
        obs.append(o)
    # state-year z-scores of the depth features (same rows in both tables)
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[(r["state"], r["target_year"])].append(i)
    for col in v1_cols:
        for idx in groups.values():
            zs = checks.zscores([_f(rows[i][col]) for i in idx])
            for i, z in zip(idx, zs):
                rows[i][f"{col}_state_year_z"] = _fmt(z)
    # reproduction of the v1 GWL values against the Level 2 GWL_ONLY table (MP, OD, RJ)
    with gzip.open(LEVEL2_GWL_ONLY, "rt", encoding="utf-8", newline="") as f:
        l2 = {r["candidate_id"]: r for r in csv.DictReader(f)}
    diffs = Counter()
    for r in rows:
        if r["state"] == "Kerala":
            continue
        ref_r = l2.get(r["candidate_id"])
        if ref_r is None:
            diffs["row_missing_in_level2"] += 1
            continue
        for col in v1_cols + [f"gwl_{m}_n_stations" for m in MODES]:
            if str(r[col]) != ref_r[col]:
                diffs[col] += 1
    n_l2 = sum(1 for r in rows if r["state"] != "Kerala")
    if diffs or n_l2 != len(l2):
        raise RuntimeError(f"v1 GWL features differ from Level 2: {dict(diffs)}, rows {n_l2} vs {len(l2)}")
    # write
    cols_all = [d["column"] for d in fd]
    tmp.mkdir(parents=True)
    s4._write_csv(tmp / "h12_feature_dictionary_v2.csv", fd)
    built = {}
    for name, fname in TABLES.items():
        cols = [d["column"] for d in fd if d["tables"] in ("BOTH", name)]
        d = tmp / name
        n, h = s4._write_csv_gz(d / fname, cols, ({k: r.get(k, "") for k in cols} for r in rows))
        s4._write_csv(d / "feature_observation_dates.csv", obs, s4.OBS_DATE_FIELDS)
        preds = [x["column"] for x in fd if x["column"] in cols and x["allowed_as_predictor"]]
        dm = {"schema": "aquaviz.level7c.h12_feature_table_v2", "release": RELEASE, "dataset": name,
              "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "file": fname, "rows": n, "sha256": h,
              "never_pool_with": [k for k in TABLES if k != name], "target_column": "official_category",
              "group_column": "district_lgd_code", "predictors": preds,
              "pending_availability_columns": [x["column"] for x in fd if x["column"] in cols
                                               and x["role"] == "FEATURE_PENDING_AVAILABILITY"],
              "adr_blocked_columns": [x["column"] for x in fd if x["column"] in cols and x["role"] == "ADR_BLOCKED"],
              "class_counts": dict(sorted(Counter(r["official_category"] for r in rows).items())),
              "rows_by_state_year": dict(sorted(Counter(f"{r['state']}|{r['target_year']}" for r in rows).items()))}
        (d / "manifest.json").write_text(json.dumps(dm, indent=1), encoding="utf-8")
        built[name] = {k: dm[k] for k in ("rows", "sha256", "predictors", "pending_availability_columns")}
    man = {"schema": "aquaviz.level7c.h12_feature_build_v2", "release": RELEASE, "generated_utc": _now(),
           "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "tables": built, "columns": cols_all,
           "dictionary_sha256": sha256(tmp / "h12_feature_dictionary_v2.csv"),
           "inputs_sha256": {**hashes, str(PRIOR_ONLY.relative_to(ROOT).as_posix()): sha256(PRIOR_ONLY),
                             "config/label_availability_approved.json": sha256(APPROVED),
                             str(STATIC.relative_to(ROOT).as_posix()): sha256(STATIC)},
           "static_layer_inputs": stat_man["inputs"],
           "imd_release_manifest_sha256": sha256(IMD_DIR / "manifest.json"),
           "code_sha256": {p.name: sha256(p) for p in (Path(__file__), Path(checks.__file__), Path(s4.__file__),
                                                         Path(hx.__file__))},
           "checks": {"row_set_equals_level7b_gwl_imd": True, "v1_gwl_equal_level2_gwl_only_rows": n_l2,
                      "dictionary_problems": [], "observation_dates_le_cutoff": "asserted per row (Step 4)",
                      "prior_availability_le_cutoff": "asserted per row",
                      "static_vintage_published_le_cutoff": "asserted per row"},
           "pooling": "FORBIDDEN: the two tables are separate designs; never concatenate them",
           "no_model_trained": True}
    (tmp / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)
    log(f"[{_now()}] done: {OUT}")
    return man


if __name__ == "__main__":
    m = build()
    print(json.dumps({k: m[k] for k in ("tables", "checks")}, indent=1)[:4000])
