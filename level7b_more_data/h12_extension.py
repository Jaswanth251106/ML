"""Level 7B: Kerala in the H12 pipeline and attrition with IMD gridded rainfall replacing the station-rainfall gate.

No model is trained and no feature table is written. This produces candidate manifests and count tables only.

1. Kerala labels. A derived copy of the pinned Step 2 v2 label candidates (never edited in place). For Kerala BLOCK
   rows whose ONLY exclusion reason is OUTSIDE_PILOT_SCOPE(Kerala), that token is lifted (operator decision,
   Level 7B), training_eligibility becomes YES and polygon_vintage '2017 (LGD 2017 block boundaries)' is written as
   '2017' (the vintage Step 4 tests for). The original values are kept in *_step2_v2 columns. For every other Kerala
   row the scope token is removed and the remaining reasons stay, so those rows stay ineligible. MP/OD/RJ/TN rows
   are byte-for-byte the same values.
2. The unchanged Step 4 functions (offline_followup.step4_h12_dataset) are run for MP, Odisha, Rajasthan and Kerala:
   pinned-input verification, GWL stream and v3 gate, station location QA, strict 2017 block containment,
   candidate construction with the label/geography split check. Kerala polygons: nationwide BM_BLOCK_2017/Kerala;
   Kerala state polygon (station QA only): union of the 14 Bharat Maps current districts of Kerala (one polygon,
   Mahe left as a hole), because the four-state BM_STATE_CURRENT layer has no Kerala.
3. Reproduction check: every MP/OD/RJ candidate row must equal the Step 4 dry-run candidate manifest on every
   field. The run stops otherwise.
4. IMD gate: a (block, T) passes when IMD_RF25_GRIDDED block rainfall has a value on >= 90 % of the H12 window days
   (the same day-coverage threshold as the station gate). Coastal blocks whose IMD land cells cover < 50 % of the
   polygon are flagged (IMD_PARTIAL_LAND_COVER) but not excluded.

    .venv_geo\\Scripts\\python.exe -m level7b_more_data.h12_extension run
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import shapely
import shapely.geometry as sg

from offline_followup import step4_h12_dataset as s4
from offline_followup import step3_v3_corrections as v3

ROOT = Path(__file__).resolve().parents[1]
STATES4 = ("Madhya Pradesh", "Odisha", "Rajasthan", "Kerala")
ORIGINAL = ("Madhya Pradesh", "Odisha", "Rajasthan")
KERALA_BLOCKS = "data/processed/geography/nationwide/boundaries/BM_BLOCK_2017/Kerala.geojson"
KERALA_DISTRICTS = "data/processed/geography/nationwide/boundaries/BM_DISTRICT_CURRENT/Kerala.geojson"
LABEL_OUT = "data/processed/groundwater_labels/level7b_kerala_scope_v1"
LABEL_FILE = f"{LABEL_OUT}/step2_v2_plus_kerala_label_candidates.csv"
IMD = "data/processed/rainfall_imd_gridded/level7b_imd_rf25_block_daily_v1"
STEP4_MANIFEST = "data/audit/step4_h12_20261210/h12_candidate_abstention_manifest_DRY_RUN.csv"
AUDIT = "data/audit/level7b"
SCOPE_TOKEN = "OUTSIDE_PILOT_SCOPE(Kerala)"
KERALA_VINTAGE_IN = "2017 (LGD 2017 block boundaries)"
IMD_FRACTION = 0.90
IMD_PARTIAL_LAND = 0.50
FOUR = s4.FOUR_CLASSES
REFERENCE = {"PRIMARY": 233, "GWL_ONLY": 1165, "MANUAL_GE2": 367}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------ 1. Kerala labels
def lift_kerala(row: dict) -> dict:
    """Derived label row. Only Kerala rows change (see module docstring)."""
    out = dict(row)
    out["exclusion_reason_step2_v2"] = row["exclusion_reason"]
    out["training_eligibility_step2_v2"] = row["training_eligibility"]
    out["polygon_vintage_step2_v2"] = row["polygon_vintage"]
    out["level7b_change"] = ""
    if row["state"] != "Kerala":
        return out
    toks = [t for t in row["exclusion_reason"].split(";") if t]
    rest = [t for t in toks if t != SCOPE_TOKEN]
    if len(rest) == len(toks):
        raise RuntimeError(f"Kerala row without the scope token: {row['source_record_id']}")
    out["exclusion_reason"] = ";".join(rest)
    if not rest:
        if row["unit_type"] != "BLOCK" or row["unit_identity_system"] != "LGD_BLOCK" or not row["unit_identity"]:
            raise RuntimeError(f"Kerala row with no other reason but no LGD BLOCK identity: {row['source_record_id']}")
        if row["polygon_vintage"] != KERALA_VINTAGE_IN:
            raise RuntimeError(f"unexpected Kerala polygon_vintage {row['polygon_vintage']!r}")
        out["training_eligibility"] = "YES"
        out["polygon_vintage"] = "2017"
        out["level7b_change"] = "SCOPE_TOKEN_LIFTED;TRAINING_ELIGIBILITY_YES;POLYGON_VINTAGE_NORMALIZED_2017"
    else:
        out["level7b_change"] = "SCOPE_TOKEN_LIFTED;OTHER_REASONS_KEPT"
    return out


def write_labels(root: Path) -> dict:
    src = root / s4.STEP2_V2
    h = sha256(src)
    if h != s4.PINS[s4.STEP2_V2]:
        raise RuntimeError("Step 2 v2 label candidates do not match their pin")
    with open(src, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        fields = rd.fieldnames + ["exclusion_reason_step2_v2", "training_eligibility_step2_v2",
                                  "polygon_vintage_step2_v2", "level7b_change"]
        rows = [lift_kerala(r) for r in rd]
    d = root / LABEL_OUT
    d.mkdir(parents=True, exist_ok=True)
    p = root / LABEL_FILE
    tmp = p.with_name(p.name + ".part")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    new = sha256(tmp)
    if p.exists():
        if sha256(p) != new:
            raise RuntimeError(f"{p} exists with different content; never overwritten")
        tmp.unlink()
    else:
        os.replace(tmp, p)
    kl = [r for r in rows if r["state"] == "Kerala"]
    man = {"created_at": _now(), "source": s4.STEP2_V2, "source_sha256": h, "output": LABEL_FILE,
           "output_sha256": new, "rows": len(rows),
           "kerala_rows": len(kl),
           "kerala_lifted_to_yes": sum(r["training_eligibility"] == "YES" for r in kl),
           "kerala_yes_by_year_class": dict(sorted(Counter(f"{r['assessment_year']}|{r['official_category']}"
                                                            for r in kl if r["training_eligibility"] == "YES").items())),
           "non_kerala_rows_changed": sum(1 for r in rows if r["state"] != "Kerala" and r["level7b_change"]),
           "code_sha256": sha256(Path(__file__))}
    (d / "manifest.json").write_text(json.dumps(man, indent=2, sort_keys=True), encoding="utf-8")
    return man


# ------------------------------------------------------------------------------------------------ 2. layers
def kerala_state_geometry(root: Path) -> dict:
    gs = [shapely.make_valid(sg.shape(f["geometry"])) for f in s4.iter_features(root / KERALA_DISTRICTS)]
    u = shapely.unary_union(gs)
    if u.geom_type != "Polygon":
        raise RuntimeError(f"Kerala district union is {u.geom_type}, expected one Polygon")
    return sg.mapping(u)


def load_layers(root: Path, inp: s4.Inputs):
    states = s4.load_state_layer(inp.p(inp.states), ORIGINAL)
    states.add("Kerala", {"state": "Kerala"}, kerala_state_geometry(root))
    blocks = s4.load_block_layer(inp.p(inp.blocks), ORIGINAL)
    n = 0
    for f in s4.iter_features(root / KERALA_BLOCKS):
        p = f["properties"]
        blocks.add(str(p["block_lgd"]), {"state": "Kerala", "district": p.get("district") or "",
                                         "block_name": p.get("block_name") or "", "block_lgd": str(p["block_lgd"]),
                                         "dist_lgd": str(p.get("Dist_LGD") or "")}, f["geometry"])
        n += 1
    return states, blocks, n


# ------------------------------------------------------------------------------------------------ 4. IMD gate
def imd_window_coverage(root: Path, blocks: set[str]) -> dict:
    """(block_lgd, T) -> {days_with_value, window_days, total_mm} from the IMD block daily release."""
    windows = {t: v3.h12_window(t) for t in s4.TARGET_YEARS}
    years = sorted({d.year for ws, we in windows.values() for d in (ws, we)})
    years = list(range(years[0], years[-1] + 1))
    acc = defaultdict(lambda: [0, 0.0])
    man = json.loads((root / IMD / "manifest.json").read_text(encoding="utf-8"))
    for st in STATES4:
        for y in years:
            rel = f"daily/state={st.replace(' ', '_')}/imd_block_daily_{y}.csv.gz"
            meta = man["outputs"].get(rel)
            if meta is None:
                raise RuntimeError(f"IMD release lacks {rel}")
            p = root / IMD / rel
            if sha256(p) != meta["sha256"]:
                raise RuntimeError(f"{p} does not match the IMD release manifest")
            with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if r["block_lgd"] not in blocks or r["rain_mm"] == "":
                        continue
                    d = date.fromisoformat(r["date"])
                    for t, (ws, we) in windows.items():
                        if ws <= d <= we:
                            a = acc[(r["block_lgd"], t)]
                            a[0] += 1; a[1] += float(r["rain_mm"])
    reg = {r["block_lgd"]: r for r in csv.DictReader(open(root / IMD / "block_registry.csv", encoding="utf-8"))}
    out = {}
    for b in blocks:
        for t in s4.TARGET_YEARS:
            n, mm = acc.get((b, t), [0, 0.0])
            out[(b, t)] = {"imd_days_with_value": n, "imd_window_days": s4.window_days(t),
                           "imd_window_total_mm": f"{mm:.1f}" if n else "",
                           "imd_land_area_fraction": reg[b]["imd_land_area_fraction"] if b in reg else "",
                           "imd_block_in_release": b in reg}
    return out, man


# ------------------------------------------------------------------------------------------------ tables
STAGES = (
    ("original_block_candidates", lambda r: True),
    ("valid_label", lambda r: r["label_eligible"]),
    ("valid_geography", lambda r: r["geography_eligible"]),
    ("GWL_ONLY", lambda r: r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"]),
    ("station_rf_eligible", lambda r: r["scenario_rf_eligible"]),
    ("imd_rf_eligible", lambda r: r["geography_eligible"] and r["imd_eligible"]),
    ("PRIMARY_gwl_station_rf", lambda r: r["scenario_joint_gwl_rf_eligible"]),
    ("GWL_IMD", lambda r: r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"] and r["imd_eligible"]),
    ("MANUAL_GE2_station_rf", lambda r: r["sensitivity_joint_manual_ge2_variant"]),
    ("MANUAL_GE2_IMD", lambda r: r["geography_eligible"] and r["imd_eligible"] and r["manual_ge2_or_gwl"]),
)
CLASS_STAGES = ("valid_geography", "GWL_ONLY", "PRIMARY_gwl_station_rf", "GWL_IMD", "MANUAL_GE2_station_rf",
                "MANUAL_GE2_IMD")


def tables(cands: list[dict]) -> tuple[list[dict], list[dict], dict]:
    fn = dict(STAGES)
    attr, cls = [], []
    for st in STATES4:
        for t in s4.TARGET_YEARS:
            rows = [r for r in cands if r["state"] == st and r["target_year"] == t]
            a = {"state": st, "target_year": t}
            for name, f in STAGES:
                sel = [r for r in rows if f(r)]
                a[name] = len(sel)
                a[f"{name}_blocks"] = len({r["block_lgd"] for r in sel if r["block_lgd"]})
                a[f"{name}_districts"] = len({r["district_lgd_code"] for r in sel if r["district_lgd_code"]})
            a["GWL_IMD_abstention_after_geography"] = json.dumps(dict(sorted(Counter(
                r["gwl_imd_abstention_reason"] for r in rows
                if r["geography_eligible"] and r["gwl_imd_abstention_reason"]).items())))
            attr.append(a)
            for stage in CLASS_STAGES:
                c = Counter(r["official_category"] for r in rows if fn[stage](r))
                cls.append({"state": st, "target_year": t, "stage": stage, **{k: c.get(k, 0) for k in FOUR},
                            "total": sum(c.values())})
    totals = {}
    for stage in CLASS_STAGES:
        sel = [r for r in cands if fn[stage](r)]
        totals[stage] = {
            "rows": len(sel), "classes": {k: sum(r["official_category"] == k for r in sel) for k in FOUR},
            "by_state": {st: sum(r["state"] == st for r in sel) for st in STATES4},
            "by_year": {str(t): sum(r["target_year"] == t for r in sel) for t in s4.TARGET_YEARS},
            "three_states_rows": sum(r["state"] in ORIGINAL for r in sel),
            "blocks": len({r["block_lgd"] for r in sel}), "districts": len({r["district_lgd_code"] for r in sel})}
    return attr, cls, totals


def chrono(cands: list[dict]) -> dict:
    fn = dict(STAGES)
    out = {}
    for stage in ("GWL_ONLY", "GWL_IMD", "MANUAL_GE2_IMD"):
        out[stage] = {}
        for h in (2023, 2024, 2025):
            fit = [r for r in cands if fn[stage](r) and r[f"fit_eligible_when_heldout_{h}"]]
            test = [r for r in cands if fn[stage](r) and r["target_year"] == h]
            out[stage][str(h)] = {"fit_rows": len(fit), "test_rows": len(test),
                                  "fit_classes": dict(Counter(r["official_category"] for r in fit)),
                                  "test_classes_NOT_SHOWN_FOR_2025": h != 2025 and dict(
                                      Counter(r["official_category"] for r in test)) or "count only"}
    return out


# ------------------------------------------------------------------------------------------------ run
def compare_step4(root: Path, cands: list[dict]) -> dict:
    with open(root / STEP4_MANIFEST, encoding="utf-8", newline="") as f:
        ref = {r["candidate_id"]: r for r in csv.DictReader(f)}
    mine = {r["candidate_id"]: r for r in cands if r["state"] in ORIGINAL}
    diffs, examples = Counter(), []
    for cid in set(ref) | set(mine):
        a, b = mine.get(cid), ref.get(cid)
        if a is None or b is None:
            diffs["missing_" + ("level7b" if a is None else "step4")] += 1
            continue
        for k in s4.CANDIDATE_FIELDS:
            if str(a.get(k, "")) != b.get(k, ""):
                diffs[k] += 1
                if len(examples) < 10:
                    examples.append({"candidate_id": cid, "field": k, "level7b": str(a.get(k, "")), "step4": b[k]})
    return {"step4_rows": len(ref), "level7b_rows_three_states": len(mine), "differences": dict(diffs),
            "examples": examples, "identical": not diffs}


def run(root: Path, log=print) -> dict:
    t0 = _now()
    out = root / AUDIT
    if (out / "level7b_summary.json").exists():
        raise RuntimeError(f"{out} already holds a Level 7B run; never overwritten")
    tmp = out.with_name(out.name + ".__building__")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    log(f"[{_now()}] derived label file")
    lab = write_labels(root)
    inp = s4.Inputs(root=root, labels=LABEL_FILE, pilot_states=STATES4,
                    pins={**{k: v for k, v in s4.PINS.items() if k != s4.STEP2_V2}, LABEL_FILE: lab["output_sha256"]})
    log(f"[{_now()}] verifying pinned inputs")
    hashes = s4.verify_inputs(inp)
    states, blocks, nk = load_layers(root, inp)
    log(f"[{_now()}] streaming GWL (4 states)")
    gs = s4.stream_gwl(inp)
    gw_elig = s4.gwl_window_eligibility(gs)
    v3cmp = s4.compare_with_v3(inp, gw_elig)
    log(f"[{_now()}] streaming station rainfall (pilot states present in v3)")
    rs = s4.stream_rain(inp)
    rcmp = s4.compare_rain_with_missing_day_manifest(inp, rs)
    log(f"[{_now()}] station QA")
    gw_qa, rf_qa = s4.run_station_qa(inp, gs, rs, states, blocks)
    gwb, rfb = s4.block_index(gw_qa, gw_elig, rf_qa, rs)
    labels = s4.load_label_candidates(inp)
    cands = s4.build_candidates(inp, labels, blocks, gwb, rfb, gw_qa)
    log(f"[{_now()}] {len(cands)} candidates; comparing with Step 4")
    cmp4 = compare_step4(root, cands)
    if not cmp4["identical"]:
        raise RuntimeError(f"MP/OD/RJ candidates differ from Step 4: {cmp4}")
    log(f"[{_now()}] IMD coverage")
    cov, imd_man = imd_window_coverage(root, {r["block_lgd"] for r in cands if r["geography_eligible"]})
    for r in cands:
        c = cov.get((r["block_lgd"], r["target_year"])) if r["geography_eligible"] else None
        need = s4.coverage_days(s4.window_days(r["target_year"]), IMD_FRACTION)
        r.update(c or {"imd_days_with_value": 0, "imd_window_days": s4.window_days(r["target_year"]),
                       "imd_window_total_mm": "", "imd_land_area_fraction": "", "imd_block_in_release": False})
        r["imd_eligible"] = bool(c) and c["imd_days_with_value"] >= need
        r["imd_partial_land_cover_flag"] = bool(c) and float(c["imd_land_area_fraction"] or 0) < IMD_PARTIAL_LAND
        r["manual_ge2_or_gwl"] = (r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"] or
                                  r["gwl_manual_stations_ge2_variant_sign_restricted"] > 0)
        reason = ""
        if r["geography_eligible"]:
            if not r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"]:
                reason = (r["scenario_all_abstention_reasons"].split(";")[0]
                          if r["scenario_all_abstention_reasons"].startswith("GWL") else "GWL_NOT_ELIGIBLE")
            elif not r["imd_eligible"]:
                reason = "IMD_COVERAGE_BELOW_90"
        r["gwl_imd_abstention_reason"] = reason
        r["imd_source_id"] = "IMD_RF25_GRIDDED"
    attr, cls, totals = tables(cands)
    fields = s4.CANDIDATE_FIELDS + ["imd_source_id", "imd_days_with_value", "imd_window_days", "imd_window_total_mm",
                                    "imd_land_area_fraction", "imd_block_in_release", "imd_eligible",
                                    "imd_partial_land_cover_flag", "manual_ge2_or_gwl", "gwl_imd_abstention_reason"]
    n, h = s4._write_csv_gz(tmp / "level7b_candidate_manifest.csv.gz", fields,
                            ({k: r.get(k, "") for k in fields} for r in cands))
    s4._write_csv(tmp / "level7b_attrition_by_state_year.csv", attr, list(attr[0]))
    s4._write_csv(tmp / "level7b_class_counts_by_state_year.csv", cls, list(cls[0]))
    kerala_stations = Counter((q["location_status"], q["block_assignment_status"]) for k, q in gw_qa.items()
                              if k[0] == "Kerala")
    summary = {
        "started_at": t0, "finished_at": _now(), "code_sha256": sha256(Path(__file__)),
        "step4_code_sha256": sha256(Path(s4.__file__)), "inputs": hashes,
        "imd_release": IMD, "imd_release_manifest_sha256": sha256(root / IMD / "manifest.json"),
        "labels": lab, "kerala_block_polygons_loaded": nk,
        "gwl_v3_comparison": v3cmp, "station_rain_comparison": rcmp,
        "station_rain_states_in_v3": sorted({k[0] for k in rs["stations"]}),
        "kerala_gwl_station_location_qa": {f"{a}|{b}": v for (a, b), v in sorted(kerala_stations.items())},
        "step4_reproduction": cmp4, "candidates": n, "candidate_manifest_sha256": h,
        "reference_counts_step4": REFERENCE, "totals": totals, "chronological": chrono(cands),
        "imd_partial_land_cover_rows_in_GWL_IMD": sum(1 for r in cands if r["imd_partial_land_cover_flag"] and
                                                      dict(STAGES)["GWL_IMD"](r)),
        "imd_rule": f"days with an IMD block value >= {IMD_FRACTION:.0%} of the H12 window days",
        "no_model_trained": True, "no_feature_table_written": True,
    }
    (tmp / "level7b_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str),
                                              encoding="utf-8")
    if out.exists():
        for p in tmp.iterdir():
            if (out / p.name).exists():
                raise RuntimeError(f"{out / p.name} exists; never overwritten")
            os.replace(p, out / p.name)
        tmp.rmdir()
    else:
        os.replace(tmp, out)
    log(f"[{_now()}] done")
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run"])
    a = ap.parse_args(argv)
    s = run(ROOT)
    print(json.dumps({"totals": s["totals"], "step4_reproduction": {k: s["step4_reproduction"][k] for k in
                                                                    ("identical", "differences")},
                      "gwl_v3_comparison": s["gwl_v3_comparison"]}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
