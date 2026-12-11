"""Level 8A: Post-review Level 7B Kerala counts and MAIN_WITHOUT_KERALA / MAIN_WITH_KERALA feature tables.

No model training or fitting. Runs unchanged Step 4 feature extraction + Level 7B IMD block rainfall
under .venv_geo, enforcing assert_no_leakage on every row.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from level7b_more_data import h12_extension as l7b
from offline_followup import step3_v3_corrections as v3
from offline_followup import step4_h12_dataset as s4

ROOT = Path(__file__).resolve().parents[1]
OUT_BASE = "data/processed/h12/level8a_20261211"
AUDIT_DIR = "data/audit/level8a_kerala"
STEP4_GWL_ONLY = "data/processed/h12/step4_h12_20261210/GWL_ONLY/h12_feature_table_gwl_only_sensitivity.csv.gz"
FOUR = s4.FOUR_CLASSES


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_all(root: Path = ROOT, log=print) -> dict:
    # Ensure Level 7B derived label file exists and matches expected SHA-256
    lab = l7b.write_labels(root)
    inp = s4.Inputs(
        root=root,
        labels=l7b.LABEL_FILE,
        pilot_states=l7b.STATES4,
        pins={**{k: v for k, v in s4.PINS.items() if k != s4.STEP2_V2}, l7b.LABEL_FILE: lab["output_sha256"]},
    )
    hashes_before = s4.verify_inputs(inp)
    states, blocks, nk = l7b.load_layers(root, inp)

    log(f"[{_now()}] streaming GWL with values (4 states)")
    gs = s4.stream_gwl(inp, collect_values=True)
    gw_elig = s4.gwl_window_eligibility(gs)
    log(f"[{_now()}] streaming Rainfall with values (3 pilot states in v3)")
    rs = s4.stream_rain(inp, collect_values=True)
    gw_qa, rf_qa = s4.run_station_qa(inp, gs, rs, states, blocks)
    gwb, rfb = s4.block_index(gw_qa, gw_elig, rf_qa, rs)
    labels = s4.load_label_candidates(inp)
    cands = s4.build_candidates(inp, labels, blocks, gwb, rfb, gw_qa)

    # IMD coverage for all geography-eligible blocks
    cov, imd_man = l7b.imd_window_coverage(root, {r["block_lgd"] for r in cands if r["geography_eligible"]})
    for r in cands:
        c = cov.get((r["block_lgd"], r["target_year"])) if r["geography_eligible"] else None
        need = s4.coverage_days(s4.window_days(r["target_year"]), l7b.IMD_FRACTION)
        r.update(c or {"imd_days_with_value": 0, "imd_window_days": s4.window_days(r["target_year"]),
                       "imd_window_total_mm": "", "imd_land_area_fraction": "", "imd_block_in_release": False})
        r["imd_eligible"] = bool(c) and c["imd_days_with_value"] >= need
        r["imd_partial_land_cover_flag"] = bool(c) and float(c["imd_land_area_fraction"] or 0) < l7b.IMD_PARTIAL_LAND
        r["manual_ge2_or_gwl"] = (
            r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"]
            or r["gwl_manual_stations_ge2_variant_sign_restricted"] > 0
        )

    # Precompute block-year GWL and Station RF feature records identically to step4_h12_dataset.build_feature_table
    gw_by_block = {"primary": defaultdict(list), "ge2": defaultdict(list)}
    for k, e in gw_elig.items():
        st, t, md, ag, sc = k
        q = gw_qa[(st, ag, md, sc)]
        if not (q["usable_for_block_matching"] and e["sign_restricted"]):
            continue
        f = None
        if e["primary_ge4_same_cycle"]:
            f = s4.gwl_station_features(gs["vals"][k])
            gw_by_block["primary"][(q["block_lgd"], t, md)].append(f)
        if md == "Manual" and (e["primary_ge4_same_cycle"] or e["experimental_manual_ge2_same_cycle"]):
            gw_by_block["ge2"][(q["block_lgd"], t, md)].append(f or s4.gwl_station_features(gs["vals"][k]))

    rf_by_block = defaultdict(list)
    for key in rs["stations"]:
        q = rf_qa[key]
        if not q["usable_for_block_matching"]:
            continue
        for t in s4.TARGET_YEARS:
            f = s4.rain_station_features(rs["vals"].get(key + (t,), []), t)
            if f:
                rf_by_block[(q["block_lgd"], t)].append(f)

    fd = s4.feature_dictionary()
    feat_cols = [r["column"] for r in fd if r["role"] == "FEATURE"]
    s4.check_predictor_columns(feat_cols, fd)
    id_cols = [
        "candidate_id", "state", "target_year", "block_lgd", "district_lgd_code", "official_category",
        "label_publication_date", "earliest_verified_availability", "prediction_cutoff",
        "fit_eligible_when_heldout_2023", "fit_eligible_when_heldout_2024", "fit_eligible_when_heldout_2025",
        "baseline_persistence_prior_category", "baseline_persistence_prior_year", "source_record_id",
        "source_document_sha256",
    ]
    imd_cols = [
        "imd_source_id", "imd_days_with_value", "imd_window_days", "imd_window_total_mm",
        "imd_mean_daily_mm", "imd_land_area_fraction", "imd_eligible",
        "imd_partial_land_cover_flag", "imd_publication_date_status",
    ]
    flag_cols = ["is_kerala", "kerala_review_status"]
    base_fields = id_cols + feat_cols + ["rf_min_station_completeness"] + list(s4.STATUS_LABELS)
    all_fields = base_fields + imd_cols + flag_cols

    designs = {
        "GWL_ONLY": {
            "pred": lambda r: r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"],
            "manual_gate": "primary", "needs_rf": False,
            "file": "level8a_gwl_only.csv.gz",
        },
        "GWL_IMD": {
            "pred": lambda r: r["sensitivity_gwl_only_eligible_NOT_AUTHORIZED"] and r["imd_eligible"],
            "manual_gate": "primary", "needs_rf": False,
            "file": "level8a_gwl_imd.csv.gz",
        },
        "MANUAL_GE2_IMD": {
            "pred": lambda r: r["geography_eligible"] and r["imd_eligible"] and r["manual_ge2_or_gwl"],
            "manual_gate": "ge2", "needs_rf": False,
            "file": "level8a_manual_ge2_imd.csv.gz",
        },
    }

    versions = {
        "MAIN_WITHOUT_KERALA": lambda r: r["state"] in l7b.ORIGINAL,
        "MAIN_WITH_KERALA": lambda r: r["state"] in l7b.STATES4,
    }

    out_root = root / OUT_BASE
    tmp_root = out_root.with_name(out_root.name + ".__building__")
    if tmp_root.exists():
        import shutil
        shutil.rmtree(tmp_root)
    tmp_root.mkdir(parents=True)

    counts_rows = []
    built_manifest = {}

    for vname, state_fn in versions.items():
        vmanifest = {"version": vname, "kerala_included": vname == "MAIN_WITH_KERALA", "designs": {}}
        for dname, spec in designs.items():
            rows = []
            for c in cands:
                if not (state_fn(c) and spec["pred"](c)):
                    continue
                row, _obs = s4._feature_row(
                    c, id_cols, gw_by_block, rf_by_block, spec["manual_gate"], spec["needs_rf"], feat_cols
                )
                n_days = int(c["imd_days_with_value"] or 0)
                tot_mm = float(c["imd_window_total_mm"]) if c["imd_window_total_mm"] else None
                row.update({
                    "imd_source_id": "IMD_RF25_GRIDDED",
                    "imd_days_with_value": n_days,
                    "imd_window_days": c["imd_window_days"],
                    "imd_window_total_mm": c["imd_window_total_mm"],
                    "imd_mean_daily_mm": f"{tot_mm / n_days:.4f}" if (tot_mm is not None and n_days > 0) else "",
                    "imd_land_area_fraction": c["imd_land_area_fraction"],
                    "imd_eligible": str(bool(c["imd_eligible"])),
                    "imd_partial_land_cover_flag": str(bool(c["imd_partial_land_cover_flag"])),
                    "imd_publication_date_status": "UNKNOWN_REQUIRES_OPERATOR_RULING_ADR0019_D3",
                    "is_kerala": "True" if c["state"] == "Kerala" else "False",
                    "kerala_review_status": "LEVEL8A_REVIEWED_ELIGIBLE" if c["state"] == "Kerala" else "PILOT_3STATE",
                })
                rows.append(row)

            ddir = tmp_root / vname / dname
            n_written, fsha = s4._write_csv_gz(ddir / spec["file"], all_fields, rows)
            by_st = dict(sorted(Counter(r["state"] for r in rows).items()))
            by_cls = dict(sorted(Counter(r["official_category"] for r in rows).items()))
            vmanifest["designs"][dname] = {
                "file": spec["file"], "rows": n_written, "sha256": fsha,
                "kerala_rows": sum(1 for r in rows if r["is_kerala"] == "True"),
                "by_state": by_st, "by_class": by_cls,
            }
            if vname == "MAIN_WITH_KERALA":
                for st in l7b.STATES4:
                    for yr in s4.TARGET_YEARS:
                        sub = [r for r in rows if r["state"] == st and r["target_year"] == yr]
                        cc = Counter(r["official_category"] for r in sub)
                        counts_rows.append({
                            "design": dname, "state": st, "target_year": yr,
                            **{cls: cc.get(cls, 0) for cls in FOUR},
                            "total": len(sub),
                        })

        (tmp_root / vname / "manifest.json").write_text(json.dumps(vmanifest, indent=2), encoding="utf-8")
        built_manifest[vname] = vmanifest

    # Verify MAIN_WITHOUT_KERALA/GWL_ONLY matches Step 4 GWL_ONLY on all 39 shared fields
    step4_ref = {}
    with gzip.open(root / STEP4_GWL_ONLY, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            step4_ref[r["candidate_id"]] = r
    l8_ref = {}
    with gzip.open(tmp_root / "MAIN_WITHOUT_KERALA" / "GWL_ONLY" / "level8a_gwl_only.csv.gz", "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            l8_ref[r["candidate_id"]] = r
    repro_diffs = 0
    for cid in set(step4_ref) | set(l8_ref):
        a, b = step4_ref.get(cid), l8_ref.get(cid)
        if a is None or b is None or any(a[k] != b[k] for k in base_fields):
            repro_diffs += 1

    # Write post-review class counts CSV under data/audit/level8a_kerala/
    audit_dir = root / AUDIT_DIR
    audit_dir.mkdir(parents=True, exist_ok=True)
    with (audit_dir / "level8a_class_counts_after_review.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["design", "state", "target_year", *FOUR, "total"], lineterminator="\n")
        w.writeheader()
        w.writerows(counts_rows)

    summary = {
        "generated_utc": _now(),
        "inputs_unchanged": s4.verify_inputs(inp) == hashes_before,
        "step4_gwl_only_reproduction_diffs": repro_diffs,
        "kerala_polygons_loaded": nk,
        "versions": built_manifest,
        "no_model_trained": True,
    }
    (tmp_root / "level8a_datasets_manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (audit_dir / "level8a_datasets_manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    if out_root.exists():
        import shutil
        shutil.rmtree(out_root)
    os.replace(tmp_root, out_root)
    log(f"[{_now()}] done; repro_diffs={repro_diffs}")
    return summary


if __name__ == "__main__":
    print(json.dumps(build_all(), indent=2))
