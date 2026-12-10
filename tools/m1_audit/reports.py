"""Builds the twelve M1 deliverable CSVs from the cached audit evidence in data/audit/m1/work.

The column lists below are the single schema definition used by both the builder and
tools/verify_m1.py.
"""
from __future__ import annotations

import datetime as dt
import calendar
import json
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from .common import OUTPUT_DIR, WORK_DIR, legacy_roots, norm_name, read_csv, tree_digest, write_csv, write_json

DATASETS = ("groundwater", "rainfall", "evapotranspiration", "gec_labels")
ENV_DATASETS = ("groundwater", "rainfall", "evapotranspiration")
DECISIONS = ("REFERENCED IN PLACE", "IMPORTED LATER", "USED FOR VALIDATION ONLY", "RETAINED AS HISTORICAL REFERENCE",
             "EXCLUDED WITH REASON", "MANUALLY REVIEWED")
COMPONENT_CLASSES = ("REUSABLE AS IS", "REUSABLE WITH MODIFICATION", "NOT REUSABLE", "NOT VERIFIED")
GAP_CLASSES = ("NOT COLLECTED LOCALLY", "LOCALLY PARTIAL", "SOURCE UNVERIFIED", "VERIFIED SOURCE EMPTY", "UNKNOWN")
OBSERVATION_LEVELS = ("RAW_OBSERVATIONS", "DERIVED_OBSERVATIONS", "DERIVED_SUMMARY", "NOT_OBSERVATIONS")
CHECK_STATUSES = ("VERIFIED", "MISMATCH", "NOT VERIFIED", "INFO")

MANIFEST_COLUMNS = [
    "asset_id", "dataset", "content_class", "observation_level", "source_root_id", "location_status", "source_path",
    "format", "file_count", "size_bytes", "sha256", "checksum_kind", "data_source", "provider_agency",
    "measured_variable", "acquisition_modes", "record_count", "records_since_2020", "finite_values_since_2020",
    "earliest_date", "latest_date", "states", "district_count", "station_count", "units",
    "reuse_decision", "proposed_use", "quality_limitations", "justification", "verification_status"]
COVERAGE_COLUMNS = ["asset_id", "dataset", "observation_level", "state", "district", "year", "acquisition_mode",
                    "records", "finite_records", "stations", "distinct_days", "coverage_basis"]
DELIVERABLES = {
    "existing_project_inventory.csv": ["root_id", "location_status", "original_path", "path", "depth", "file_count",
                                       "size_bytes", "latest_modified_utc", "catalogued_assets", "notes"],
    "groundwater_source_manifest.csv": MANIFEST_COLUMNS,
    "rainfall_source_manifest.csv": MANIFEST_COLUMNS,
    "evapotranspiration_source_manifest.csv": MANIFEST_COLUMNS,
    "gec_label_source_manifest.csv": MANIFEST_COLUMNS,
    "groundwater_legacy_coverage.csv": COVERAGE_COLUMNS,
    "rainfall_legacy_coverage.csv": COVERAGE_COLUMNS,
    "et_legacy_coverage.csv": COVERAGE_COLUMNS,
    "collector_component_reuse_matrix.csv": ["component_id", "collector", "source_root_id", "file", "file_sha256",
                                             "component", "function", "classification", "reasoning", "m2_action"],
    "checkpoint_and_archive_audit.csv": ["item_id", "asset_id", "path", "check", "claimed", "observed", "status", "evidence"],
    "cross_project_overlap_audit.csv": ["comparison_id", "source_a", "source_b", "comparison_type", "scope",
                                        "key_definition", "a_count", "b_count", "common", "a_only", "b_only",
                                        "conflicts", "identity_ambiguity", "details", "conclusion"],
    "missing_national_coverage_assessment.csv": ["dataset", "granularity", "state", "district", "agency",
                                                 "period_start", "period_end", "local_assets", "local_records_since_2020",
                                                 "local_districts_since_2020", "registry_districts", "gap_class",
                                                 "evidence", "notes"],
}
MANIFEST_FILE = {"groundwater": "groundwater_source_manifest.csv", "rainfall": "rainfall_source_manifest.csv",
                 "evapotranspiration": "evapotranspiration_source_manifest.csv", "gec_labels": "gec_label_source_manifest.csv"}
COVERAGE_FILE = {"groundwater": "groundwater_legacy_coverage.csv", "rainfall": "rainfall_legacy_coverage.csv",
                 "evapotranspiration": "et_legacy_coverage.csv"}
COVERAGE_BASIS = "observations present in the local file(s); NOT evidence that the source request was complete"


def _load_work():
    profiles = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (WORK_DIR / "profiles").glob("*.json")}
    checks = json.loads((WORK_DIR / "checkpoint_audit.json").read_text(encoding="utf-8"))
    overlaps = json.loads((WORK_DIR / "overlap_results.json").read_text(encoding="utf-8"))
    sums = {(r["root_id"], r["relpath"]): r for r in read_csv(WORK_DIR / "legacy_file_checksums.csv")}
    return profiles, checks, overlaps, sums


def _fmt(files):
    exts = Counter("".join(PurePosixPath(f.name).suffixes[-2:]).lower() or "(none)" for f in files)
    return ";".join(f"{e}x{n}" if n > 1 else e for e, n in exts.most_common())


def _limitations(p: dict) -> list[str]:
    out = []
    if not p or "error" in p:
        return out
    ex = p.get("extras", {})
    if p.get("exact_duplicate_rows"):
        out.append(f"{p['exact_duplicate_rows']:,} exact duplicate rows")
    if p.get("duplicate_key_rows"):
        out.append(f"{p['duplicate_key_rows']:,} repeated (station, time, type, mode) keys, "
                   f"{p.get('conflicting_duplicate_key_rows', 0):,} with conflicting values")
    if p.get("dedup_group_reentries"):
        out.append(f"duplicate detection is per contiguous station block; {p['dedup_group_reentries']:,} station "
                   f"blocks re-appear, so cross-block duplicates are NOT counted")
    if p.get("records_outside_requested_window"):
        out.append(f"{p['records_outside_requested_window']:,} records outside the requested window {p.get('requested_window')}")
    cs = p.get("coordinate_status", {})
    bad = {k: v for k, v in cs.items() if k != "ok" and v}
    if bad and p.get("station_identity_kind", {}).get("district") is None:
        out.append("coordinates " + ", ".join(f"{k}={v:,}" for k, v in bad.items()))
    if p.get("stations_with_conflicting_coordinates"):
        out.append(f"{p['stations_with_conflicting_coordinates']} stations with conflicting coordinates")
    nf = {k: v for k, v in (p.get("nonfinite_values") or {}).items() if v}
    if nf:
        out.append("non-finite values " + ", ".join(f"{k}={v:,}" for k, v in nf.items()))
    if p.get("unparsed_dates"):
        out.append(f"{p['unparsed_dates']:,} unparseable timestamps")
    ps = ex.get("page_stats") or {}
    if ps.get("repeated_identical_pages"):
        out.append(f"{ps['repeated_identical_pages']} archived pages identical to an earlier page of the same district/window")
    if ex.get("rows_with_wrong_width"):
        out.append(f"{ex['rows_with_wrong_width']} malformed CSV rows skipped")
    kinds = p.get("station_identity_kind") or {}
    if "name_and_district_lgd" in kinds:
        out.append("no station codes: station identity is name + district LGD code")
    signs = p.get("value_sign_by_mode") or {}
    modes = defaultdict(dict)
    for k, v in signs.items():
        m, s = k.rsplit(":", 1)
        modes[m][s] = v
    mixed = [m for m, s in modes.items() if s.get("neg") and s.get("pos") and min(s["neg"], s["pos"]) / (s["neg"] + s["pos"]) > 0.005]
    if mixed and kinds.get("district") is None:
        out.append("mixed value signs within mode(s) " + ", ".join(
            f"{m} (neg {modes[m].get('neg', 0):,} / pos {modes[m].get('pos', 0):,})" for m in mixed))
    return out


def _verification(asset, p, files) -> str:
    if not files:
        return "NOT FOUND"
    if asset["profiler"] == "none":
        return "CHECKSUM ONLY (content not profiled)"
    if not p:
        return "NOT VERIFIED (profile missing)"
    if "error" in p:
        return f"NOT VERIFIED (profiler error: {p['error'][:120]})"
    if asset["profiler"] == "token_count":
        return "CHECKSUM + KEY COUNT (derived file not parsed)"
    if asset["profiler"] in ("nasa_params", "json_keys", "gz_rowcount"):
        return "CHECKSUM + STRUCTURE"
    return "RECOUNTED FROM SOURCE FILES"


def build_manifests(cfg, assets, asset_files, profiles, sums):
    roots = legacy_roots(cfg)
    root_meta = {r["id"]: r for r in cfg["roots"]}
    rows = defaultdict(list)
    for a in assets:
        files = asset_files(cfg, a)
        root = roots[a["root"]]
        entries = []
        size = 0
        for f in files:
            rel = f.relative_to(root).as_posix()
            s = sums.get((a["root"], rel))
            entries.append((rel, s["sha256"] if s else "NOT HASHED"))
            size += int(s["size"]) if s else f.stat().st_size
        if len(entries) == 1:
            sha, kind = entries[0][1], "sha256 of file"
        elif entries:
            sha, kind = tree_digest(entries), "sha256 of sorted 'relpath<TAB>sha256' lines (tree digest)"
        else:
            sha, kind = "", "not found"
        p = profiles.get(a["id"], {})
        label_like = "rows" in p and "records_total" not in p
        record_count = p.get("records_total", p.get("rows", p.get("data_rows", p.get("station_code_tokens", ""))))
        limits = _limitations(p)
        if label_like:
            if p.get("duplicate_year_district_unit_rows"):
                limits.append(f"{p['duplicate_year_district_unit_rows']} duplicate (year, district, unit-name) rows")
            limits.append("assessment years " + ", ".join(f"{k or '(blank)'}={v}" for k, v in sorted(p.get("assessment_years", {}).items())))
        if a["profiler"] in ("nasa_params",):
            limits.append("parameters: " + ", ".join(p.get("parameters", [])))
        if a["profiler"] in ("json_keys",):
            limits.append("variables: " + ", ".join(p.get("variables", [])))
        states = p.get("states") or {}
        rows[a["dataset"]].append({
            "asset_id": a["id"], "dataset": a["dataset"], "content_class": a["content_class"],
            "observation_level": a["observation_level"], "source_root_id": a["root"],
            "location_status": root_meta[a["root"]]["location_status"],
            "source_path": str(root / a["path"]).replace("\\", "/"), "format": _fmt(files), "file_count": len(files),
            "size_bytes": size, "sha256": sha, "checksum_kind": kind, "data_source": a["data_source"],
            "provider_agency": a["provider_agency"], "measured_variable": a["measured_variable"],
            "acquisition_modes": ";".join(f"{k}={v}" for k, v in (p.get("acquisition_modes") or {}).items()),
            "record_count": record_count, "records_since_2020": p.get("records_since_2020", ""),
            "finite_values_since_2020": p.get("finite_values_since_2020", ""),
            "earliest_date": p.get("earliest_date", ""), "latest_date": p.get("latest_date", ""),
            "states": ";".join(f"{k}={v}" for k, v in states.items()) if states else "",
            "district_count": p.get("district_count", ""), "station_count": p.get("station_count", p.get("unit_count", "")),
            "units": a.get("units") or ";".join(k for k in (p.get("units") or {}) if k),
            "reuse_decision": a["decision"], "proposed_use": a["proposed_use"],
            "quality_limitations": " | ".join(limits), "justification": a["justification"],
            "verification_status": _verification(a, p, files)})
    return rows


def build_coverage(assets, profiles):
    out = defaultdict(list)
    for a in assets:
        # Coverage is only for raw observations of the dataset's own variable: no derived
        # exports, no external products, no pan evaporation in the ET table.
        if (a["dataset"] not in ENV_DATASETS or a["observation_level"] != "RAW_OBSERVATIONS"
                or not a.get("equivalent_to_dataset", True)):
            continue
        for r in profiles.get(a["id"], {}).get("coverage", []):
            out[a["dataset"]].append({**r, "dataset": a["dataset"], "observation_level": a["observation_level"],
                                      "coverage_basis": COVERAGE_BASIS})
    return out


def build_inventory(cfg, assets):
    roots = legacy_roots(cfg)
    meta = {r["id"]: r for r in cfg["roots"]}
    snap = read_csv(WORK_DIR / "legacy_snapshot_before.csv")
    agg = defaultdict(lambda: [0, 0, 0])
    for r in snap:
        parts = r["relpath"].split("/")
        for depth in range(0, min(3, len(parts))):
            key = (r["root_id"], "/".join(parts[:depth]))
            a = agg[key]
            a[0] += 1
            a[1] += int(r["size"])
            a[2] = max(a[2], int(r["mtime_ns"]))
    asset_paths = [(a["root"], a["path"], a["id"]) for a in assets]
    rows = []
    for (rid, rel), (n, size, mt) in sorted(agg.items()):
        depth = 0 if rel == "" else rel.count("/") + 1
        inside = sorted({aid for r_, p, aid in asset_paths if r_ == rid and (rel == "" or p == rel or p.startswith(rel + "/"))})
        rows.append({"root_id": rid, "location_status": meta[rid]["location_status"],
                     "original_path": meta[rid]["original_path"] + ("/" + rel if rel else ""),
                     "path": (str(roots[rid]).replace("\\", "/") + ("/" + rel if rel else "")), "depth": depth,
                     "file_count": n, "size_bytes": size,
                     "latest_modified_utc": dt.datetime.fromtimestamp(mt / 1e9, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "catalogued_assets": ";".join(inside if len(inside) <= 12 else inside[:12] + [f"...(+{len(inside) - 12})"]),
                     "notes": meta[rid]["description"] if rel == "" else ""})
    for r in cfg["roots"]:
        if not roots[r["id"]].exists():
            rows.append({"root_id": r["id"], "location_status": "NOT ACCESSIBLE", "original_path": r["original_path"],
                         "path": r["path"], "depth": 0, "file_count": 0, "size_bytes": 0, "latest_modified_utc": "",
                         "catalogued_assets": "", "notes": "root not found at audit time"})
    return rows


def build_components(cfg, sums):
    comp = json.loads((Path(__file__).resolve().parents[2] / "config" / "m1_collector_components.json").read_text(encoding="utf-8"))
    rows = []
    for c in comp["components"]:
        first = c["file"].split(";")[0].split(" (")[0].strip()
        s = sums.get((c["root"], first))
        rows.append({"component_id": c["id"], "collector": c["collector"], "source_root_id": c["root"], "file": c["file"],
                     "file_sha256": s["sha256"] if s else "(multiple files or pattern)", "component": c["component"],
                     "function": c["function"], "classification": c["classification"], "reasoning": c["reasoning"],
                     "m2_action": c["m2_action"]})
    return rows


def build_checkpoint_rows(checks, assets, profiles):
    rows = list(checks["checks"])
    for a in assets:
        if a["content_class"] != "RAW_API_RESPONSE_ARCHIVE":
            continue
        p = profiles.get(a["id"])
        if not p or "error" in p:
            continue
        ps = (p.get("extras") or {}).get("page_stats") or {}
        item = f"AR-{a['id']}"
        rows.append({"item_id": item, "asset_id": a["id"], "path": a["path"], "check": "archived pages / API status codes",
                     "claimed": "", "observed": f"pages={ps.get('pages')} statusCodes={ps.get('api_status_codes')}",
                     "status": "INFO", "evidence": f"messages={ps.get('api_messages')}"})
        rows.append({"item_id": item, "asset_id": a["id"], "path": a["path"], "check": "pages identical to an earlier page of the same district/window",
                     "claimed": 0, "observed": ps.get("repeated_identical_pages"),
                     "status": ("VERIFIED" if not ps.get("repeated_identical_pages")
                                else "INFO" if a["profiler"] == "et_responses" else "MISMATCH"),
                     "evidence": (("one body per request across the whole archive (not one paginated series), so overlapping "
                                   "or retried windows repeat bodies; the checkpoint stores each observation once and the export "
                                   "equals those observations (CK-ET). " if a["profiler"] == "et_responses" and ps.get("repeated_identical_pages") else "")
                                  + "; ".join(ps.get("repeated_page_examples", [])[:5]))})
        if p.get("requested_window"):
            rows.append({"item_id": item, "asset_id": a["id"], "path": a["path"], "check": "records outside the requested window",
                         "claimed": 0, "observed": p.get("records_outside_requested_window"),
                         "status": "VERIFIED" if not p.get("records_outside_requested_window") else "MISMATCH",
                         "evidence": f"requested {p['requested_window']}; observed {p.get('earliest_date')}..{p.get('latest_date')}"})
        per = (p.get("extras") or {}).get("per_district") or {}
        if per:
            gaps = [d for d, v in per.items() if not v.get("page_numbers_contiguous")]
            rows.append({"item_id": item, "asset_id": a["id"], "path": a["path"], "check": "district page files numbered 0..N-1 without gaps",
                         "claimed": len(per), "observed": len(per) - len(gaps), "status": "VERIFIED" if not gaps else "MISMATCH",
                         "evidence": f"gaps in {gaps}" if gaps else ""})
            oow = {d: v["records_outside_requested_window"] for d, v in per.items() if v.get("records_outside_requested_window")}
            if oow:
                rows.append({"item_id": item, "asset_id": a["id"], "path": a["path"],
                             "check": "districts whose pages hold records outside the requested window (mixed runs)",
                             "claimed": 0, "observed": len(oow), "status": "MISMATCH",
                             "evidence": "; ".join(f"{d}={n:,} (pages modified {per[d]['mtime_min']}..{per[d]['mtime_max']})" for d, n in sorted(oow.items()))})
            rows.append({"item_id": item, "asset_id": a["id"], "path": a["path"], "check": "request parameters stored with each page",
                         "claimed": "", "observed": "no", "status": "NOT VERIFIED",
                         "evidence": "page_N.json holds only the response body; the request that produced it is not recorded"})
    return rows


def _ambiguity(r):
    t = r["comparison_type"]
    if "NAME" in t:
        return "HIGH: station identity by normalised name only; equal names are not proven to be the same well/gauge"
    if t in ("OBSERVATION_KEYS",):
        return "LOW: stationCode identity within the same API"
    if t == "LABEL_AGREEMENT":
        return "MEDIUM: assessment units matched by (district, unit name) for one cycle only; used to check transcriptions, never to merge"
    if t == "NOT_COMPARABLE":
        return "n/a"
    return "NONE: byte or row identity"


def build_overlap_rows(overlaps, sums, cfg):
    rows = []
    for r in overlaps:
        res = r["result"]
        rows.append({"comparison_id": r["comparison_id"], "source_a": r["source_a"], "source_b": r["source_b"],
                     "comparison_type": r["comparison_type"], "scope": r["scope"], "key_definition": r["key_definition"],
                     "a_count": res.get("a_unique_keys", res.get("a_rows", res.get("a_rows_keys", ""))),
                     "b_count": res.get("b_unique_keys", res.get("b_rows", res.get("b_rows_keys", ""))),
                     "common": res.get("common_keys", res.get("common_name_keys", "")),
                     "a_only": res.get("a_only_keys", res.get("a_only", "")), "b_only": res.get("b_only_keys", res.get("b_only", "")),
                     "conflicts": res.get("conflicting_values_on_common_keys", res.get("category_disagreements", "")),
                     "identity_ambiguity": _ambiguity(r), "details": json.dumps(res, sort_keys=True, default=str)[:3000],
                     "conclusion": r["conclusion"]})
    # exact duplicate files, aggregated by directory pair
    by_sha = defaultdict(list)
    for (rid, rel), s in sums.items():
        if int(s["size"]) == 0 or "/.git/" in f"/{rel}" or "__pycache__" in rel or rel.endswith((".pyc", ".lock")):
            continue
        by_sha[s["sha256"]].append((rid, rel, int(s["size"])))
    pairs = defaultdict(lambda: [0, 0, []])
    for sha, files in by_sha.items():
        if len(files) < 2:
            continue
        dirs = sorted({f"{rid}:{PurePosixPath(rel).parent}" for rid, rel, _ in files})
        key = tuple(dirs) if len(dirs) > 1 else (dirs[0], dirs[0])
        p = pairs[key]
        p[0] += 1
        p[1] += files[0][2] * (len(files) - 1)
        if len(p[2]) < 4:
            p[2].append(" == ".join(f"{rid}:{rel}" for rid, rel, _ in files))
    for i, (dirs, (n, redundant, ex)) in enumerate(sorted(pairs.items(), key=lambda kv: -kv[1][1]), 1):
        rows.append({"comparison_id": f"OV-FILE-{i:03d}", "source_a": dirs[0], "source_b": " ; ".join(dirs[1:]),
                     "comparison_type": "EXACT_FILE_DUPLICATE", "scope": "all hashed legacy files",
                     "key_definition": "identical SHA-256", "a_count": n, "b_count": n, "common": n, "a_only": "", "b_only": "",
                     "conflicts": 0, "identity_ambiguity": "NONE: byte-identical",
                     "details": json.dumps({"duplicate_groups": n, "redundant_bytes": redundant, "examples": ex}),
                     "conclusion": f"{n} byte-identical file group(s) across these folders ({redundant / 1e6:,.1f} MB redundant)"})
    return rows


def _registry(cfg):
    roots = legacy_roots(cfg)
    p = roots["CLSMODEL"] / "data/audit/groundwater/api/03_state_district_registry.csv"
    if not p.exists():
        return {}, "registry not accessible"
    reg = defaultdict(lambda: {"districts": set(), "status": Counter()})
    for r in read_csv(p):
        reg[r["canonical_state_name"]]["districts"].add(r["canonical_district_name"])
        reg[r["canonical_state_name"]]["status"][r["administrative_status"]] += 1
    return reg, str(p)


def build_missing(cfg, assets, profiles, checks):
    reg, reg_src = _registry(cfg)
    states = sorted(reg)
    rows = []
    summaries = checks.get("summaries", {})
    for ds in ENV_DATASETS:
        raw_assets = [a for a in assets if a["dataset"] == ds and a["observation_level"] == "RAW_OBSERVATIONS"
                      and a["profiler"] not in ("none",) and a.get("equivalent_to_dataset", True)]
        # per-asset counts only: assets overlap or are conversions of each other, so they are never summed
        by_state = defaultdict(lambda: {"assets": set(), "per_asset": Counter(), "districts": set()})
        for a in raw_assets:
            for c in profiles.get(a["id"], {}).get("coverage", []):
                if c["year"] >= "2020" and c["year"] != "UNPARSED":
                    s = by_state[norm_name(c["state"])]
                    s["assets"].add(a["id"])
                    s["per_asset"][a["id"]] += c["records"]
                    s["districts"].add(norm_name(c["district"]))
        for st in states:
            loc = by_state.get(norm_name(st), {"assets": set(), "per_asset": Counter(), "districts": set()})
            largest = max(loc["per_asset"].values(), default=0)
            status = reg[st]["status"]
            not_in_src = ds == "groundwater" and status and all(k.startswith("NOT_IN") for k in status)
            if largest:
                gap = "LOCALLY PARTIAL"
                ev = ("records since 2020 per asset (overlapping; not additive) "
                      + ";".join(f"{k}={v}" for k, v in sorted(loc["per_asset"].items())))
            elif not_in_src:
                gap = "SOURCE UNVERIFIED"
                ev = f"state absent from the GWATERLVL StateList snapshot ({dict(status)}); no raw response archived for that probe"
            else:
                gap = "NOT COLLECTED LOCALLY"
                ev = "no local observations since 2020"
            rows.append({"dataset": ds, "granularity": "state", "state": st, "district": "", "agency": "",
                         "period_start": "2020-01-01", "period_end": "LATEST_AVAILABLE",
                         "local_assets": ";".join(sorted(loc["assets"])), "local_records_since_2020": largest,
                         "local_districts_since_2020": len(loc["districts"]),
                         "registry_districts": len(reg[st]["districts"]) if ds == "groundwater" else "UNKNOWN (no rainfall/ET registry)",
                         "gap_class": gap, "evidence": ev,
                         "notes": ("local_records_since_2020 is the largest single asset, not a total (no unique count across assets "
                                   "is claimed); local_districts_since_2020 counts distinct district name strings, spellings not "
                                   "reconciled; source availability is UNKNOWN unless a source response proves otherwise")})
    # window-level evidence: pilot
    pilot = summaries.get("pilot", {})
    for e in pilot.get("verified_empty_evidence", []):
        pages = e["archived_pages"]
        rows.append({"dataset": "groundwater", "granularity": "district-agency-window", "state": e["state"], "district": e["district"],
                     "agency": e["agency"], "period_start": e["start"], "period_end": e["end"], "local_assets": "GW05;GW06",
                     "local_records_since_2020": 0, "local_districts_since_2020": "", "registry_districts": "",
                     "gap_class": "VERIFIED SOURCE EMPTY",
                     "evidence": f"archived envelope(s) {pages}; checksum verified", "notes":
                     f"{e['logged_attempts']} logged attempt(s); repeat confirmation not individually logged"})
    for c in checks["checks"]:
        if c["item_id"] == "CK-PILOT" and c["check"].startswith("MANUAL_REVIEW"):
            for part in [x for x in c["evidence"].split("; ") if x]:
                head, _, msg = part.partition(": ")
                sda, _, rng = head.rpartition(" ")
                st, di, ag = (sda.split("/") + ["", "", ""])[:3]
                lo, _, hi = rng.partition("..")
                rows.append({"dataset": "groundwater", "granularity": "district-agency-window", "state": st, "district": di,
                             "agency": ag, "period_start": lo, "period_end": hi, "local_assets": "GW06",
                             "local_records_since_2020": 0, "local_districts_since_2020": "", "registry_districts": "",
                             "gap_class": "SOURCE UNVERIFIED", "evidence": f"API application error: {msg}",
                             "notes": "error response, not an empty result; the same district has data under other agency names"})
    # D: whole-window district results with archived empty pages
    for aid, ds, agency in (("GW15", "groundwater", "CGWB"), ("RF07", "rainfall", "CWC")):
        p = profiles.get(aid, {})
        per = (p.get("extras") or {}).get("per_district") or {}
        win = p.get("requested_window") or ["", ""]
        for d, v in sorted(per.items()):
            if v["records"] == 0 and v["pages"] >= 1:
                rows.append({"dataset": ds, "granularity": "district-agency-window", "state": "Tamil Nadu", "district": d,
                             "agency": agency, "period_start": win[0], "period_end": win[1], "local_assets": aid,
                             "local_records_since_2020": 0, "local_districts_since_2020": "", "registry_districts": "",
                             # An empty body is a source response, but the request that produced it is not archived,
                             # so a misspelled district or wrong agency cannot be ruled out: not VERIFIED SOURCE EMPTY.
                             "gap_class": "SOURCE UNVERIFIED",
                             "evidence": f"{v['pages']} archived page file(s) with 0 records (pages modified {v['mtime_min']}); request parameters not archived",
                             "notes": f"one request series under this district spelling and agency {agency} only; the folders hold spelling variants of some districts, so an empty answer may reflect the request, not the source"})
    # D: rainfall failures from the run report
    roots = legacy_roots(cfg)
    rep = roots["D_RF7Y"] / "district_station_report.csv"
    if rep.exists():
        for r in read_csv(rep):
            if r["status"] == "FAILED":
                rows.append({"dataset": "rainfall", "granularity": "district-agency-window", "state": "Tamil Nadu",
                             "district": r["district_requested"], "agency": "CWC", "period_start": "2019-01-01",
                             "period_end": "2026-01-01", "local_assets": "RF07", "local_records_since_2020": r["record_count"],
                             "local_districts_since_2020": "", "registry_districts": "", "gap_class": "LOCALLY PARTIAL",
                             "evidence": f"run report: FAILED after {r['pages_retrieved']} pages; {r['error_message'][:160]}",
                             "notes": "network failure; source completeness unknown"})
    # ET: per Tamil Nadu district partial years and the missing district
    et = summaries.get("et", {})
    days = defaultdict(dict)
    for r in et.get("district_year_days", []):
        days[r["district"]][r["year"]] = r["days_with_value"]
    failed = defaultdict(list)
    for t in et.get("failed_tasks", []):
        failed[t["district"]].append(t)
    unatt = Counter(t["district"] for t in et.get("unattempted_tasks", []))
    et_districts = sorted(set(days) | set(failed) | set(unatt))
    for d in et_districts:
        yrs = days.get(d, {})
        partial = {y: n for y, n in sorted(yrs.items()) if n < (366 if calendar.isleap(int(y)) else 365)}
        if not yrs:
            gap, ev = "SOURCE UNVERIFIED", f"no ET rows; {len(failed.get(d, []))} failed requests (e.g. {(failed.get(d) or [{}])[0].get('error', '')[:90]})"
        else:
            gap, ev = "LOCALLY PARTIAL", f"days with values per year {dict(sorted(yrs.items()))}"
        rows.append({"dataset": "evapotranspiration", "granularity": "district", "state": "Tamil Nadu", "district": d,
                     "agency": "NRSC VIC MODEL", "period_start": "2021-01-01", "period_end": "2025-06-30",
                     "local_assets": "ET01;ET02;ET03", "local_records_since_2020": sum(yrs.values()),
                     "local_districts_since_2020": "", "registry_districts": "",
                     "gap_class": gap, "evidence": ev,
                     "notes": f"failed requests={len(failed.get(d, []))}, unattempted/interrupted={unatt.get(d, 0)}; partial years={partial or 'none'}"})
    return rows, reg_src


def build_all(cfg, legacy, assets, asset_files):
    profiles, checks, overlaps, sums = _load_work()
    out = {}
    manifests = build_manifests(cfg, assets, asset_files, profiles, sums)
    for ds, fname in MANIFEST_FILE.items():
        out[fname] = manifests.get(ds, [])
    coverage = build_coverage(assets, profiles)
    for ds, fname in COVERAGE_FILE.items():
        out[fname] = coverage.get(ds, [])
    out["existing_project_inventory.csv"] = build_inventory(cfg, assets)
    out["collector_component_reuse_matrix.csv"] = build_components(cfg, sums)
    out["checkpoint_and_archive_audit.csv"] = build_checkpoint_rows(checks, assets, profiles)
    out["cross_project_overlap_audit.csv"] = build_overlap_rows(overlaps, sums, cfg)
    missing, reg_src = build_missing(cfg, assets, profiles, checks)
    out["missing_national_coverage_assessment.csv"] = missing
    counts = {}
    for fname, cols in DELIVERABLES.items():
        counts[fname] = write_csv(OUTPUT_DIR / fname, cols, out[fname], legacy)
    write_json(OUTPUT_DIR / "m1_deliverables.schema.json", {
        "description": "Column schema and allowed values of the M1 deliverable CSVs (checked by tools/verify_m1.py)",
        "deliverables": DELIVERABLES, "reuse_decisions": DECISIONS, "component_classifications": COMPONENT_CLASSES,
        "gap_classes": GAP_CLASSES, "observation_levels": OBSERVATION_LEVELS, "check_statuses": CHECK_STATUSES,
        "coverage_basis": COVERAGE_BASIS}, legacy)
    write_json(WORK_DIR / "build_summary.json", {"built_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                                                 "row_counts": counts, "registry_source": reg_src}, legacy)
    print("reports:", counts)
    return counts
