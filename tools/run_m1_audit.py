"""M1 read-only audit of legacy AquaViz assets.

Usage (from E:\\classification):
    .venv\\Scripts\\python.exe tools\\run_m1_audit.py                 # all phases, cached where possible
    .venv\\Scripts\\python.exe tools\\run_m1_audit.py --phase profile --only GW03 --force

Phases: snapshot, hash, profile, checkpoints, overlap, reports.
Outputs: data/audit/m1/*.csv (deliverables) and data/audit/m1/work/* (evidence and caches).
Legacy roots are only read. SQLite files are read through temporary copies in logs/m1_tmp.
No network access, no collector execution.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.m1_audit import checkpoints as ck  # noqa: E402
from tools.m1_audit import overlap as ov  # noqa: E402
from tools.m1_audit import profilers as pf  # noqa: E402
from tools.m1_audit.common import (OUTPUT_DIR, PROJECT_ROOT, WORK_DIR, ensure_output_path, iter_files,  # noqa: E402
                                   legacy_roots, load_config, read_csv, sha256_file, tree_digest, write_csv,
                                   write_json)
from tools.m1_audit import reports as rp  # noqa: E402

SNAPSHOT_BEFORE = WORK_DIR / "legacy_snapshot_before.csv"
CHECKSUMS = WORK_DIR / "legacy_file_checksums.csv"
PROFILE_DIR = WORK_DIR / "profiles"
SNAP_COLS = ["root_id", "relpath", "size", "mtime_ns"]


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# ============================================================================ snapshot + hashing
def take_snapshot(cfg) -> list[dict]:
    rows = []
    for rid, root in legacy_roots(cfg).items():
        if not root.exists():
            continue
        for p in iter_files(root):
            st = p.stat()
            rows.append({"root_id": rid, "relpath": p.relative_to(root).as_posix(), "size": st.st_size,
                         "mtime_ns": st.st_mtime_ns})
    return rows


def phase_snapshot(cfg, legacy, force=False):
    if SNAPSHOT_BEFORE.exists() and not force:
        log(f"snapshot exists: {SNAPSHOT_BEFORE.name} (kept; use --force to retake)")
        return
    rows = take_snapshot(cfg)
    write_csv(SNAPSHOT_BEFORE, SNAP_COLS, rows, legacy)
    write_json(WORK_DIR / "legacy_snapshot_before.meta.json",
               {"taken_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "files": len(rows),
                "bytes": sum(r["size"] for r in rows)}, legacy)
    log(f"snapshot: {len(rows)} files")


def phase_hash(cfg, legacy):
    roots = legacy_roots(cfg)
    cache = {}
    if CHECKSUMS.exists():
        for r in read_csv(CHECKSUMS):
            cache[(r["root_id"], r["relpath"])] = r
    rows = []
    t0 = time.time()
    done_bytes = 0
    for snap in read_csv(SNAPSHOT_BEFORE):
        key = (snap["root_id"], snap["relpath"])
        c = cache.get(key)
        p = roots[snap["root_id"]] / snap["relpath"]
        st = p.stat()
        if c and c["size"] == str(st.st_size) and c["mtime_ns"] == str(st.st_mtime_ns):
            rows.append(c)
            continue
        rows.append({"root_id": snap["root_id"], "relpath": snap["relpath"], "size": st.st_size,
                     "mtime_ns": st.st_mtime_ns, "sha256": sha256_file(p)})
        done_bytes += st.st_size
        if len(rows) % 500 == 0:
            log(f"  hashed {len(rows)} files, {done_bytes / 1e9:.1f} GB new in {time.time() - t0:.0f}s")
    write_csv(CHECKSUMS, SNAP_COLS + ["sha256"], rows, legacy)
    log(f"hash: {len(rows)} files ({done_bytes / 1e9:.2f} GB newly hashed) in {time.time() - t0:.0f}s")


# ============================================================================ assets
def asset_files(cfg, asset) -> list[Path]:
    root = legacy_roots(cfg)[asset["root"]]
    p = root / asset["path"]
    if asset["kind"] == "file":
        return [p] if p.exists() else []
    if not p.is_dir():
        return []
    pattern = asset.get("pattern", "*")
    return sorted(f for f in p.glob(pattern) if f.is_file())


def expand_assets(cfg) -> list[dict]:
    """Return assets with 'expand' kinds split into one asset per file (ids <ID>-NN)."""
    out = []
    for a in cfg["assets"]:
        if a["kind"] != "expand":
            out.append(a)
            continue
        root = legacy_roots(cfg)[a["root"]]
        files = sorted(f for f in (root / a["path"]).glob(a["pattern"]) if f.is_file())
        for i, f in enumerate(files, 1):
            b = dict(a, id=f"{a['id']}-{i:02d}", kind="file", path=f.relative_to(root).as_posix())
            out.append(b)
    return out


def run_profiler(cfg, asset) -> dict:
    files = asset_files(cfg, asset)
    kind = asset["profiler"]
    window = tuple(asset["window"]) if asset.get("window") else None
    if not files:
        return {"asset_id": asset["id"], "error": "no files found"}
    mode = asset.get("mode", "")
    if kind == "nwdp_csv":
        prof = pf.ObsProfile(asset["id"], dedup="contiguous")
        return pf.profile_nwdp_csv(files[0], prof, mode) | {"coverage": prof.coverage_rows()}
    if kind == "nwdp_jsonl":
        prof = pf.ObsProfile(asset["id"], dedup="contiguous")
        return pf.profile_nwdp_jsonl(files[0], prof, mode) | {"coverage": prof.coverage_rows()}
    if kind == "wris_page_dirs":
        prof = pf.ObsProfile(asset["id"], dedup="flush", window=window)
        base = legacy_roots(cfg)[asset["root"]] / asset["path"]
        return pf.profile_wris_page_dirs(base, prof) | {"coverage": prof.coverage_rows()}
    if kind == "pilot_gz":
        prof = pf.ObsProfile(asset["id"], dedup="flush")
        base = legacy_roots(cfg)[asset["root"]] / asset["path"]
        return pf.profile_pilot_gz(base, prof) | {"coverage": prof.coverage_rows()}
    if kind == "model_bodies":
        # Include retries and probes in archive counts. Keep checkpoint scope explicit.
        root = legacy_roots(cfg)["MODEL"]
        db = root / "AquaViz_ML/logs/india_wris/groundwater_level/tamil_nadu/collection.sqlite"
        from tools.m1_audit.common import SqliteCopy
        with SqliteCopy(db) as sc:
            referenced = {r[0]: f"{r[1]}#p{r[2]}" for r in sc.con.execute("select file, job, page from pages")}
        ref_files = [f for f in files if f.name in referenced]
        prof = pf.ObsProfile(asset["id"], dedup="flush")
        out = pf.profile_body_files(files, prof, referenced)
        out["extras"]["body_files_total"] = len(files)
        out["extras"]["body_files_referenced_by_checkpoint"] = len(ref_files)
        return out | {"coverage": prof.coverage_rows()}
    if kind == "wris_jsonl":
        prof = pf.ObsProfile(asset["id"], dedup="flush")
        return pf.profile_wris_jsonl(files[0], prof) | {"coverage": prof.coverage_rows()}
    if kind == "et_responses":
        prof = pf.ObsProfile(asset["id"], dedup="flush")
        base = legacy_roots(cfg)[asset["root"]] / asset["path"]
        return pf.profile_et_responses(base, prof) | {"coverage": prof.coverage_rows()}
    if kind == "et_jsonl":
        prof = pf.ObsProfile(asset["id"], dedup="flush")
        return pf.profile_et_jsonl(files[0], prof) | {"coverage": prof.coverage_rows()}
    if kind == "pan_jsonl":
        prof = pf.ObsProfile(asset["id"], dedup="contiguous")
        return pf.profile_pan_jsonl(files[0], prof) | {"coverage": prof.coverage_rows()}
    if kind == "token_count":
        return {"asset_id": asset["id"], "station_code_tokens": pf.count_token(files[0]),
                "note": "count of the JSON key \"stationCode\" in a derived combined export (not parsed)"}
    if kind == "gz_rowcount":
        return {"asset_id": asset["id"], **pf.gz_csv_rowcount(files, legacy_roots(cfg)[asset["root"]] / asset["path"])}
    if kind == "district_summary":
        rows = read_csv(files[0])
        return {"asset_id": asset["id"], "data_rows": len(rows),
                "district_count": len({r["district_code"] for r in rows if r["district_code"]})}
    if kind == "label_csv":
        return {"asset_id": asset["id"], **pf.profile_label_csv(files[0])}
    if kind == "nasa_params":
        params = set()
        for f in files:
            body = json.loads(f.read_text(encoding="utf-8"))
            params |= set(((body.get("properties") or {}).get("parameter") or {}).keys())
        return {"asset_id": asset["id"], "parameters": sorted(params), "files": len(files)}
    if kind == "json_keys":
        body = json.loads(files[0].read_text(encoding="utf-8"))
        keys = set()

        def walk(o, depth=0):
            if isinstance(o, dict) and depth < 4:
                for k, v in o.items():
                    if k in ("daily", "hourly") and isinstance(v, dict):
                        keys.update(v.keys())
                    walk(v, depth + 1)
            elif isinstance(o, list) and o and depth < 4:
                walk(o[0], depth + 1)
        walk(body)
        return {"asset_id": asset["id"], "variables": sorted(keys)}
    return {"asset_id": asset["id"], "profiler": "none"}


def phase_profile(cfg, legacy, only=None, force=False):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    for a in expand_assets(cfg):
        if a["profiler"] == "none" or (only and a["id"] not in only and a["id"].split("-")[0] not in only):
            continue
        out = PROFILE_DIR / f"{a['id']}.json"
        if out.exists() and not force:
            continue
        t0 = time.time()
        log(f"profile {a['id']} ({a['profiler']}) ...")
        try:
            result = run_profiler(cfg, a)
        except Exception as exc:  # recorded, never hidden
            result = {"asset_id": a["id"], "error": f"{type(exc).__name__}: {exc}"}
        result["elapsed_sec"] = round(time.time() - t0, 1)
        write_json(out, result, legacy)
        log(f"  {a['id']}: {result.get('records_total', result.get('rows', ''))} in {result['elapsed_sec']}s"
            + (f"  ERROR {result['error']}" if "error" in result else ""))


# ============================================================================ checkpoints
def phase_checkpoints(cfg, legacy):
    roots = legacy_roots(cfg)
    claims = cfg["claims"]
    out = {"checks": [], "summaries": {}}
    cls = roots["CLSMODEL"]
    if cls.exists():
        checks, summ, completion = ck.audit_pilot(cls / "data/checkpoints/groundwater_checkpoint.sqlite",
                                                  cls / "data/raw/groundwater/responses", claims["pilot"])
        out["checks"] += checks
        out["summaries"]["pilot"] = summ
        write_csv(WORK_DIR / "pilot_request_completion_by_pair.csv", list(completion[0].keys()), completion, legacy)
    model = roots["MODEL"] / "AquaViz_ML"
    checks, summ, _ = ck.audit_model(model / "logs/india_wris/groundwater_level/tamil_nadu/collection.sqlite",
                                     model / "archive/india_wris/groundwater_level/tamil_nadu/collection",
                                     model / "logs/india_wris/groundwater_level/tamil_nadu",
                                     model / "data/raw/india_wris/groundwater_level/tamil_nadu.jsonl", claims["model"])
    out["checks"] += checks
    out["summaries"]["model"] = summ
    et = roots["AQUA"] / "data/raw/india_wris/evapotranspiration"
    et_claims = json.loads((et / "audit.json").read_text(encoding="utf-8"))
    checks, summ, coverage = ck.audit_et(et / "checkpoint.sqlite", et, et / "tamil_nadu.jsonl", et_claims)
    out["checks"] += checks
    out["summaries"]["et"] = summ
    for path, label, asset in ((et / "checkpoint_backup_20261130_213940.sqlite", "ET-BACKUP", "ET04"),
                               (et / "before_recent_search/checkpoint.sqlite", "ET-BEFORE", "ET05")):
        c, s = ck.audit_et_secondary(path, label, asset)
        out["checks"] += c
        out["summaries"][label] = s
    write_json(WORK_DIR / "checkpoint_audit.json", out, legacy)
    log(f"checkpoints: {len(out['checks'])} checks")


# ============================================================================ overlap
def phase_overlap(cfg, legacy):
    roots = legacy_roots(cfg)
    results = []

    def add(cid, a, b, ctype, scope, key, res, conclusion_fn):
        res = dict(res)
        results.append({"comparison_id": cid, "source_a": a, "source_b": b, "comparison_type": ctype, "scope": scope,
                        "key_definition": key, "result": res, "conclusion": conclusion_fn(res)})
        log(f"  {cid}: {conclusion_fn(res)[:110]}")

    profiles = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in PROFILE_DIR.glob("*.json")}

    # OV-GW-01 / OV-RF-01: NWDP CSV vs its JSONL conversion, order-independent logical digests
    for cid, a, b in (("OV-GW-01", "GW03", "GW04"), ("OV-RF-01", "RF03", "RF05")):
        pa, pb = profiles.get(a, {}), profiles.get(b, {})
        res = {"a_rows": pa.get("logical_count"), "b_rows": pb.get("logical_count"),
               "a_digest": pa.get("logical_digest"), "b_digest": pb.get("logical_digest"),
               "a_exact_duplicate_rows": pa.get("exact_duplicate_rows"), "b_exact_duplicate_rows": pb.get("exact_duplicate_rows")}
        add(cid, a, b, "LOGICAL_ROW_MULTISET", "whole file",
            "every column except row serials (SlNo, _id); null/blank normalised to ''",
            res, lambda r: ("IDENTICAL row multiset (same count and order-independent 64-bit digest); b is a format conversion of a"
                            if r["a_digest"] and r["a_digest"] == r["b_digest"] and r["a_rows"] == r["b_rows"]
                            else "DIFFERENT row multisets; not a pure conversion"))

    gw7 = roots["D_GW7Y"] / "datasets/raw"
    gw2000 = roots["D_GW2000"] / "datasets/raw"
    pilot = roots["CLSMODEL"] / "data/raw/groundwater/responses"

    def obs_conclusion(r):
        if not r["common_keys"]:
            return "NO common observation keys in scope"
        return (f"{r['common_keys']} common keys, {r['a_only_keys']} only in A, {r['b_only_keys']} only in B, "
                f"{r['conflicting_values_on_common_keys']} conflicting values")

    # OV-GW-02: D 2000-2026 run vs D 7-year run, CGWB, districts present in both, 2019-01-17..2026-01-01
    shared = sorted({p.name for p in gw2000.iterdir() if p.is_dir()} & {p.name for p in gw7.iterdir() if p.is_dir()})
    for d in shared:
        a = ov.wris_keyset("GW12", ov.iter_wris_page_dirs(gw2000, {d}), agency="CGWB", lo="2019-01-01", hi="2026-01-01")
        b = ov.wris_keyset("GW15", ov.iter_wris_page_dirs(gw7, {d}), agency="CGWB", lo="2019-01-01", hi="2026-01-01")
        add(f"OV-GW-02-{d}", "GW12", "GW15", "OBSERVATION_KEYS", f"CGWB {d} 2019-01-01..2026-01-01",
            "(stationCode, dataTime, datatypeCode, dataAcquisitionMode) -> dataValue", ov.compare(a, b), obs_conclusion)

    # OV-GW-03: D 7-year CGWB vs pilot API (Tamil Nadu / COIMBATORE / CGWB), 2020-01-01..2026-01-01
    if pilot.exists():
        flt = lambda p: "district=COIMBATORE" in p.as_posix() and "agency=CGWB" in p.as_posix()
        a = ov.wris_keyset("GW15", ov.iter_wris_page_dirs(gw7, {"Coimbatore"}), agency="CGWB", lo="2020-01-01", hi="2026-01-01")
        b = ov.wris_keyset("GW05", ov.iter_pilot_gz(pilot, flt), agency="CGWB", lo="2020-01-01", hi="2026-01-01")
        add("OV-GW-03", "GW15", "GW05", "OBSERVATION_KEYS", "CGWB Coimbatore 2020-01-01..2026-01-01",
            "(stationCode, dataTime, datatypeCode, dataAcquisitionMode) -> dataValue", ov.compare(a, b), obs_conclusion)

        # OV-GW-04: NWDP TN SW GW telemetry export vs pilot API, Coimbatore, 2021-01-01..2025-12-31 (name-based)
        flt2 = lambda p: "district=COIMBATORE" in p.as_posix() and "agency=Tamil_Nadu_SW_GW" in p.as_posix()
        nw = roots["AQUA"] / "Ground Water/gwl_tel_6_hourly_tamil_nadu_sw_gw_tn_2021_2025.csv"
        a = ov.name_time_keyset_nwdp("GW03", nw, district="Coimbatore", lo="2021-01-01", hi="2025-12-31")
        b = ov.name_time_keyset_wris("GW05", ov.iter_pilot_gz(pilot, flt2), agency="Tamil Nadu SW GW", district="COIMBATORE",
                                     lo="2021-01-01", hi="2025-12-31")
        res = ov.compare(a, b) | ov.name_identity(a, b)
        res["value_relation_on_matched_keys"] = ov.value_pairs_nwdp_wris(
            nw, ov.iter_pilot_gz(pilot, flt2), "Tamil Nadu SW GW", "Coimbatore", "2021-01-01", "2025-12-31")
        add("OV-GW-04", "GW03", "GW05", "NAME_TIME_KEYS (identity ambiguous)", "Tamil Nadu SW GW Coimbatore 2021-2025",
            "(normalised station name, minute) -> value; station names are not identifiers", res, obs_conclusion)

    # OV-GW-05: MODEL archive vs D 7-year run, CGWB, all MODEL districts, 2019-01-17..2026-01-01
    model_files = sorted((roots["MODEL"] / "AquaViz_ML/archive/india_wris/groundwater_level/tamil_nadu/collection").glob("*.body"))
    a = ov.wris_keyset("GW09", ov.iter_body_files(model_files), agency="CGWB", lo="2019-01-17", hi="2026-01-01")
    b = ov.wris_keyset("GW15", ov.iter_wris_page_dirs(gw7), agency="CGWB", lo="2019-01-17", hi="2026-01-01")
    res = ov.compare(a, b)
    res["note"] = "A holds every archived body including retries; internal duplicates are expected"
    add("OV-GW-05", "GW09", "GW15", "OBSERVATION_KEYS", "CGWB Tamil Nadu 2019-01-17..2026-01-01",
        "(stationCode, dataTime, datatypeCode, dataAcquisitionMode) -> dataValue", res, obs_conclusion)

    # OV-RF-02: CWC manual daily export (NWDP) vs D rainfall API pages (CWC), name/time based
    rf_csv = roots["D_ML"] / "AquaViz_ML/data/raw/rainfall_manual_daily_cwc_tn_2021_2025.csv"
    rf7 = roots["D_RF7Y"] / "datasets/raw"
    a = ov.name_time_keyset_nwdp("RF06", rf_csv, lo="2021-01-01", hi="2026-01-01")
    b = ov.name_time_keyset_wris("RF07", ov.iter_wris_page_dirs(rf7), agency="CWC", lo="2021-01-01", hi="2026-01-01")
    add("OV-RF-02", "RF06", "RF07", "NAME_TIME_KEYS (identity ambiguous)", "CWC Tamil Nadu 2021-01-01..2026-01-01",
        "(normalised station name, minute) -> value", ov.compare(a, b) | ov.name_identity(a, b), obs_conclusion)

    # OV-ET-01: ET export vs ET response archive (district, date)
    et = roots["AQUA"] / "data/raw/india_wris/evapotranspiration"
    pa, pb = profiles.get("ET02", {}), profiles.get("ET01", {})
    add("OV-ET-01", "ET02", "ET01", "RECORD_COUNTS", "Tamil Nadu ET, all dates",
        "export rows vs records in archived response bodies (archive includes repeats from overlapping windows)",
        {"a_rows": pa.get("records_total"), "b_rows": pb.get("records_total"),
         "b_duplicate_key_rows": pb.get("duplicate_key_rows"), "b_conflicting_duplicate_key_rows": pb.get("conflicting_duplicate_key_rows"),
         "b_unique_district_days": (pb.get("records_total") or 0) - (pb.get("duplicate_key_rows") or 0)},
        lambda r: f"export {r['a_rows']} rows; archive {r['b_rows']} records = {r['b_unique_district_days']} unique district-days "
                  f"+ {r['b_duplicate_key_rows']} repeats ({r['b_conflicting_duplicate_key_rows']} conflicting)")
    add("OV-ET-02", "ET01", "ET08", "NOT_COMPARABLE", "Tamil Nadu", "n/a",
        {"reason": "India-WRIS ET is district-daily ET from the NRSC VIC model (unit and actual versus reference ET both UNVERIFIED); ET08 is station pan evaporation"},
        lambda r: "NOT EQUIVALENT measurements; no overlap computed and none may be merged")

    # OV-GE: label cross-checks (name-based, single cycle)
    aq = roots["AQUA"] / "data/processed/level4_phase3a"
    ml = roots["D_ML"] / "AquaViz_ML"
    res = ov.label_agreement(aq / "_raw_gec_2024.csv", ("assessment_year", "district", "assessment_unit_name", "category"),
                             ml / "data/raw/tamil_nadu_2024_firka_labels.csv",
                             ("assessment_year", "district", "assessment_unit_name", "quantity_gec_category"), year="2024")
    add("OV-GE-01", "GE05 (_raw_gec_2024)", "GE09", "LABEL_AGREEMENT", "Tamil Nadu firkas, cycle 2024",
        "(district, unit name) -> category; name-based check only, never a merge", res,
        lambda r: f"{r['common_name_keys']} common units, {r['category_disagreements']} category disagreements, "
                  f"{r['a_only']} only in A, {r['b_only']} only in B")
    res = ov.label_agreement(aq / "_raw_gec_2022.csv", ("assessment_year", "district", "assessment_unit_name", "category"),
                             ml / "data/processed/aquaviz_gec_2022_official_firka_labels.csv",
                             ("assessment_year", "district", "assessment_unit_name", "report_category"), year="2022")
    add("OV-GE-02", "GE05 (_raw_gec_2022)", "GE10", "LABEL_AGREEMENT", "Tamil Nadu firkas, cycle 2022",
        "(district, unit name) -> category; name-based check only", res,
        lambda r: f"{r['common_name_keys']} common units, {r['category_disagreements']} category disagreements, "
                  f"{r['a_only']} only in A, {r['b_only']} only in B")
    res = ov.label_agreement(roots["AQUA"] / "firka/tamil_nadu_gec_2025_firka_assessments.csv",
                             ("assessment_year", "district", "assessment_unit_name", "category"),
                             roots["AQUA"] / "data/processed/level4_phase3b/01_historical_target_label_registry_v1.csv",
                             ("cycle_year", "district_canonical", "assessment_unit_name_original", "category"), year="2025")
    add("OV-GE-03", "GE04", "GE06", "LABEL_AGREEMENT", "Tamil Nadu firkas, cycle 2025",
        "(district, unit name) -> category; name-based check only", res,
        lambda r: f"{r['common_name_keys']} common units, {r['category_disagreements']} category disagreements, "
                  f"{r['a_only']} only in A, {r['b_only']} only in B")
    write_json(WORK_DIR / "overlap_results.json", results, legacy)
    log(f"overlap: {len(results)} comparisons")


# ============================================================================ main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase", default="all",
                    choices=["all", "snapshot", "hash", "profile", "checkpoints", "overlap", "reports"])
    ap.add_argument("--only", default="", help="comma-separated asset ids for the profile phase")
    ap.add_argument("--force", action="store_true", help="recompute cached outputs of the selected phase")
    args = ap.parse_args(argv)
    cfg = load_config()
    legacy = list(legacy_roots(cfg).values())
    ensure_output_path(OUTPUT_DIR, legacy)
    only = {s.strip() for s in args.only.split(",") if s.strip()} or None
    phases = ["snapshot", "hash", "profile", "checkpoints", "overlap", "reports"] if args.phase == "all" else [args.phase]
    for ph in phases:
        t0 = time.time()
        log(f"=== phase {ph}")
        if ph == "snapshot":
            phase_snapshot(cfg, legacy, args.force)
        elif ph == "hash":
            phase_hash(cfg, legacy)
        elif ph == "profile":
            phase_profile(cfg, legacy, only, args.force)
        elif ph == "checkpoints":
            phase_checkpoints(cfg, legacy)
        elif ph == "overlap":
            phase_overlap(cfg, legacy)
        elif ph == "reports":
            rp.build_all(cfg, legacy, expand_assets(cfg), asset_files)
        log(f"=== phase {ph} done in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
