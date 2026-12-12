"""ALL-INDIA Level 5, item 1: frozen prospective test on target year 2026 (ADR-0020 section 6.4). Offline; .venv_ml.

  features  2026 inputs for every registry unit (each state's latest assessed units), built with the Level 2 functions
            unchanged; target years are extended to 2026 at runtime only. T=2025 is built in the same pass and must
            equal the released Level 2 tables cell for cell, else the command fails (proves the 2026 rows use the
            same definitions).
  predict   refit the Level 4 selection per tier on rows with labels published <= C(2026) = 2025-03-31 and write
            reports/prospective_2026/predictions_2026.csv + manifest.json. Never overwritten.
  score     ONE-SHOT: score the frozen file against the official 2026 labels once they are published.

The model choice is the Level 4 selection (Tier A rf|none, Tier B persistence). Tier C has no model (ADR-0020 5):
only the official history is reported. Persistence, SoE-trend rule, state-majority and majority are written beside
the model so the score uses exactly the same rows.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from allindia_l2 import build as B, rules  # noqa: E402
from offline_followup import step3_v3_corrections as v3  # noqa: E402
from offline_followup import step4_h12_dataset as s4  # noqa: E402
from level7c_features import checks  # noqa: E402

T, CHECK_T = 2026, 2025
C2026 = date(2025, 3, 31)
FEAT_DIR = ROOT / "data/processed/allindia/prospective_2026"
FEATURES = FEAT_DIR / "features_2026.csv.gz"
FEAT_MAN = FEAT_DIR / "manifest.json"
OUT_DIR = ROOT / "reports/prospective_2026"
PRED = OUT_DIR / "predictions_2026.csv"
PRED_MAN = OUT_DIR / "manifest.json"
SCORE = OUT_DIR / "score_2026.json"
SCORE_MARK = OUT_DIR / "score_started.json"
SCORE_ROWS = OUT_DIR / "score_2026_rows.csv"      # per-row truth + every scored prediction (L4 verification T10)
SELECTION = ROOT / "reports/allindia_l4_selection.json"
CODE_FILES = ("allindia_l5/prospective.py", "allindia_l2/build.py", "allindia_l2/rules.py", "allindia_l3/run.py",
              "allindia_l4/run.py", "level7c_features/checks.py", "offline_followup/step3_v3_corrections.py",
              "offline_followup/step4_h12_dataset.py", "offline_preparation/modeling/metrics.py",
              "level7d_model/model_v2.py")
FOUR = rules.FOUR


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def code_sha() -> str:
    h = hashlib.sha256()
    for rel in CODE_FILES:
        h.update(rel.encode() + b"\0" + (ROOT / rel).read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def extend_years() -> None:
    """Runtime only: the Level 2 / Step 3 functions read these tuples at call time."""
    v3.TARGET_YEARS = (2022, 2023, 2024, 2025, T)
    rules.TARGET_YEARS = (2022, 2023, 2024, 2025, T)
    if T not in v3.SEASON_MASKS:                           # built at import for 2022-2025; same formula
        iv = v3.season_intervals(T)
        v3.SEASON_MASKS[T] = {k: v3._mask(iv["window"][0], *v) for k, v in iv.items()}


def gwl_units(canon, states, layers, last_year: int, log=print):
    """WRIS + NWDP (partitions 2020..last_year) -> unit GWL features, trends and sources (Level 2 functions)."""
    # The NWDP stream keeps only readings inside some target window, and station QA (sign class, coordinates,
    # conflicting days) is computed over what it keeps, so the target set is part of the definition.
    v3.TARGET_YEARS = tuple(range(2022, last_year + 2))
    log(f"[{now()}] GWL streams (targets {v3.TARGET_YEARS}, NWDP partitions through {last_year})")
    gw, wris_hashes = B.stream_wris(log)
    gn, nwdp_stat, nwdp_files = stream_nwdp(canon, log, last_year)
    for k in ("meta", "sign", "win", "vals"):
        if set(gw[k]) & set(gn[k]):
            raise RuntimeError(f"WRIS and NWDP station keys overlap in {k}")
        gw[k].update(gn[k])
    del gn
    elig = s4.gwl_window_eligibility(gw)
    log(f"[{now()}] station QA ({len(gw['meta'])} stations)")
    assign, _qa = B.match_stations(gw, states, layers)
    gw_by, trends = B.unit_gwl(gw, elig, assign)
    src_by_unit = defaultdict(set)
    for key, got in assign.items():
        for pk in got.values():
            src_by_unit[pk].add(gw["meta"][key]["source"])
    info = {"nwdp_last_partition_year": last_year, "target_years": list(v3.TARGET_YEARS), "stations": len(gw["meta"]), "nwdp_row_stats": nwdp_stat,
            "hashes": {**wris_hashes, **nwdp_files}}
    return gw_by, trends, src_by_unit, info


def stream_nwdp(canon: dict, log=print, last_year: int = 2025):
    """allindia_l2.build.stream_nwdp with a configurable last partition year (Level 2: 2024, its last target 2025;
    here T-1). Same filters, same reading rule.
    shortcut: B.stream_nwdp hard-codes 2020..2024, so its body is copied below; parametrize it in the next L2 release."""
    files = [p for p in sorted(B.NWDP.glob("state=*/year=*/*.csv.gz")) if 2020 <= int(p.parent.name.split("=")[1]) <= last_year]
    return _stream_nwdp_files(files, canon, log)


def _stream_nwdp_files(files, canon, log):
    days = defaultdict(lambda: defaultdict(set))
    meta, stat, hashes = {}, Counter(), {}
    for p in files:
        hashes[B._rel(p)] = B.sha256(p)
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["observation_type"] != "GWL_MANUAL" or r["unit"] != "m":
                    stat[f"EXCLUDED_{r['observation_type']}_unit_{r['unit']}"] += 1
                    continue
                st = canon.get(r["state_lgd"])
                if st is None:
                    stat[f"EXCLUDED_STATE_LGD_UNMAPPED:{r['state_lgd']}"] += 1
                    continue
                if st in B.WRIS_STATES:
                    stat["SKIPPED_WRIS_STATE"] += 1
                    continue
                try:
                    d = date.fromisoformat(r["obs_date"])
                except ValueError:
                    stat["EXCLUDED_UNPARSEABLE_DATE"] += 1
                    continue
                if not v3.target_years_for(d):
                    continue
                key = (st, r["agency"], "Manual", r["station_id"])
                m = meta.get(key)
                if m is None:
                    m = meta[key] = {"coords": Counter(), "districts": Counter(), "rows": 0, "source": "NWDP_MANUAL_M"}
                m["rows"] += 1
                c = (r["latitude"], r["longitude"])
                if len(m["coords"]) < 20 or c in m["coords"]:
                    m["coords"][c] += 1
                if len(m["districts"]) < 5:
                    m["districts"][r["district_label"]] += 1
                days[key][d].add(B._f(r["value"]) if r["value"] not in ("", None) else None)
    gs = {"meta": meta, "sign": {}, "win": {}, "vals": {}}
    for key, dd in days.items():
        kept, bad = B.collapse_days(dd)
        stat["EXCLUDED_DAY_CONFLICTING_VALUES"] += bad
        e = o = 0
        for d, v in kept.items():
            s, depth = v3.depth_reading(v, "HGZ")
            stat[f"NWDP:{s}"] += 1
            e += s == "SIGN_CONVENTION_EMPIRICAL"
            o += s == "SIGN_AMBIGUOUS"
            if depth is not None:
                B._add(gs, key, d, depth, "HGZ")
        gs["sign"][key] = [e, o]
    log(f"[{now()}] NWDP: {len(meta)} manual stations, {len(files)} files")
    return gs, dict(stat), hashes


def latest_units() -> list[dict]:
    """Each state's units of its latest assessment year in the Level 2 registry (the expected 2026 unit set)."""
    reg = list(csv.DictReader(open(B.REGISTRY, encoding="utf-8", newline="")))
    last = {}
    for r in reg:
        last[r["state"]] = max(last.get(r["state"], 0), int(r["assessment_year"]))
    return [r for r in reg if int(r["assessment_year"]) == last[r["state"]]]


def feature_row(r: dict, t: int, gw_by, trends, imd, zonal, hist, src_by_unit, preds) -> dict:
    """Level 2 build() row body for unit r at target year t (same columns, same formulas, same leakage assert)."""
    pk = r["poly_key"]
    lgd = f"{r['lgd_code_type']}:{r['lgd_code']}" if r["lgd_code"] else ""
    row = {"row_id": r["record_id"], "state": r["state"], "target_year": t, "unit_key": lgd, "poly_key": pk,
           "official_unit_type": r["official_unit_type"], "unit_name": r["unit_name"],
           "district_lgd_code": r["district_lgd_code"], "tier": r["tier"], "downgrade_reason": r["downgrade_reason"],
           "prediction_cutoff": rules.cutoff(t).isoformat(), "last_assessment_year": r["assessment_year"],
           "last_category": r["category"], "gwl_source": "|".join(sorted(src_by_unit.get(pk, ()))) or "NONE",
           "aquifer_type": "", "mi_wells_per_km2": "", "state_categorical": r["state"]}
    dates = []
    for md in ("Manual", "Telemetric"):
        fs = gw_by.get((pk, t, md), []) if pk else []
        m = md.lower()
        row[f"gwl_{m}_n_stations"] = len(fs)
        for col, key in (("pre_monsoon_depth_m", "pre"), ("post_monsoon_depth_m", "post"), ("fluctuation_m", "fluct"),
                         ("window_median_depth_m", "window"), ("march_recession_depth_m", "march")):
            row[f"gwl_{m}_{col}"] = B._fmt(s4._median([f[key] for f in fs if f[key] is not None]))
        dates += [f["dmin"] for f in fs] + [f["dmax"] for f in fs]
        tr = trends.get((pk, t, m)) if pk else None
        row[f"gwl_{m}_pre_monsoon_trend_m_per_yr"] = B._fmt(statistics.median(tr["pre_monsoon"])) if tr and tr["pre_monsoon"] else ""
        row[f"gwl_{m}_post_monsoon_trend_m_per_yr"] = B._fmt(statistics.median(tr["post_monsoon"])) if tr and tr["post_monsoon"] else ""
        row[f"gwl_{m}_trend_n_stations"] = len(tr["pre_monsoon"]) if tr else 0
        row[f"gwl_{m}_trend_max_years"] = max(tr["years"]) if tr and tr["years"] else 0
        dates += tr["dmax"] if tr else []
    p = rules.prior_features(hist.get(lgd, []), t) if lgd else rules.prior_features([], t)
    row.update({"prior_published_category": p["prior_published_category"],
                "prior_published_soe_pct": B._fmt(p["prior_published_soe_pct"], 2),
                "prior_distance_to_boundary_pct": B._fmt(p["prior_distance_to_boundary_pct"], 2),
                "prior_soe_change_pct": B._fmt(p["prior_soe_change_pct"], 2),
                "prior_assessment_year": p["prior_assessment_year"] or "",
                "prior_availability": p["prior_availability"] or ""})
    if p["prior_availability"]:
        dates.append(date.fromisoformat(p["prior_availability"]))
    im = imd.get((pk, t)) if pk else None
    row.update(im or {c: "" for c in ("imd_monsoon_jjas_total_mm", "imd_water_year_total_mm",
                                      "imd_water_year_anomaly_pct", "imd_monsoon_anomaly_pct", "imd_land_area_fraction")})
    if im and im["imd_water_year_total_mm"]:
        dates.append(rules.cutoff(t))
    row.update(B.static_row(zonal.get(pk) if pk else None, t))
    if row["worldcover_vintage"]:
        dates.append(date.fromisoformat(dict(B.WORLDCOVER)[row["worldcover_vintage"]]))
    if row["worldpop_density_per_km2"]:
        dates.append(date.fromisoformat(B.WORLDPOP_PUB))
    B.assert_no_leakage(preds, dates, rules.cutoff(t))
    return row


def cmd_features(log=print) -> dict:
    if FEATURES.exists():
        raise RuntimeError(f"{FEATURES} exists; never overwritten")
    extend_years()
    fd = B.dictionary()
    preds = [x["column"] for x in fd if x["allowed_as_predictor"]]
    l2man = json.loads((B.OUT / "manifest.json").read_text(encoding="utf-8"))
    if preds != l2man["predictors"]:
        raise RuntimeError("predictor list differs from the Level 2 manifest")
    zm = json.loads(B.ZONAL_MANIFEST.read_text(encoding="utf-8-sig"))
    if B.sha256(B.ZONAL) != zm["outputs"][B.ZONAL.name]:
        raise RuntimeError("zonal features do not match their manifest")
    zonal = {r["poly_key"]: r for r in csv.DictReader(open(B.ZONAL, encoding="utf-8", newline=""))}
    labels = B.load_labels()
    canon = {r["state_lgd"]: r["state"] for r in labels}
    log(f"[{now()}] layers")
    states, _ = B.state_layer(canon)
    layers, _ = B.unit_layers(zonal)
    log(f"[{now()}] IMD")
    imd, imd_hashes = B.imd_units(zonal)
    hist = defaultdict(list)
    for r in labels:
        if r["lgd_identity"]:
            hist[r["lgd_identity"]].append((r["assessment_year"], r["category"], r["soe"], r["availability"]))
    units = latest_units()
    rows, passes = {}, {}
    # Level 2's rule: NWDP partitions through T-1 (2024 for its last target 2025). Pass 1 reproduces T=2025 with that
    # span and must equal the release; pass 2 applies the same rule to T=2026 (partitions through 2025).
    for t, last in ((CHECK_T, CHECK_T - 1), (T, T - 1)):
        gw_by, trends, src_by_unit, info = gwl_units(canon, states, layers, last, log)
        rs = [feature_row(u, t, gw_by, trends, imd, zonal, hist, src_by_unit, preds) for u in units
              if t != CHECK_T or u["assessment_year"] == str(CHECK_T)]
        del gw_by, trends
        groups = defaultdict(list)
        for i, r in enumerate(rs):
            groups[(r["tier"], r["state"])].append(i)
        for col in (f"gwl_{m}_{c}" for m in B.MODES for c in B.DEPTH):
            for idx in groups.values():
                for i, z in zip(idx, checks.zscores([B._f(rs[i][col]) for i in idx])):
                    rs[i][f"{col}_state_year_z"] = B._fmt(z)
        rows[t], passes[t] = rs, info
        if t == CHECK_T:
            check = check_against_l2(rs, preds)
            log(f"[{now()}] T=2025 check {check}")
            if check["cells_differ"]:
                raise RuntimeError(f"T=2025 rebuild differs from Level 2: {check}")
            del rows[t]
    cols = list(rows[T][0])
    FEAT_DIR.mkdir(parents=True, exist_ok=True)
    n, h = s4._write_csv_gz(FEATURES, cols, rows[T])
    man = {"schema": "aquaviz.allindia.prospective_2026.features", "generated_utc": now(), "target_year": T,
           "cutoff": C2026.isoformat(), "rows": n, "sha256": h, "code_sha256": code_sha(),
           "units": "each state's units of its latest assessment year in data/processed/allindia/unit_registry.csv",
           "units_by_tier": dict(Counter(r["tier"] for r in rows[T])), "predictors": preds,
           "check_T2025_against_level2": check,
           "gwl_passes": {str(t): {k: v for k, v in i.items() if k != "hashes"} for t, i in passes.items()},
           "inputs_sha256": {**passes[CHECK_T]["hashes"], **passes[T]["hashes"], **imd_hashes,
                             B._rel(B.REGISTRY): B.sha256(B.REGISTRY), B._rel(B.LABELS): B.sha256(B.LABELS),
                             B._rel(B.CROSSWALK): B.sha256(B.CROSSWALK), B._rel(B.APPROVED): B.sha256(B.APPROVED)}}
    FEAT_MAN.write_text(json.dumps(man, indent=1, default=str), encoding="utf-8")
    log(f"[{now()}] features: {n} rows; T=2025 check {check}")
    return man


def check_against_l2(rows: list[dict], preds: list[str]) -> dict:
    """Every predictor cell of the rebuilt T=2025 rows equals the released Level 2 tier tables."""
    rel = {}
    for t in rules.TIERS:
        with gzip.open(B.OUT / f"TIER_{t}.csv.gz", "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["target_year"] == str(CHECK_T):
                    rel[r["row_id"]] = r
    n = bad = missing = 0
    ex = []
    for r in rows:
        o = rel.get(r["row_id"])
        if o is None:
            missing += 1
            continue
        for c in preds:
            n += 1
            if str(r[c]) != o[c]:
                bad += 1
                if len(ex) < 5:
                    ex.append([r["row_id"], c, str(r[c]), o[c]])
    return {"rows": len(rows), "rows_not_in_level2": missing, "cells_compared": n, "cells_differ": bad, "examples": ex}


# ------------------------------------------------------------------------------------------------ predict
def fit_rows(tier: str) -> list[dict]:
    from allindia_l3 import run as L3
    dev, _ = L3.load_tier(tier)
    return [r for r in dev if r["label_availability"] not in ("", "UNKNOWN")
            and date.fromisoformat(r["label_availability"]) <= C2026]


def cmd_predict(log=print) -> dict:
    import numpy as np
    import sklearn
    from allindia_l3 import run as L3
    from allindia_l4 import run as L4
    if PRED.exists() or PRED_MAN.exists():
        raise RuntimeError("refused: the frozen 2026 predictions exist (never overwritten)")
    fman = json.loads(FEAT_MAN.read_text(encoding="utf-8"))
    if B.sha256(FEATURES) != fman["sha256"]:
        raise RuntimeError("features_2026 does not match its manifest")
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))
    choice = {t: sel["tiers"][t]["selected"] for t in L4.TIERS}
    cols = L4.predictors()
    with gzip.open(FEATURES, "rt", encoding="utf-8", newline="") as f:
        units = list(csv.DictReader(f))
    trans, _ = L3.load_transitions()
    app = L3.prior_prior_years(trans)
    out, info = [], {}
    for tier in rules.TIERS:
        us = [u for u in units if u["tier"] == tier]
        if not us:
            continue
        fit = fit_rows(tier) if tier in L4.TIERS else []
        base = L3.baselines(fit, us, app) if fit else None
        model, proba, risk, classes = choice.get(tier), None, None, list(FOUR)
        if model and model != "persistence":
            Xf, Xu = L3.frame(fit, cols), L3.frame(us, cols)
            s = L4.search(model, cols, Xf, np.array([r[L3.TARGET] for r in fit]), fit)
            pred = list(s.predict(Xu))
            proba, classes = s.predict_proba(Xu), list(s.best_estimator_.classes_)
            risk = L4.change_score(s.best_estimator_, Xu, [u[L3.PRIOR] for u in us])
            import joblib
            mp = FEAT_DIR / f"TIER_{tier}_model.joblib"         # the packaged v3 model is exactly this estimator
            if mp.exists():
                raise RuntimeError(f"{mp} exists; never overwritten")
            joblib.dump(s.best_estimator_, mp)
            info[tier] = {"model": model, "best_params": {k: str(v) for k, v in s.best_params_.items()},
                          "inner_macro_f1": float(s.best_score_),
                          "model_file": {"path": mp.relative_to(ROOT).as_posix(), "sha256": B.sha256(mp)},
                          "classes": classes, "features": cols}
        elif model == "persistence":
            pred = base["persistence"]
            info[tier] = {"model": "persistence"}
        else:
            pred = [""] * len(us)
            info[tier] = {"model": "NONE_TIER_C", "reason": "ADR-0020 section 5: no certified polygons; official history only"}
        info[tier].update({"fit_rows": len(fit), "fit_rows_by_year": dict(Counter(r["target_year"] for r in fit)),
                           "units": len(us)})
        for i, u in enumerate(us):
            o = {k: u[k] for k in ("row_id", "unit_key", "state", "district_lgd_code", "unit_name",
                                   "official_unit_type", "poly_key", "tier", "last_assessment_year", "last_category",
                                   "prior_published_category", "prior_assessment_year", "gwl_source")}
            o.update({"target_year": T, "prediction_cutoff": C2026.isoformat(), "model": info[tier]["model"],
                      "predicted_category": pred[i],
                      "change_risk": "" if risk is None or np.isnan(risk[i]) else f"{risk[i]:.4f}"})
            for c in FOUR:
                o[f"p_{c}"] = f"{proba[i, classes.index(c)]:.4f}" if proba is not None and c in classes else ""
            for b in L3.BASELINES:
                o[f"baseline_{b}"] = base[b][i] if base else (u[L3.PRIOR] if b == "persistence" and u[L3.PRIOR] in FOUR else "")
            out.append(o)
        log(f"  {tier}: {len(us)} units, model {info[tier]['model']}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    s4._write_csv(PRED, out, list(out[0]))
    man = {"schema": "aquaviz.allindia.prospective_2026", "status": "FROZEN_BEFORE_PUBLICATION",
           "generated_utc": now(), "target_year": T, "prediction_cutoff": C2026.isoformat(),
           "operator_statement": "operator confirmed 2026-12-12 that the official 2026 assessment is not published",
           "predictions": {"path": PRED.relative_to(ROOT).as_posix(), "rows": len(out), "sha256": B.sha256(PRED)},
           "features": {"path": FEATURES.relative_to(ROOT).as_posix(), "sha256": fman["sha256"]},
           "code_sha256": code_sha(), "level4_code_sha256": L4.code_sha(), "selection": choice,
           "selection_sha256": B.sha256(SELECTION), "tiers": info,
           "tables_sha256": {f"TIER_{t}": L4.table_sha(t) for t in L4.TIERS},
           "library_versions": {"python": sys.version.split()[0], "scikit-learn": sklearn.__version__,
                                "numpy": np.__version__, "pandas": __import__("pandas").__version__},
           "git_head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
           "scoring": "python -m allindia_l5.prospective score --labels <official 2026 labels CSV> --published <date>",
           "rows_by_tier_model": dict(Counter(f"{o['tier']}|{o['model']}" for o in out))}
    PRED_MAN.write_text(json.dumps(man, indent=1), encoding="utf-8")
    return man


# ------------------------------------------------------------------------------------------------ score (once)
def cmd_score(labels: Path, published: str, log=print) -> dict:
    """labels: CSV with unit_key (LGD type:code) and official_category of the 2026 assessment; published: the
    official release date. Refused if the predictions were committed after that date or if scoring ever started."""
    from allindia_l3 import run as L3
    if SCORE.exists() or SCORE_MARK.exists() or SCORE_ROWS.exists():
        raise RuntimeError("refused: the 2026 prospective score was already started")
    man = json.loads(PRED_MAN.read_text(encoding="utf-8"))
    if B.sha256(PRED) != man["predictions"]["sha256"]:
        raise RuntimeError("predictions_2026.csv does not match its manifest")
    git = subprocess.run(["git", "log", "--diff-filter=A", "--format=%cI", "--", PRED.relative_to(ROOT).as_posix()],
                         cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not git or date.fromisoformat(git[-1][:10]) >= date.fromisoformat(published):
        raise RuntimeError(f"predictions were not committed before publication ({git[-1:] or 'never'} vs {published})")
    SCORE_MARK.write_text(json.dumps({"started_utc": now(), "labels_sha256": B.sha256(labels), "published": published}),
                          encoding="utf-8")
    truth = {r["unit_key"]: r["official_category"] for r in csv.DictReader(open(labels, encoding="utf-8", newline=""))
             if r["unit_key"] and r["official_category"] in FOUR}
    pred = list(csv.DictReader(open(PRED, encoding="utf-8", newline="")))
    res = {"published": published, "labels_sha256": B.sha256(labels), "predictions_sha256": man["predictions"]["sha256"],
           "v3_served_prediction": "baseline_persistence (operator decision 2026-12-12, post hoc: the v3 package "
                                   "serves persistence; 'model' is the frozen rf|none prediction, scored as frozen)",
           "tiers": {}}
    keep = ("row_id", "unit_key", "state", "tier", "model", "predicted_category", "change_risk") + \
        tuple(f"baseline_{b}" for b in L3.BASELINES)
    rows = [{**{k: p.get(k, "") for k in keep}, "official_category_2026": truth[p["unit_key"]]}
            for p in pred if p["unit_key"] in truth]
    if rows:
        s4._write_csv(SCORE_ROWS, rows, list(rows[0]))
        res["rows_file"] = {"path": (SCORE_ROWS.relative_to(ROOT) if SCORE_ROWS.is_relative_to(ROOT) else SCORE_ROWS).as_posix(), "rows": len(rows),
                            "sha256": B.sha256(SCORE_ROWS)}
    for tier in rules.TIERS:
        rs = [dict(p, official_category=truth[p["unit_key"]]) for p in pred if p["tier"] == tier and p["unit_key"] in truth]
        if not rs:
            continue
        names = (["model"] if rs[0]["predicted_category"] else []) + [f"baseline_{b}" for b in L3.BASELINES]
        res["tiers"][tier] = {"n": len(rs), "unmatched_predictions": sum(p["tier"] == tier and p["unit_key"] not in truth for p in pred),
                              "classes": dict(Counter(r["official_category"] for r in rs)), "models": {}}
        for nm in names:
            col = "predicted_category" if nm == "model" else nm
            ok = [r for r in rs if r[col] in FOUR]
            sc = [float(r["change_risk"]) if r["change_risk"] else float("nan") for r in ok] if nm == "model" else None
            blk = L3.score_block(ok, [r[col] for r in ok], sc)
            blk["per_state"] = {st: L3.score_block([r for r in ok if r["state"] == st], [r[col] for r in ok if r["state"] == st])
                                for st in sorted({r["state"] for r in ok})}
            res["tiers"][tier]["models"][nm] = blk
    SCORE.write_text(json.dumps(res, indent=1, default=lambda x: None), encoding="utf-8")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("features", "predict", "score", "hash"))
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--published")
    a = ap.parse_args(argv)
    if a.command == "features":
        cmd_features()
    elif a.command == "predict":
        print(json.dumps(cmd_predict()["tiers"], indent=1))
    elif a.command == "score":
        if not a.labels or not a.published:
            ap.error("score needs --labels and --published")
        print(json.dumps(cmd_score(a.labels, a.published), indent=1, default=lambda x: None)[:4000])
    else:
        print(code_sha())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
