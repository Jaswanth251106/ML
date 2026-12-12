"""Processing, verification, coverage, India-WRIS comparison and report writing for the NWDP pipeline.

Processing has its own checkpoint (``nwdp_processing.sqlite``) and lock, so it can run while downloads continue;
it reads the download checkpoint read-only and re-hashes every raw file before using it.
"""
from __future__ import annotations

import csv
import json
import logging
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from . import checkpoint as ck
from . import coverage as cov
from . import download as dlm
from . import normalize as nz
from . import reconcile as rc
from .geo import Districts, StatePolygons
from .settings import CODE_VERSION, Settings

log = logging.getLogger("nwdp.pipeline")


def today_ist() -> date:
    from datetime import timedelta
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()


def rel(cfg: Settings, p) -> str:
    try:
        return Path(p).resolve().relative_to(cfg.root.resolve()).as_posix()
    except ValueError:
        return str(p)


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or (list(rows[0].keys()) if rows else ["empty"])
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


def latest_complete(bulk: ck.NwdpCheckpoint) -> list:
    return bulk.rows(
        "SELECT d.*, r.dataset_kind, r.package_name, r.package_title, r.resource_name, r.unit, r.mode, r.frequency, "
        "r.observation_type, r.aggregation, r.pilot_state, r.state_hint, r.priority, r.url, r.size_declared "
        "FROM downloads d JOIN resources r USING(resource_id) WHERE d.state='COMPLETE' AND d.download_id = "
        "(SELECT MAX(download_id) FROM downloads x WHERE x.resource_id=d.resource_id AND x.state='COMPLETE') "
        "ORDER BY r.priority, d.final_size")


def processed_partitions(cfg: Settings, kind: str, pilot_only: bool = False) -> list[Path]:
    """Partition files of the latest processed version of each resource (no double counting of versions)."""
    pc_path = cfg.p("processing_checkpoint")
    if not pc_path.exists():
        return []
    out = []
    with ck.NwdpCheckpoint(pc_path, readonly=True) as pc:
        for r in pc.rows("SELECT * FROM processing WHERE state='NORMALIZED'"):
            f = json.loads(r["findings_json"] or "{}")
            if f.get("dataset_kind") != kind:
                continue
            if f.get("superseded"):
                continue
            for p in json.loads(r["partitions_json"] or "[]"):
                out.append(cfg.root / p["path"])
    return [p for p in out if p.is_file()]


# ------------------------------------------------------------------------------------------- process
def process(cfg: Settings, a) -> dict:
    bulk = ck.NwdpCheckpoint(cfg.p("checkpoint"), readonly=True)
    out = {"processed": 0, "skipped_unchanged": 0, "failed": 0, "unsupported_schema": 0, "no_data_rows": 0, "files": []}
    try:
        todo = [r for r in latest_complete(bulk) if r["dataset_kind"] in a.datasets
                and (not a.states or r["pilot_state"] in a.states or r["state_hint"] in a.states
                     or r["observation_type"] == "RAINFALL_DISTRICT_IMD")
                and (not a.priority or r["priority"] in a.priority)
                and (not a.resource_ids or r["resource_id"] in a.resource_ids)]
    finally:
        bulk.close()
    gw_start_raw = getattr(a, "gw_start", None)
    gw_start_date = date.fromisoformat(gw_start_raw) if gw_start_raw else None
    with ck.NwdpCheckpoint(cfg.p("processing_checkpoint")) as pc:
        for r in todo:
            prev = pc.con.execute("SELECT * FROM processing WHERE download_id=?", (r["download_id"],)).fetchone()
            reprocess_pre = bool(gw_start_date and r["dataset_kind"] == "groundwater"
                                 and (prev["rows_before_target"] or 0) > 0) if prev else False
            if prev and prev["sha256"] == r["sha256"] and prev["code_version"] == CODE_VERSION \
                    and prev["state"] in ("NORMALIZED", "UNSUPPORTED_SCHEMA", "NO_DATA_ROWS") \
                    and not reprocess_pre:
                out["skipped_unchanged"] += 1
                continue
            raw = cfg.root / r["raw_rel"]
            ram = dlm.free_ram_mib()
            if ram is not None and ram < int(cfg.dl["min_free_ram_mib"]):
                out["stopped"] = f"free memory {ram} MiB below {cfg.dl['min_free_ram_mib']} MiB"
                break
            sha, md5, n = dlm.hash_file(raw)
            base = {"download_id": r["download_id"], "sha256": r["sha256"], "code_version": CODE_VERSION,
                    "updated_utc": ck.utc_now()}
            if sha != r["sha256"]:
                with pc.tx() as c:
                    c.execute("INSERT OR REPLACE INTO processing (download_id, sha256, state, error, code_version, "
                              "updated_utc) VALUES (?,?,?,?,?,?)",
                              (r["download_id"], r["sha256"], "RAW_INTEGRITY_FAILED",
                               f"raw file sha256 {sha} != recorded {r['sha256']}", CODE_VERSION, ck.utc_now()))
                out["failed"] += 1
                continue
            print(f"process {r['dataset_kind']} {r['resource_name']} ({n / 1e6:,.1f} MB)", flush=True)
            t_start = gw_start_date if (gw_start_date and r["dataset_kind"] == "groundwater") else cfg.target_start
            try:
                res = nz.normalize_file(raw, dict(r), r["sha256"], cfg.p("processed_dir"), t_start,
                                        today_ist(), cfg.raw["processing"]["csv_encodings"],
                                        int(cfg.raw["processing"]["max_future_days"]))
            except Exception as e:                                   # recorded, the run continues
                log.exception("processing failed for %s", r["resource_id"])
                with pc.tx() as c:
                    c.execute("INSERT OR REPLACE INTO processing (download_id, sha256, state, error, code_version, "
                              "updated_utc) VALUES (?,?,?,?,?,?)",
                              (r["download_id"], r["sha256"], "FAILED", f"{type(e).__name__}: {e}"[:2000],
                               CODE_VERSION, ck.utc_now()))
                out["failed"] += 1
                continue
            parts = [{**p, "path": rel(cfg, p["path"])} for p in res.get("partitions", [])]
            findings = {k: v for k, v in res.items() if k not in ("partitions",)}
            findings.update(dataset_kind=r["dataset_kind"], resource_id=r["resource_id"],
                            package_name=r["package_name"])
            if res.get("quarantine_path"):
                findings["quarantine_path"] = rel(cfg, res["quarantine_path"])
            with pc.tx() as c:
                c.execute(
                    "INSERT OR REPLACE INTO processing (download_id, sha256, state, schema_family, encoding, "
                    "rows_total, rows_before_target, rows_normalized, rows_quarantined, rows_exact_duplicate, "
                    "rows_conflicting_duplicate, first_date, last_date, partitions_json, findings_json, error, "
                    "code_version, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["download_id"], r["sha256"], res["state"], res["schema_family"], res["encoding"],
                     res.get("rows_total"), res.get("rows_before_target"), res.get("rows_normalized"),
                     res.get("rows_quarantined"), res.get("rows_exact_duplicate"),
                     res.get("rows_conflicting_duplicate"), res.get("first_date"), res.get("last_date"),
                     json.dumps(parts), json.dumps(findings, ensure_ascii=False, default=str), None, CODE_VERSION,
                     ck.utc_now()))
                # an older processed version of the same resource no longer counts
                c.execute("UPDATE processing SET findings_json=json_set(COALESCE(findings_json,'{}'),'$.superseded',1) "
                          "WHERE download_id IN (SELECT download_id FROM processing WHERE download_id<>? AND "
                          "json_extract(findings_json,'$.resource_id')=?)", (r["download_id"], r["resource_id"]))
            out[{"NORMALIZED": "processed", "NO_DATA_ROWS": "no_data_rows"}.get(res["state"], "unsupported_schema")] += 1
            out["files"].append({"resource": r["resource_name"], "state": res["state"],
                                 "rows_normalized": res.get("rows_normalized"),
                                 "rows_quarantined": res.get("rows_quarantined")})
    return out


# ------------------------------------------------------------------------------------------- verify
def verify(cfg: Settings) -> dict:
    out = {"files_checked": 0, "ok": 0, "problems": [], "integrity": Counter(), "partial_files": [],
           "processed_outputs_missing": 0}
    with ck.NwdpCheckpoint(cfg.p("checkpoint"), readonly=True) as bulk:
        for d in bulk.rows("SELECT * FROM downloads WHERE state='COMPLETE'"):
            out["files_checked"] += 1
            p = cfg.root / d["raw_rel"]
            side = p.with_name(p.name + ".meta.json")
            probs = []
            if not p.is_file():
                probs.append("raw file missing")
            else:
                sha, md5, n = dlm.hash_file(p)
                if sha != d["sha256"]:
                    probs.append("sha256 differs from the checkpoint")
                if n != d["final_size"]:
                    probs.append("size differs from the checkpoint")
                if d["md5_declared"] and md5 != d["md5_declared"] \
                        and d["integrity"] != "PUBLISHER_MD5_MISMATCH_REPRODUCIBLE":
                    probs.append("publisher MD5 mismatch")
                if os.access(p, os.W_OK):
                    probs.append("raw file is writable (expected read-only)")
                if not side.is_file():
                    probs.append("sidecar missing")
                elif json.loads(side.read_text(encoding="utf-8")).get("sha256") != d["sha256"]:
                    probs.append("sidecar sha256 differs")
            out["integrity"][d["integrity"]] += 1
            if probs:
                out["problems"].append({"resource_id": d["resource_id"], "file": d["raw_rel"], "problems": probs})
            else:
                out["ok"] += 1
    pdir = cfg.p("raw_dir") / "_partial"
    if pdir.is_dir():
        out["partial_files"] = [{"file": f.name, "bytes": f.stat().st_size} for f in pdir.glob("*.part")]
    if cfg.p("processing_checkpoint").exists():
        with ck.NwdpCheckpoint(cfg.p("processing_checkpoint"), readonly=True) as pc:
            for r in pc.rows("SELECT partitions_json FROM processing WHERE state='NORMALIZED'"):
                for p in json.loads(r["partitions_json"] or "[]"):
                    if not (cfg.root / p["path"]).is_file():
                        out["processed_outputs_missing"] += 1
    out["integrity"] = dict(out["integrity"])
    out["result"] = "PASS" if not out["problems"] and not out["processed_outputs_missing"] else "FAIL"
    return out


# ------------------------------------------------------------------------------------------- coverage
def run_coverage(cfg: Settings) -> dict:
    polys = StatePolygons(cfg.p("state_boundaries"))
    dists = Districts(cfg.p("lgd_districts"),
                      cfg.p("lgd_districts").with_name("india_wris_district_crosswalk.csv"))
    audit = cfg.p("audit_dir")
    out = {}
    for kind in ("groundwater", "rainfall"):
        parts = processed_partitions(cfg, kind)
        res = cov.coverage(kind, parts, cfg.target_start, today_ist(), polys, dists)
        write_csv(audit / f"nationwide_{kind}_coverage.csv", res["rows"])
        write_csv(audit / f"{kind}_coverage_by_state_year.csv", res["years"])
        write_csv(audit / f"{kind}_state_presence.csv", res["states"])
        write_csv(audit / f"{kind}_coordinate_label_mismatches.csv", res["coordinate_mismatches"],
                  ["state_label", "agency", "station_id", "district_label", "latitude", "longitude",
                   "located_in_pilot_state"])
        dirs = sorted({p.parent for p in parts})
        dups = cov.cross_resource_duplicates(dirs, set(parts))
        write_csv(audit / f"{kind}_cross_resource_duplicates.csv", dups,
                  ["partition", "resource_a", "resource_b", "identical_records"])
        out[kind] = {"partition_files": len(parts), "state_labels": len(res["rows"]),
                     "rows": sum(r["rows"] for r in res["rows"]),
                     "states_with_observations": sum(s["status"] == "OBSERVATIONS_PRESENT" for s in res["states"]),
                     "coordinate_label_mismatches": len(res["coordinate_mismatches"]),
                     "unresolved_state_labels": res["unresolved_state_labels"],
                     "cross_resource_duplicate_pairs": len(dups),
                     "cross_resource_identical_records": sum(d["identical_records"] for d in dups)}
    write_json(audit / "coverage_summary.json", {"generated_utc": ck.utc_now(), **out})
    return out


# ------------------------------------------------------------------------------------------- compare
def run_compare(cfg: Settings, states: list[str]) -> dict:
    dists = Districts(cfg.p("lgd_districts"),
                      cfg.p("lgd_districts").with_name("india_wris_district_crosswalk.csv"))
    audit = cfg.p("audit_dir")
    snap = today_ist()
    status = rc.wris_status_snapshot(cfg.root, cfg.p("log_dir") / "wris_snapshots")
    out = {"snapshot_utc": ck.utc_now(), "india_wris_window_status": status, "states": {}}
    gaps_all = {}
    for kind in ("groundwater", "rainfall"):
        parts = processed_partitions(cfg, kind)
        idx = rc.wris_index(cfg.root, kind, states)
        rows = []
        for st in states:
            by_year = defaultdict(list)
            for p in parts:
                lbl = p.parent.parent.name.split("=", 1)[1].replace("_", " ")
                if cov.canonical_state(lbl) == st:
                    by_year[int(p.parent.name.split("=", 1)[1])].append(p)
            print(f"compare {kind} {st}: {len(idx.get(st, []))} India-WRIS pages, "
                  f"{sum(len(v) for v in by_year.values())} NWDP partition files", flush=True)
            res = rc.compare_state(kind, st, idx.get(st, []), by_year, dists, cfg.target_start, snap)
            rows.extend(res["rows"])
            gaps_all.setdefault(kind, {})[st] = res["gaps"]
            out["states"].setdefault(st, {})[kind] = {k: v for k, v in res.items() if k not in ("rows", "gaps")}
        write_csv(audit / f"four_state_{kind}_comparison.csv", rows,
                  list(rows[0].keys()) if rows else ["dataset", "state"])
        out.setdefault("totals", {})[kind] = {
            k: sum(int(r[k]) for r in rows) for k in ("nwdp_station_days", "wris_station_days", "both_station_days",
                                                      "nwdp_only_station_days", "wris_only_station_days",
                                                      "same_timestamp_same_value", "same_timestamp_different_value",
                                                      "same_timestamp_opposite_sign")}
    out["gaps"] = gaps_all
    out["source_selection"] = source_selection(cfg, audit, states, out)
    write_json(audit / "source_gap_analysis.json", out)
    return {k: v for k, v in out.items() if k not in ("gaps", "source_selection")}


def source_selection(cfg: Settings, audit: Path, states: list[str], cmp: dict) -> list[dict]:
    """Per state, district and mode: a recommendation for the operator (never applied automatically)."""
    recs = []
    for kind in ("groundwater", "rainfall"):
        p = audit / f"four_state_{kind}_comparison.csv"
        if not p.is_file():
            continue
        with open(p, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                wsd, nsd = int(r["wris_station_days"]), int(r["nwdp_station_days"])
                wonly = int(r["wris_only_station_days"])
                months_exp = int(r["months_expected"])
                nm = int(r["months_nwdp"])
                if nsd == 0 and wsd == 0:
                    pref, why, keep = "NONE", "no observations in either source so far", "YES"
                elif wsd == 0:
                    pref = "NWDP"
                    why = "only NWDP has observations so far (India-WRIS collection for this unit may be pending)"
                    keep = "YES (until its collection shows whether India-WRIS adds anything)"
                elif nsd == 0:
                    pref, why, keep = "INDIA-WRIS", "NWDP has no station observations here", "YES"
                elif wonly / max(wsd, 1) <= 0.05 and nm >= 0.8 * months_exp:
                    pref = "NWDP"
                    why = (f"{100 * (1 - wonly / wsd):.1f}% of India-WRIS station-days are also in NWDP; "
                           f"NWDP covers {nm}/{months_exp} months")
                    keep = "CANDIDATE FOR NARROWING (operator decision after review)"
                else:
                    pref = "BOTH (complementary)"
                    why = (f"{wonly} of {wsd} India-WRIS station-days are not in NWDP; NWDP covers "
                           f"{nm}/{months_exp} months")
                    keep = "YES"
                recs.append({"dataset": kind, "state": r["state"], "district": r["district"],
                             "lgd_district_code": r["lgd_district_code"], "mode": r["mode"],
                             "nwdp_station_days": nsd, "wris_station_days": wsd, "wris_only_station_days": wonly,
                             "preferred_source": pref, "reason": why, "india_wris_collector_still_needed": keep,
                             "sufficient_for_assessment_unit_features": "NOT DETERMINED (M7/M8 decide; district "
                                                                       "coverage is not assessment-unit coverage)"})
    write_csv(audit / "four_state_source_selection.csv", recs, list(recs[0].keys()) if recs else ["dataset"])
    return recs


# ------------------------------------------------------------------------------------------- reports
def reports(cfg: Settings) -> dict:
    audit = cfg.p("audit_dir")
    with ck.NwdpCheckpoint(cfg.p("checkpoint"), readonly=True) as bulk:
        res = bulk.rows("SELECT * FROM resources ORDER BY dataset_kind, package_name, resource_name")
        inv = []
        for r in res:
            pkg = json.loads(r["package_json"])
            ex = {e["key"].strip(): e["value"] for e in pkg.get("extras", [])}
            inv.append({"dataset_kind": r["dataset_kind"], "package_name": r["package_name"],
                        "dataset_title": r["package_title"], "publisher": r["organization"],
                        "author": pkg.get("author"), "resource_id": r["resource_id"],
                        "resource_name": r["resource_name"], "source_url": f"{cfg.raw['source']['portal']}/dataset/"
                        f"{r['package_name']}", "download_url": r["url"], "category": ex.get("Dataset Type"),
                        "observation_type": r["observation_type"], "aggregation": r["aggregation"],
                        "state_coverage_metadata": r["state_hint"] or "", "district_coverage": "established from data "
                        "(see coverage files)", "historical_period_metadata": f"{r['period_start'] or ''}-"
                        f"{r['period_end'] or ''}", "temporal_resolution": r["frequency"],
                        "spatial_resolution": "district aggregate" if (r["aggregation"] or "").startswith("DISTRICT")
                        else "station", "mode": r["mode"], "format": r["format"],
                        "size_bytes": r["size_declared"], "unit": r["unit"], "update_frequency": ex.get("Frequency"),
                        "license": pkg.get("license_title"), "access": ex.get("Data Access Control"),
                        "dataset_version": ex.get("Data Versioning") or ex.get("Version"),
                        "dataset_code": ex.get("Dataset Code"), "last_modified": r["last_modified_declared"],
                        "md5_declared": r["md5_declared"], "selected_for_aquaviz": "YES" if r["selected"] else "NO",
                        "priority": r["priority"], "reason": r["selection_reason"]})
        write_csv(audit / "dataset_inventory.csv", inv)
        man = []
        for d in bulk.rows("SELECT d.*, r.dataset_kind, r.resource_name, r.url FROM downloads d JOIN resources r "
                           "USING(resource_id) ORDER BY d.download_id"):
            man.append({"download_id": d["download_id"], "dataset_kind": d["dataset_kind"],
                        "resource_id": d["resource_id"], "resource_name": d["resource_name"], "url": d["url"],
                        "version_key": d["version_key"], "state": d["state"], "attempts": d["attempts"],
                        "bytes_transferred": d["bytes_transferred"], "expected_size": d["expected_size"],
                        "final_size": d["final_size"], "sha256": d["sha256"], "md5": d["md5"],
                        "md5_declared": d["md5_declared"], "integrity": d["integrity"],
                        "http_etag": d["http_etag"], "http_last_modified": d["http_last_modified"],
                        "retrieved_utc": d["retrieved_utc"], "raw_file": d["raw_rel"], "error": d["error"],
                        "retry_eligible": d["retry_eligible"]})
        write_csv(audit / "download_manifest.csv", man)
        snap = bulk.con.execute("SELECT * FROM catalogue_snapshots ORDER BY snapshot_id DESC LIMIT 1").fetchone()
        sel = bulk.rows("SELECT dataset_kind, COUNT(*) n, SUM(size_declared) b FROM resources WHERE selected=1 "
                        "GROUP BY 1")
    proc = defaultdict(Counter)
    if cfg.p("processing_checkpoint").exists():
        with ck.NwdpCheckpoint(cfg.p("processing_checkpoint"), readonly=True) as pc:
            for r in pc.rows("SELECT * FROM processing"):
                f = json.loads(r["findings_json"] or "{}")
                k = f.get("dataset_kind", "unknown")
                if f.get("superseded"):
                    continue
                proc[k][r["state"]] += 1
                for c in ("rows_total", "rows_before_target", "rows_normalized", "rows_quarantined",
                          "rows_exact_duplicate", "rows_conflicting_duplicate"):
                    proc[k][c] += r[c] or 0
    downloads = Counter((m["dataset_kind"], m["state"]) for m in man)
    bytes_done = defaultdict(int)
    for m in man:
        if m["state"] == "COMPLETE":
            bytes_done[m["dataset_kind"]] += m["final_size"] or 0
    summary = {
        "generated_utc": ck.utc_now(), "code_version": CODE_VERSION, "config_sha256": cfg.sha256,
        "catalogue": dict(snap) if snap else None,
        "selected": {r["dataset_kind"]: {"files": r["n"], "declared_bytes": r["b"]} for r in sel},
        "downloads": {f"{k}:{s}": n for (k, s), n in sorted(downloads.items())},
        "downloaded_bytes": dict(bytes_done), "processing": {k: dict(v) for k, v in proc.items()},
        "verification": verify(cfg)["result"],
        "notes": ["Coverage figures are in nationwide_*_coverage.csv and come from observations, not titles.",
                  "Rows before the target start are counted (rows_before_target) and stay only in raw files.",
                  "India-WRIS comparison is a snapshot of collections still in progress (see source_gap_analysis)."]}
    write_json(audit / "bulk_collection_summary.json", summary)
    return {"inventory_rows": len(inv), "manifest_rows": len(man), "summary": summary}


def dispatch(name: str, cfg: Settings, a, emit, logp) -> int:
    if name == "process":
        out = process(cfg, a)
    elif name == "verify":
        out = verify(cfg)
    elif name == "coverage":
        out = run_coverage(cfg)
    elif name == "compare_india_wris":
        out = run_compare(cfg, a.states or cfg.pilot_states)
    else:
        out = reports(cfg)
    out = {**out, "log": str(logp)} if isinstance(out, dict) else out
    emit(out)
    if name == "verify":
        return 0 if out["result"] == "PASS" else 1
    return 0 if not (isinstance(out, dict) and (out.get("failed") or out.get("stopped"))) else 3
