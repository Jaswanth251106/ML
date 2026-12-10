"""M8 build pipeline: readiness gates, resumable partition processing, fusion, datasets, audits.

Everything is read-only on inputs; outputs go to the M8 directories only (or the synthetic offline tree).
"""
from __future__ import annotations

import json
import logging
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import evapotranspiration_features as etf
from . import groundwater_features as gwf
from . import rainfall_features as rf
from .assessment_labels import load_label_rows, merge_agreeing_series
from .coverage_validator import evaluate, exclusion_record
from .dataset_builder import (assemble, base_record, feature_quality, split_manifest)
from .dataset_manifest import final_status, output_checksums
from .feature_fusion import FeatureContext
from .io_utils import (HAVE_PARQUET, partition_files, sha256_file, write_csv, write_json, write_table)
from .source_inventory import PATTERN, SOURCES, input_manifest, source_status
from .spatial_alignment import HAVE_SHAPELY, DistrictResolver, assign_station, load_csv, load_indexes, unit_stations
from .temporal_alignment import cutoff_for, history

PIPELINE_VERSION = "m8-pipeline-1.0.0"


class InterruptedBuild(RuntimeError):
    """Raised by the test hook ``fail_after`` to simulate an interruption between partitions."""


# ----------------------------------------------------------------------------------------------- readiness
def check_readiness(root: Path, cfg: dict, stable_seconds: int = 120) -> dict:
    gates = []

    def gate(name, passed, detail, blocking=True):
        gates.append({"gate": name, "passed": bool(passed), "blocking": blocking, "detail": detail})

    srcs = {s: source_status(root, cfg, s, stable_seconds=stable_seconds) for s in SOURCES}
    for s, st in srcs.items():
        gate(f"source_ready:{s}", st["ready"], st["blockers"] or f"{st['partition_files']} partition file(s)")
    ms = cfg["measurement_semantics"]
    prim = cfg["groundwater_processing"]["primary_mode"]
    gw_prim = [e for e in ms["groundwater"] if e["mode_dataset"] == prim]
    ok_gw = any(e["status"] == "VERIFIED" or (e["status"] == "PROVISIONAL" and ms.get("accept_provisional"))
                for e in gw_prim)
    gate("groundwater_semantics_primary_mode", ok_gw,
         f"primary mode '{prim}': " + "; ".join(f"{e['datatype_code']}/{e['unit']}={e['status']}" for e in gw_prim))
    ok_rain = any(e["status"] == "VERIFIED" or (e["status"] == "PROVISIONAL" and ms.get("accept_provisional"))
                  for e in ms["rainfall"])
    gate("rainfall_semantics_any_type_verified", ok_rain,
         "; ".join(f"{e['datatype_code']}={e['status']}" for e in ms["rainfall"]))
    et = etf.et_semantics(cfg)
    gate("et_semantics_verified", et["numeric_allowed"],
         "ET unit/quantity unverified: strict_unit_level (with ET) is not built; gwl_rainfall_variant is"
         if not et["numeric_allowed"] else "verified", blocking=False)
    t = cfg["temporal"]
    gate("cutoff_user_approved", t.get("cutoff_user_approved"),
         "31 March cutoff is proposed (evidence in config); datasets are marked EXPERIMENTAL until approved",
         blocking=False)
    missing = [k for k in ("mapping_readiness", "unit_series_links", "india_wris_crosswalk", "lgd_districts",
                           "block_polygons", "district_polygons") if not (root / cfg["paths"][k]).is_file()]
    gate("reference_files_present", not missing, missing or "all present")
    gate("libraries", HAVE_PARQUET and HAVE_SHAPELY,
         f"pyarrow={'yes' if HAVE_PARQUET else 'NO'}, shapely={'yes' if HAVE_SHAPELY else 'NO'} "
         "(run with .venv_geo\\Scripts\\python.exe)")
    blockers = [f"{g['gate']}: {g['detail']}" for g in gates if g["blocking"] and not g["passed"]]
    return {"checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "gates": gates,
            "sources": srcs, "blockers": blockers, "ready_for_final_build": not blockers}


# ------------------------------------------------------------------------------------- partition processing
def _process_partitions(root: Path, cfg: dict, pdirs: dict, work: Path, resolver, log, fail_after=None) -> dict:
    state_p = work / "work_state.json"
    state = json.loads(state_p.read_text(encoding="utf-8")) if state_p.is_file() else {"partitions": {}}
    if state.get("pipeline_version") not in (None, PIPELINE_VERSION):
        log.info("work state from another pipeline version: rebuilding all partitions")
        state = {"partitions": {}}
    state["pipeline_version"] = PIPELINE_VERSION
    stats = {"processed": 0, "skipped_unchanged": 0, "removed_stale": 0, "audit": {}}
    current = set()
    for src in SOURCES:
        odir = work / src
        for s, y, p in partition_files(pdirs[src], PATTERN[src]):
            key = f"{src}/{s}/{y}"
            current.add(key)
            in_sha = sha256_file(p)
            ent = state["partitions"].get(key)
            if ent and ent["input_sha256"] == in_sha and all(
                    (odir / n).is_file() and sha256_file(odir / n) == h for n, h in ent["outputs"].items()):
                stats["skipped_unchanged"] += 1
                stats["audit"][key] = ent["audit"]
                continue
            if fail_after is not None and stats["processed"] >= fail_after:
                write_json(state_p, state)
                raise InterruptedBuild(f"simulated interruption after {stats['processed']} partition(s)")
            if ent:
                for n in ent["outputs"]:
                    (odir / n).unlink(missing_ok=True)
            if src == "groundwater":
                a = gwf.station_days_for_partition(p, s, y, cfg, odir)
                names = [f"station_day_{s}_{y}.csv", f"stations_{s}_{y}.json"]
            elif src == "rainfall":
                a = rf.station_days_for_partition(p, s, y, cfg, odir)
                names = [f"station_day_{s}_{y}.csv", f"stations_{s}_{y}.json"]
            else:
                a = etf.district_days_for_partition(p, s, y, cfg, odir, resolver)
                names = [f"et_day_{s}_{y}.csv", f"et_meta_{s}_{y}.json"]
            state["partitions"][key] = {"input": str(p), "input_sha256": in_sha, "audit": a,
                                        "outputs": {n: sha256_file(odir / n) for n in names}}
            write_json(state_p, state)                    # checkpoint after every partition (atomic)
            stats["processed"] += 1
            stats["audit"][key] = a
            log.info("processed %s: %s", key, {k: v for k, v in a.items() if not k.startswith("excluded_semantics")})
    for key in sorted(set(state["partitions"]) - current):
        src = key.split("/")[0]
        for n in state["partitions"][key]["outputs"]:
            (work / src / n).unlink(missing_ok=True)
        del state["partitions"][key]
        stats["removed_stale"] += 1
    write_json(state_p, state)
    return stats


# ------------------------------------------------------------------------------------------------- build
def run_build(root: Path, cfg: dict, *, pdirs: dict | None = None, out_root: Path | None = None,
              audit_dir: Path | None = None, work: Path | None = None, mode: str = "real",
              readiness: dict | None = None, fail_after: int | None = None, log=None) -> dict:
    """mode: 'real' (gates already passed), 'offline' (synthetic), 'exploratory_snapshot'."""
    log = log or logging.getLogger("m8")
    P = cfg["paths"]
    pdirs = pdirs or {s: root / P[s]["partitions_dir"] for s in SOURCES}
    out_root = out_root or root / P["out_root"]
    audit_dir = audit_dir or root / P["audit_dir"]
    work = work or root / P["work_dir"]
    synthetic = mode == "offline"
    for d in (out_root, audit_dir, work):
        d.mkdir(parents=True, exist_ok=True)
    resolver = DistrictResolver(load_csv(root / P["india_wris_crosswalk"]), load_csv(root / P["lgd_districts"]))
    pstats = _process_partitions(root, cfg, pdirs, work, resolver, log, fail_after=fail_after)

    # ---- series and spatial assignment
    gw_series, gw_load = gwf.load_station_days(work / "groundwater")
    rain_series, rain_load = rf.load_station_days(work / "rainfall")
    et_series, et_load = etf.load_district_days(work / "evapotranspiration")
    idx = load_indexes(root, cfg)
    assignments = []
    for src, sub in (("groundwater", "groundwater"), ("rainfall", "rainfall")):
        reg = gwf.load_station_registry(work / sub)
        for sk in sorted(reg):
            assignments.append(assign_station(reg[sk], idx, resolver, cfg, src))
    gw_blk, gw_dst = unit_stations([a for a in assignments if a["source"] == "groundwater"])
    rn_blk, rn_dst = unit_stations([a for a in assignments if a["source"] == "rainfall"])
    ctx = FeatureContext(cfg, gw_series, rain_series, et_series, gw_blk, gw_dst, rn_blk, rn_dst)

    # ---- labels
    labels, lstats = load_label_rows(root, cfg)
    cands = merge_agreeing_series([x for x in labels if x["decision"] == "CANDIDATE"])
    et_ok = etf.et_semantics(cfg)["numeric_allowed"]
    e = cfg["eligibility"]
    ds = {"strict_unit_level": [], "gwl_rainfall_variant": [], "exploratory_partial": []}
    exclusions, temporal_rows, env_rows = [], [], []
    feat_tables = {"gwl": {}, "rain": {}, "et": {}}
    for x in cands:
        cut = cutoff_for(int(x["assessment_year"]), cfg)
        hist = history(cut, cfg)
        has_geom = (x.get("official_unit_id_type") == "LGD_BLOCK" and x.get("geometry_source") == "BM_BLOCK_2017"
                    and bool(x.get("official_unit_id")) and x.get("overall_status") in e["exploratory_geography_statuses"])
        block = x["official_unit_id"] if has_geom else None
        dist = (x.get("official_district_id_lgd") or None) \
            if x.get("verified_parent_status") in e["district_context_parent_statuses"] else None
        fs = ctx.row(block, dist, cut.cutoff, True)
        fx = ctx.row(block, dist, cut.cutoff, False)
        ev = evaluate(x, hist, fs, fx, cfg, et_ok, has_geom)
        strict_status = ("SYNTHETIC_OFFLINE_VALIDATION" if synthetic else
                         "EXPLORATORY_SNAPSHOT_NOT_FINAL" if mode == "exploratory_snapshot" else
                         "FINAL_CUTOFF_APPROVED" if cut.approved else "EXPERIMENTAL_CUTOFF_NOT_APPROVED")
        expl_status = "SYNTHETIC_OFFLINE_VALIDATION" if synthetic else "EXPLORATORY_NOT_FINAL"
        base = base_record(x, hist, has_geom, strict_status)
        if not ev["A"]:
            ds["strict_unit_level"].append({**base, **fs, "limitations": ""})
        if not ev["D"]:
            ds["gwl_rainfall_variant"].append({**base, **{k: v for k, v in fs.items()
                                                          if not k.startswith("ctx_district_et_")}, "limitations": ""})
        if not ev["C"]:
            ds["exploratory_partial"].append({**base, **fx, "dataset_status": expl_status,
                                              "limitations": ";".join(sorted(set(ev["limitations"])))})
        for name, key in (("strict_unit_level", "A"), ("gwl_rainfall_variant", "D"), ("exploratory_partial", "C")):
            if ev[key] and not (name == "strict_unit_level" and not et_ok):
                exclusions.append(exclusion_record(x, ev[key], name))
        temporal_rows.append({"row_id": base["row_id"], "state": x["state"], "assessment_year": x["assessment_year"],
                              **hist, "gwl_refused_after_cutoff": fx.get("gwl_refused_after_cutoff", 0)
                              + fx.get("gwl_telemetric_refused_after_cutoff", 0)
                              + fx.get("ctx_district_gwl_refused_after_cutoff", 0)
                              + fx.get("ctx_district_gwl_telemetric_refused_after_cutoff", 0),
                              "rain_refused_after_cutoff": fx.get("rain_refused_after_cutoff", 0)
                              + fx.get("ctx_district_rain_refused_after_cutoff", 0),
                              "et_refused_after_cutoff": fx.get("ctx_district_et_refused_after_cutoff", 0)})
        for scope, f in (("STRICT_VERIFIED_SEMANTICS", fs), ("INCLUDING_PROVISIONAL", fx)):
            env_rows.append({"row_id": base["row_id"], "geographic_unit_id": x["geographic_unit_id"],
                             "lgd_district_code": base["lgd_district_code"], "assessment_year": base["assessment_year"],
                             "feature_cutoff_date": hist["feature_cutoff_date"], "semantics_scope": scope, **f})
            for lvl, ent, pre in (("UNIT", block, ""), ("DISTRICT", dist, "ctx_district_")):
                if ent is None:
                    continue
                for tab, fp in (("gwl", "gwl"), ("rain", "rain"), ("et", "et")):
                    if tab == "et" and lvl == "UNIT":
                        continue
                    k = (lvl, ent, x["assessment_year"], scope)
                    cols = {c[len(pre):]: v for c, v in f.items() if c.startswith(pre + fp + "_")} if pre else \
                        {c: v for c, v in f.items() if c.startswith(fp + "_")}
                    feat_tables[tab][k] = {"entity_level": lvl, "entity_id": ent, "assessment_year": int(x["assessment_year"]),
                                           "feature_cutoff_date": hist["feature_cutoff_date"], "semantics_scope": scope, **cols}
    for x in labels:
        if x["decision"] == "SALINE_EXCLUDED" or x["decision"] == "EXCLUDED":
            exclusions.append(exclusion_record(x, x["decision_reasons"], "ALL"))

    # ---- write feature tables
    meta_common = {"pipeline_version": PIPELINE_VERSION, "config_version": cfg.get("config_version"),
                   "synthetic": synthetic, "mode": mode}
    written = {}
    for tab, sub, name in (("gwl", "groundwater", "gwl_features"), ("rain", "rainfall", "rainfall_features"),
                           ("et", "evapotranspiration", "et_features")):
        rows = [feat_tables[tab][k] for k in sorted(feat_tables[tab], key=lambda k: tuple(map(str, k)))]
        if rows:
            cols = list(dict.fromkeys(c for r in rows for c in r))
            written[name] = str(write_table(out_root / sub / f"{name}.parquet", rows, cols,
                                            {**meta_common, "table": name, "rows": len(rows)}))
    if env_rows:
        cols = list(dict.fromkeys(c for r in env_rows for c in r))
        written["environmental_features"] = str(write_table(out_root / "combined" / "environmental_features.parquet",
                                                            env_rows, cols, {**meta_common, "table": "environmental_features"}))

    # ---- datasets
    not_written = {"district_level_if_supported": "no independent official district-level target exists (M6 "
                                                  "extracted no district tables); a district target is never built "
                                                  "by aggregating unit labels"}
    quality, splits, roles_all = [], {}, {}
    for name, rows in ds.items():
        if name == "strict_unit_level" and not et_ok:
            not_written[name] = "ET unit / physical quantity unverified: numeric ET features are not allowed, so " \
                                "the dataset that requires ET is not built (see gwl_rainfall_variant)"
            continue
        if not rows:
            not_written[name] = "no label row met the eligibility rules (see excluded_training_records.csv)"
            continue
        rows, cols, roles = assemble(rows, cfg["labels"]["never_predictors"])
        rows.sort(key=lambda r: r["row_id"])
        meta = {**meta_common, "dataset": name, "rows": len(rows), "column_roles": roles,
                "target_classes": cfg["labels"]["target_classes"],
                "dataset_status": sorted({r["dataset_status"] for r in rows}),
                "cutoff_user_approved": bool(cfg["temporal"].get("cutoff_user_approved")),
                "class_counts": dict(Counter(r["target_class"] for r in rows))}
        written[name] = str(write_table(out_root / "training" / f"{name}.parquet", rows, cols, meta))
        roles_all[name] = roles
        quality += feature_quality(name, rows, roles)
        splits[name] = split_manifest(name, rows, cfg)
    write_csv(audit_dir / "saline_exclusion_records.csv",
              [{k: x.get(k) for k in ("label_record_id", "state", "assessment_year", "district_as_published",
                                      "assessment_unit_name", "unit_series", "official_category", "overall_status")}
               for x in labels if x["decision"] == "SALINE_EXCLUDED"])

    # ---- audits
    write_csv(audit_dir / "excluded_training_records.csv", exclusions)
    write_csv(audit_dir / "feature_quality_report.csv", quality)
    write_csv(audit_dir / "temporal_alignment_report.csv", temporal_rows)
    write_csv(audit_dir / "spatial_mapping_report.csv", assignments)
    write_json(audit_dir / "training_split_manifest.json", {"synthetic": synthetic, "datasets": splits})
    cov = defaultdict(Counter)
    for x in labels:
        cov[(x["state"], x["assessment_year"])]["label_rows"] += 1
        cov[(x["state"], x["assessment_year"])][f"decision_{x['decision']}"] += 1
    for name, rows in ds.items():
        for r in rows:
            cov[(r["state"], str(r["assessment_year"]))][f"eligible_{name}"] += 1
    keys = sorted({k for c in cov.values() for k in c})
    write_csv(audit_dir / "dataset_coverage.csv",
              [{"state": s, "assessment_year": y, **{k: c.get(k, 0) for k in keys}} for (s, y), c in sorted(cov.items())],
              ["state", "assessment_year"] + keys)
    write_csv(audit_dir / "label_decisions.csv",
              [{k: x.get(k) for k in ("label_record_id", "mapping_record_id", "state", "assessment_year",
                                      "district_as_published", "assessment_unit_name", "assessment_unit_id",
                                      "geographic_unit_id", "unit_series", "official_category", "overall_status",
                                      "decision")} | {"decision_reasons": ";".join(x["decision_reasons"]),
                                                      "conflict_with": x.get("conflict_with", "")} for x in labels])
    tn = tamil_nadu_report(labels, ds, audit_dir)
    inman = input_manifest(root, cfg, pdirs, hash_files=True)
    inman.update({"pipeline_version": PIPELINE_VERSION, "mode": mode, "synthetic": synthetic,
                  "config_sha256": None, "collector_checkpoints_opened": False})
    write_json(audit_dir / "input_manifest.json", inman)
    spatial_counts = {src: dict(Counter(f"{a['block_status'] or a['coord_status']}" for a in assignments
                                        if a["source"] == src)) for src in ("groundwater", "rainfall")}
    summary = {
        "milestone": "M8", "pipeline_version": PIPELINE_VERSION, "mode": mode, "synthetic": synthetic,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": final_status(readiness or {}, written, mode),
        "readiness_blockers": (readiness or {}).get("blockers", []),
        "partitions": {k: v for k, v in pstats.items() if k != "audit"},
        "partition_audit": pstats["audit"],
        "series_load": {"groundwater": gw_load, "rainfall": rain_load, "evapotranspiration": et_load},
        "spatial_assignment": spatial_counts, "repaired_block_polygons_used": idx["repaired_blocks_used"],
        "labels": lstats, "candidate_rows_after_series_merge": len(cands),
        "datasets_written": written, "datasets_not_written": not_written,
        "dataset_rows": {k: len(v) for k, v in ds.items() if k in written},
        "et_numeric_features": "ALLOWED" if et_ok else "EXCLUDED_UNIT_OR_QUANTITY_UNVERIFIED",
        "cutoff_user_approved": bool(cfg["temporal"].get("cutoff_user_approved")),
        "measurement_semantics_status": {
            "groundwater": {f"{g['mode_dataset']}/{g['datatype_code']}": g["status"] for g in cfg["measurement_semantics"]["groundwater"]},
            "rainfall": {g["datatype_code"]: g["status"] for g in cfg["measurement_semantics"]["rainfall"]}},
        "tamil_nadu": tn, "model_trained": False, "scores_computed": False,
    }
    write_json(audit_dir / "m8_final_summary.json", summary)
    summary["outputs"] = output_checksums(root, [out_root / d for d in ("groundwater", "rainfall",
                                                                        "evapotranspiration", "combined", "training")]
                                          + [audit_dir])
    write_json(audit_dir / "m8_final_summary.json", summary)
    return summary


def tamil_nadu_report(labels: list[dict], ds: dict, audit_dir: Path) -> dict:
    tn = [x for x in labels if x["state"] == "Tamil Nadu"]
    in_ds = {name: {r["label_record_id"] for r in rows if r["state"] == "Tamil Nadu"} for name, rows in ds.items()}
    rows = Counter()
    for x in tn:
        k = (x.get("assessment_year"), x.get("unit_series") or "", x.get("official_unit_id_type") or "NO_OFFICIAL_ID",
             x.get("overall_status"), x["decision"],
             "C" if x["label_record_id"] in in_ds["exploratory_partial"] else "",
             "D" if x["label_record_id"] in in_ds["gwl_rainfall_variant"] else "")
        rows[k] += 1
    out = [{"assessment_year": k[0], "unit_series": k[1], "unit_id_type": k[2], "geography_status": k[3],
            "label_decision": k[4], "in_exploratory": k[5] == "C", "in_gwl_rainfall_variant": k[6] == "D", "records": n}
           for k, n in sorted(rows.items(), key=lambda kv: tuple(map(str, kv[0])))]
    write_csv(audit_dir / "tamil_nadu_readiness_and_limitations.csv", out)
    no_geom = sum(1 for x in tn if not x.get("geometry_source"))
    text = (
        "# Tamil Nadu: M8 readiness and limitations\n\n"
        f"- Label records: {len(tn)}; without any official unit polygon: {no_geom}.\n"
        "- Tamil Nadu state GWRA reports assess firkas. No official firka boundary layer was obtained in M7, and none "
        "is invented here: firka rows have no unit-level environmental features.\n"
        "- A firka row with a verified parent district enters only the exploratory dataset, with district-context "
        "features (`ctx_district_*`) and the limitation NO_UNIT_GEOMETRY_DISTRICT_CONTEXT_ONLY. District values are "
        "never copied into unit-level columns and no district label is derived from firka labels.\n"
        "- TRICHY NORTH / TRICHY-NORTH and TRICHY SOUTH / TRICHY-SOUTH keep distinct assessment_unit_ids; their "
        "identity is UNRESOLVED_CONFLATED in M7, so they are excluded until official evidence separates them.\n"
        "- National-list TN blocks with certified LGD block geometry follow the normal block rules.\n"
        "- Resolution path: official firka boundaries (TNGIS / Revenue Department) with a certified firka-code "
        "crosswalk would allow unit-level features.\n\nCounts by year / series / status: "
        "tamil_nadu_readiness_and_limitations.csv\n")
    (audit_dir / "tamil_nadu_readiness_and_limitations.md").write_text(text, encoding="utf-8")
    return {"label_records": len(tn), "without_unit_polygon": no_geom,
            "in_exploratory": len(in_ds["exploratory_partial"]), "in_gwl_rainfall_variant": len(in_ds["gwl_rainfall_variant"])}


def reset_offline_tree(path: Path) -> None:
    """Remove a previous synthetic offline tree (only ever the _offline_validation_SYNTHETIC folder)."""
    if path.exists():
        if "_offline_validation_SYNTHETIC" not in path.as_posix():
            raise ValueError(f"refusing to delete {path}")
        shutil.rmtree(path)
