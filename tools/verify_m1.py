"""Verify the M1 (Existing Code and Data Reuse) deliverables. Read-only, offline, stdlib only.

Usage (from E:\\classification):
    .venv\\Scripts\\python.exe tools\\verify_m1.py            # schema, separation, paths, sampled checksums, legacy snapshot
    .venv\\Scripts\\python.exe tools\\verify_m1.py --full     # re-hash every catalogued legacy file
    .venv\\Scripts\\python.exe tools\\verify_m1.py --json

Exit codes: 0 PASS, 1 FAIL, 2 BLOCKED (deliverables missing, nothing to verify).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.m1_audit.common import (OUTPUT_DIR, WORK_DIR, iter_files, legacy_roots, load_config, read_csv,  # noqa: E402
                                   sha256_file, tree_digest)
from tools.m1_audit.reports import (CHECK_STATUSES, COMPONENT_CLASSES, COVERAGE_FILE, DECISIONS, DELIVERABLES,  # noqa: E402
                                    GAP_CLASSES, MANIFEST_FILE, OBSERVATION_LEVELS)

REPORT = ROOT / "docs" / "milestone_reports" / "M1_existing_assets_audit.md"
HANDOFF = ROOT / "docs" / "handoffs" / "M1_implementation_report.md"
ENUMS = {
    "reuse_decision": DECISIONS, "classification": COMPONENT_CLASSES, "gap_class": GAP_CLASSES,
    "observation_level": OBSERVATION_LEVELS,
}
SAMPLE_SIZE = 60
SINGLE_FILE_REHASH_LIMIT = 600 * 1024 * 1024


class Results:
    def __init__(self):
        self.items = []

    def add(self, ok: bool, name: str, detail: str = "", blocked: bool = False):
        self.items.append({"check": name, "status": "BLOCKED" if blocked else ("PASS" if ok else "FAIL"), "detail": detail})

    @property
    def verdict(self) -> str:
        st = {i["status"] for i in self.items}
        return "FAIL" if "FAIL" in st else "BLOCKED" if "BLOCKED" in st else "PASS"


def load_rows(name: str) -> tuple[list[str], list[dict]]:
    with open(OUTPUT_DIR / name, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


# ----------------------------------------------------------------------------- checks (pure functions, unit-tested)
def schema_errors(name: str, header: list[str], rows: list[dict]) -> list[str]:
    errs = []
    if header != DELIVERABLES[name]:
        errs.append(f"{name}: header {header} != schema {DELIVERABLES[name]}")
    for col, allowed in ENUMS.items():
        if col in header:
            bad = sorted({r[col] for r in rows if r[col] not in allowed})
            if bad:
                errs.append(f"{name}: {col} has values outside {allowed}: {bad}")
    if name == "checkpoint_and_archive_audit.csv":
        bad = sorted({r["status"] for r in rows if r["status"] not in CHECK_STATUSES})
        if bad:
            errs.append(f"{name}: status values outside {CHECK_STATUSES}: {bad}")
    return errs


def manifest_errors(dataset: str, rows: list[dict]) -> list[str]:
    errs = []
    for r in rows:
        if r["dataset"] != dataset:
            errs.append(f"{r['asset_id']}: dataset {r['dataset']!r} in the {dataset} manifest")
        for col in ("reuse_decision", "justification", "verification_status", "source_path", "data_source"):
            if not r[col].strip():
                errs.append(f"{r['asset_id']}: empty {col}")
        if r["verification_status"] != "NOT FOUND" and not r["sha256"]:
            errs.append(f"{r['asset_id']}: no checksum")
    ids = [r["asset_id"] for r in rows]
    if len(ids) != len(set(ids)):
        errs.append(f"{dataset}: duplicate asset ids")
    return errs


def separation_errors(cfg: dict, manifests: dict, coverages: dict) -> list[str]:
    """Each coverage table may only hold RAW observations of its own dataset and target variable."""
    errs = []
    assets = {a["id"]: a for a in cfg["assets"]}
    ds_of = {}
    for ds, rows in manifests.items():
        for r in rows:
            ds_of[r["asset_id"]] = ds
    for ds, rows in coverages.items():
        for r in rows:
            aid = r["asset_id"]
            base = assets.get(aid) or assets.get(aid.split("-")[0])
            if ds_of.get(aid) != ds:
                errs.append(f"{ds} coverage row from asset {aid} of dataset {ds_of.get(aid)}")
            if r["observation_level"] != "RAW_OBSERVATIONS":
                errs.append(f"{ds} coverage row from {aid} with observation_level {r['observation_level']}")
            if base is not None and not base.get("equivalent_to_dataset", True):
                errs.append(f"{ds} coverage includes {aid}, which is not the dataset's variable")
    return errs


def snapshot_diff(before: list[dict], now: list[dict]) -> dict:
    b = {(r["root_id"], r["relpath"]): (str(r["size"]), str(r["mtime_ns"])) for r in before}
    n = {(r["root_id"], r["relpath"]): (str(r["size"]), str(r["mtime_ns"])) for r in now}
    return {"added": sorted(set(n) - set(b)), "removed": sorted(set(b) - set(n)),
            "modified": sorted(k for k in set(b) & set(n) if b[k] != n[k])}


def take_snapshot(cfg) -> tuple[list[dict], list[str]]:
    rows, missing = [], []
    for rid, root in legacy_roots(cfg).items():
        if not root.exists():
            missing.append(rid)
            continue
        for p in iter_files(root):
            st = p.stat()
            rows.append({"root_id": rid, "relpath": p.relative_to(root).as_posix(), "size": st.st_size,
                         "mtime_ns": st.st_mtime_ns})
    return rows, missing


# ----------------------------------------------------------------------------- runner
def run(full: bool = False) -> Results:
    r = Results()
    missing = [n for n in DELIVERABLES if not (OUTPUT_DIR / n).exists()]
    if missing:
        r.add(False, "deliverable CSVs present", f"missing: {missing}", blocked=True)
        return r
    r.add(True, "deliverable CSVs present", f"{len(DELIVERABLES)} files in data/audit/m1")
    for doc in (REPORT, HANDOFF):
        r.add(doc.exists(), f"document present: {doc.relative_to(ROOT).as_posix()}")
    cfg = load_config()
    tables = {n: load_rows(n) for n in DELIVERABLES}
    errs = []
    for n, (h, rows) in tables.items():
        errs += schema_errors(n, h, rows)
    r.add(not errs, "deliverable schemas and allowed values", "; ".join(errs[:10]))
    manifests = {ds: tables[f][1] for ds, f in MANIFEST_FILE.items()}
    errs = [e for ds, rows in manifests.items() for e in manifest_errors(ds, rows)]
    r.add(not errs, "manifests: one dataset each, decision/justification/checksum present", "; ".join(errs[:10]))
    coverages = {ds: tables[f][1] for ds, f in COVERAGE_FILE.items()}
    errs = separation_errors(cfg, manifests, coverages)
    r.add(not errs, "separation of datasets and of raw vs derived observations", "; ".join(errs[:10]))
    # GEC labels must never appear in environmental coverage
    gec_ids = {row["asset_id"] for row in manifests["gec_labels"]}
    leak = [row["asset_id"] for rows in coverages.values() for row in rows if row["asset_id"] in gec_ids]
    r.add(not leak, "GEC label assets kept out of environmental coverage", f"{leak[:5]}")

    # legacy roots that no longer exist (Level 7A): reported once, clearly, and their files are skipped below
    # instead of crashing. CLSMODEL is the Recycle Bin copy of E:\classification model ($RKM3CNG), which vanished
    # on 2026-12-11 (about 09:25-10:09 IST) from outside the project. How M1 should refer to it is an operator decision.
    roots = legacy_roots(cfg)
    gone = {rid: p for rid, p in roots.items() if not p.exists()}
    def under_gone(path) -> bool:
        norm = os.path.normcase(os.path.normpath(str(path)))
        return any(norm == os.path.normcase(os.path.normpath(str(g))) or
                   norm.startswith(os.path.normcase(os.path.normpath(str(g))) + os.sep) for g in gone.values())
    gone_files = sum(1 for rows in manifests.values() for row in rows
                     if row["verification_status"] != "NOT FOUND" and under_gone(row["source_path"]))
    r.add(not gone, "every legacy root still exists",
          "; ".join(f"{rid} missing: {p} ({gone_files} manifest assets cannot be re-verified; vanished outside the "
                    "project; operator decision how M1 refers to it)" for rid, p in gone.items()))
    bad_paths = []
    for ds, rows in manifests.items():
        for row in rows:
            if row["verification_status"] == "NOT FOUND" or under_gone(row["source_path"]):
                continue
            if not Path(row["source_path"]).exists():
                bad_paths.append(row["source_path"])
    r.add(not bad_paths, "every manifest source path is accessible",
          f"inaccessible: {bad_paths[:5]} (if the Recycle Bin was emptied, CLSMODEL evidence is gone)")

    # checksum reproducibility
    sums = read_csv(WORK_DIR / "legacy_file_checksums.csv")
    sums_map = {(s["root_id"], s["relpath"]): s for s in sums}
    mism = []
    checked = 0
    for ds, rows in manifests.items():
        for row in rows:
            if row["checksum_kind"] != "sha256 of file" or row["verification_status"] == "NOT FOUND":
                continue
            p = Path(row["source_path"])
            if under_gone(p):
                continue                                   # reported by "every legacy root still exists"
            if full or p.stat().st_size <= SINGLE_FILE_REHASH_LIMIT:
                checked += 1
                if sha256_file(p) != row["sha256"]:
                    mism.append(row["asset_id"])
    # tree digests recomputed from per-file checksums
    for ds, rows in manifests.items():
        for row in rows:
            if not row["checksum_kind"].startswith("sha256 of sorted"):
                continue
            rid = row["source_root_id"]
            if rid in gone:
                continue
            base = str(roots[rid]).replace("\\", "/")
            asset = next((a for a in cfg["assets"] if a["id"] == row["asset_id"]), None)
            if asset is None:
                continue
            files = sorted(f for f in (roots[rid] / asset["path"]).glob(asset.get("pattern", "*")) if f.is_file())
            entries = [(f.relative_to(roots[rid]).as_posix(), sums_map.get((rid, f.relative_to(roots[rid]).as_posix()), {}).get("sha256", "?"))
                       for f in files]
            checked += 1
            if tree_digest(entries) != row["sha256"]:
                mism.append(row["asset_id"] + " (tree)")
    population = sums if full else random.Random(20261202).sample(sums, min(SAMPLE_SIZE, len(sums)))
    for s in population:
        if s["root_id"] in gone:
            continue
        p = roots[s["root_id"]] / s["relpath"]
        if p.exists():
            checked += 1
            if sha256_file(p) != s["sha256"]:
                mism.append(f"{s['root_id']}:{s['relpath']}")
    r.add(not mism, "checksums reproduce", f"checked={checked}{' (full)' if full else ' (sampled)'} mismatches={mism[:5]}")

    # legacy roots unchanged since the audit snapshot
    before = [row for row in read_csv(WORK_DIR / "legacy_snapshot_before.csv") if row["root_id"] not in gone]
    now, missing_roots = take_snapshot(cfg)
    diff = snapshot_diff(before, now)
    changed = {k: len(v) for k, v in diff.items()}
    missing_roots = [m for m in missing_roots if m not in gone]   # vanished roots are reported once, above
    r.add(not any(changed.values()) and not missing_roots, "legacy roots unchanged since the M1 snapshot",
          f"{changed} missing_roots={missing_roots} examples={[x for v in diff.values() for x in v][:5]}")

    # no new environmental data, checkpoints or models in this project
    from tools import verify_m0 as v0
    unexpected = v0.find_unexpected_data_files(ROOT)
    r.add(not unexpected, "no downloaded data, checkpoints or model artifacts in the project", f"{unexpected[:5]}")

    # milestone status
    pcfg = json.loads((ROOT / "config" / "project.json").read_text(encoding="utf-8"))
    status = {m["id"]: m["status"] for m in pcfg["milestones"]}
    md = v0.parse_milestones_md((ROOT / "MILESTONES.md").read_text(encoding="utf-8"))
    ok = status.get("M1") in ("IN PROGRESS", "REVIEW PENDING", "COMPLETED") and md.get("M1", ("", ""))[1] == status.get("M1")
    if status.get("M1") == "COMPLETED":
        ok = ok and (ROOT / "docs/milestone_reports/M1_verification_report.md").exists()
    # milestones after the current one must not have started (ADR-0003); M1 checks stay as before
    current = v0.milestone_index(pcfg.get("current_milestone"))
    later = [m for m, s in status.items() if int(m[1:]) > max(current, 1) and s != "NOT STARTED"]
    # ADR-0018: collection_status must match the collection milestones (it was NOT STARTED only until M3 began)
    want_collection = v0.expected_collection_status(pcfg["milestones"])
    want_training = v0.expected_training_status(pcfg["milestones"])        # ADR-0018 amendment (Level 7A)
    r.add(ok and not later and pcfg.get("collection_status") == want_collection
          and pcfg.get("training_status") == want_training,
          "milestone register consistent (M1 status, nothing after the current milestone started, "
          "collection_status matches M3-M5, training_status matches M9-M12)",
          f"M1={status.get('M1')} current={pcfg.get('current_milestone')} later_started={later} "
          f"collection_status={pcfg.get('collection_status')} (expected {want_collection}) "
          f"training_status={pcfg.get('training_status')} (expected {want_training})")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = run(args.full)
    if args.json:
        print(json.dumps({"result": res.verdict, "checks": res.items}, indent=2))
    else:
        for i in res.items:
            print(f"[{i['status']}] {i['check']}" + (f" -- {i['detail']}" if i["detail"] and i["status"] != "PASS" else ""))
            if i["status"] == "PASS" and i["detail"]:
                print(f"         {i['detail']}")
        print(f"RESULT: {res.verdict}")
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[res.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
