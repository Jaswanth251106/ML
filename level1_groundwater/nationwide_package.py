"""Consolidated phase D authorization package for nationwide groundwater collection (state-wise scopes).

    .venv\\Scripts\\python.exe -B level1_groundwater\\nationwide_package.py draft --end 2026-10-31
    .venv\\Scripts\\python.exe -B level1_groundwater\\nationwide_package.py activate --package <file> \\
        --approval-ref <text> --close M3-D-HIST-0001

``draft`` (OFFLINE, writes only under docs/architecture/m3_planning/nationwide/): one DRAFT record per source
state, a REGISTRY scope 2020-01-01..--end over every district and agency of the state (minus quarantined
agencies), its scope_id computed by the same ``m3_data.build_scope`` the gate uses, and a proposed cap from
the measured phase D cost per window. Nothing is ACTIVE and nothing is sent.

``activate`` is run only after the user has approved exactly that package (its sha256 is checked): it sets
each draft ACTIVE with ``authorized_by`` / ``authorized_date``, re-hashes it with ``m3_gate.record_sha256``,
re-checks every scope_id against the live checkpoint, closes the listed finished authorizations, appends
to config/m3_authorizations.json (backup first, atomic replace) and appends the IDs to the runner queue.
Caps are never changed after approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import sys
from datetime import datetime, timezone, date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level1_groundwater.src import m3_data as dat  # noqa: E402
from level1_groundwater.src import m3_gate as gate  # noqa: E402
from level1_groundwater.src.config import load_config  # noqa: E402

OUT_DIR = ROOT / "docs" / "architecture" / "m3_planning" / "nationwide"
REGISTER = ROOT / "config" / "m3_authorizations.json"
QUEUE = ROOT / "config" / "groundwater_nationwide_queue.json"
QUARANTINED_AGENCIES = ["Gujarat SW GW"]       # handoff §24.D: unstable multi-page ordering
PER_RUN = 200
PREFLIGHT_REF = "PREFLIGHT-M3D-NAT-20261203-01"


def slug(s: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "-", s.upper()).strip("-")


def measured_cost(cp: Path) -> dict:
    """Requests per planned (parent) window over finished phase D windows (read-only)."""
    con = sqlite3.connect(f"file:{cp.as_posix()}?mode=ro", uri=True)
    tags = [r[0] for r in con.execute("SELECT DISTINCT command FROM runs WHERE command LIKE 'm3-D:%'")]
    q = ",".join("?" * len(tags))
    att = con.execute(f"SELECT a.window_id FROM attempts a JOIN runs r ON r.run_id=a.run_id WHERE r.command IN ({q}) "
                      "AND a.kind='data'", tags).fetchall() if tags else []
    parent = {}
    for wid, par in con.execute("SELECT window_id, parent_window_id FROM windows"):
        parent[wid] = par

    def root(w):
        seen = set()
        while parent.get(w) and w not in seen:
            seen.add(w)
            w = parent[w]
        return w
    per_root: dict[str, int] = {}
    for (w,) in att:
        per_root[root(w)] = per_root.get(root(w), 0) + 1
    status = {}
    for wid, st in con.execute("SELECT window_id, status FROM windows"):
        status[wid] = st
    leaves: dict[str, list] = {}
    for wid in parent:
        if status[wid] != "SPLIT":
            leaves.setdefault(root(wid), []).append(status[wid])
    finished = [r for r, ls in leaves.items() if r in per_root and all(
        s in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY", "REVIEW_REQUIRED", "FAILED") for s in ls)]
    req = sum(per_root[r] for r in finished)
    return {"finished_parent_windows": len(finished), "requests": req,
            "requests_per_window": round(req / len(finished), 3) if finished else None,
            "max_requests_one_window": max((per_root[r] for r in finished), default=None)}


def cmd_draft(a) -> int:
    cfg = load_config()
    prof = cfg.profile("collection")
    cp = Path(a.checkpoint) if a.checkpoint else Path(prof.checkpoint_path)
    now = datetime.now(timezone.utc)
    cost = measured_cost(cp)
    mult = a.multiplier
    with sqlite3.connect(f"file:{cp.as_posix()}?mode=ro", uri=True) as con:
        states = [r[0] for r in con.execute("SELECT DISTINCT state_name_source FROM geo_states ORDER BY 1")]
        status = dict(con.execute("SELECT window_id, status FROM windows").fetchall())
    target_rel = Path(prof.checkpoint_path).resolve().relative_to(ROOT.resolve()).as_posix()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pkg_items, total_cap, total_win, total_open = [], 0, 0, 0
    for i, st in enumerate(states, 1):
        spec = {"source": dat.REGISTRY, "start": "2020-01-01", "end": a.end, "states": [st], "district_ids": [],
                "revisit_round": "R00"}
        try:
            sc = dat.build_scope(spec, cfg, cp, prof.raw_dir, now)
            quarantined = sorted({r["agency"] for r in sc["rows"]} & set(QUARANTINED_AGENCIES))
            if quarantined:                       # the exclusion is written only where it applies
                spec["exclude_agencies"] = quarantined
                sc = dat.build_scope(spec, cfg, cp, prof.raw_dir, now)
        except dat.ScopeError as exc:
            pkg_items.append({"state": st, "skipped": str(exc)})
            continue
        done = sum(1 for w in sc["window_ids"] if status.get(w) in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY"))
        open_w = sc["windows"] - done
        cap = max(PER_RUN, int(math.ceil(open_w * mult / 100.0)) * 100)
        aid = f"M3-D-NAT-{i:02d}-{slug(st)}"
        rec = gate.draft_record(aid, "D", target_rel, cap, PER_RUN, ["data"],
                                {"scope_id": sc["scope_id"], "manifest": sc["spec"]})
        pkg_items.append({"authorization_id": aid, "state": st, "windows": sc["windows"], "triples": sc["triples"],
                          "windows_already_finished": done, "windows_open": open_w, "proposed_cap": cap,
                          "per_run_limit": PER_RUN, "scope_id": sc["scope_id"], "date_range": sc["date_range"],
                          "draft_record": rec})
        total_cap += cap
        total_win += sc["windows"]
        total_open += open_w
    rate_s = float(cfg.network["requests_per_second"])
    doc = {"purpose": "DRAFT PACKAGE ONLY - not an authorization. Activation is the user's act "
                      "(nationwide_package.py activate after explicit approval of this file's sha256).",
           "generated_utc": now.isoformat(), "checkpoint": str(cp), "end": a.end,
           "quarantined_agencies": QUARANTINED_AGENCIES, "measured_cost": cost, "cap_multiplier_per_open_window": mult,
           "per_run_limit": PER_RUN, "preflight_reference_proposed": PREFLIGHT_REF,
           "preflight_assumptions": {"bytes_per_response": 1048576, "sidecar_bytes": 4096, "reserve_gib": 5,
                                     "basis": "ASSUMED upper bound per response (measured data page max ~541 KB)"},
           "source_rate": {"config_requests_per_second": rate_s, "observed_seconds_per_request": 2.1},
           "totals": {"authorizations": sum(1 for x in pkg_items if "authorization_id" in x), "windows": total_win,
                      "windows_open": total_open, "combined_cap": total_cap},
           "items": pkg_items}
    out = OUT_DIR / f"M3_phase_D_NAT_package_{a.end}.json"
    if out.exists() and not a.overwrite:
        print(f"REFUSED: {out} exists (use --overwrite for a re-draft before approval)")
        return 3
    out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    sha = hashlib.sha256(out.read_bytes()).hexdigest()
    print(json.dumps({"package": str(out), "sha256": sha, "totals": doc["totals"], "measured_cost": cost,
                      "items": [{k: x.get(k) for k in ("authorization_id", "state", "windows", "triples",
                                                       "windows_open", "proposed_cap", "skipped")}
                                for x in pkg_items]}, indent=1))
    return 0


def cmd_activate(a) -> int:
    pkg_path = Path(a.package).resolve()
    sha = hashlib.sha256(pkg_path.read_bytes()).hexdigest()
    if a.package_sha256 and sha != a.package_sha256:
        print(f"REFUSED: package sha256 {sha} != approved {a.package_sha256}")
        return 3
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    cfg = load_config()
    prof = cfg.profile("collection")
    now = datetime.now(timezone.utc)
    raw = json.loads(REGISTER.read_text(encoding="utf-8"))
    ids = {r["authorization_id"] for r in raw["records"]}
    new = []
    for it in pkg["items"]:
        if "draft_record" not in it:
            continue
        rec = dict(it["draft_record"])
        if rec["authorization_id"] in ids:
            print(f"REFUSED: {rec['authorization_id']} already in the register")
            return 3
        sc = dat.build_scope(rec["scope"]["manifest"], cfg, Path(prof.checkpoint_path), prof.raw_dir, now)
        if sc["scope_id"] != rec["scope"]["scope_id"]:
            print(f"REFUSED: {rec['authorization_id']} scope changed since drafting ({sc['scope_id']})")
            return 3
        rec.update(status=gate.ACTIVE, authorized_by=a.authorized_by, authorized_date=a.authorized_date)
        rec["record_sha256"] = gate.record_sha256(rec)
        probs = gate.validate_record(rec)
        if probs:
            print(f"REFUSED: {rec['authorization_id']}: {probs}")
            return 3
        new.append(rec)
    for r in raw["records"]:
        if r["authorization_id"] in (a.close or []):
            if r["status"] != gate.ACTIVE:
                print(f"REFUSED: {r['authorization_id']} is {r['status']}, not ACTIVE")
                return 3
            r["status"] = gate.CLOSED
            r["record_sha256"] = gate.record_sha256(r)
    backup = ROOT / "logs" / "groundwater_nationwide" / f"register_before_nat_activation_{now.strftime('%Y%m%dT%H%M%S')}.json.log"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REGISTER, backup)
    raw["records"] += new
    tmp = REGISTER.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(raw, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, REGISTER)
    q = json.loads(QUEUE.read_text(encoding="utf-8"))
    have = {e["authorization_id"] for e in q["queue"]}
    q["queue"] += [{"authorization_id": r["authorization_id"], "phase": "D", "preflight_approval": a.preflight_ref}
                   for r in new if r["authorization_id"] not in have]
    q["package"] = {"file": str(pkg_path.relative_to(ROOT)), "sha256": sha, "approval": a.approval_ref}
    tmpq = QUEUE.with_suffix(".json.tmp")
    tmpq.write_text(json.dumps(q, indent=1) + "\n", encoding="utf-8")
    os.replace(tmpq, QUEUE)
    print(json.dumps({"activated": [r["authorization_id"] for r in new], "closed": a.close or [],
                      "combined_cap": sum(r["max_requests"] for r in new), "register_backup": str(backup),
                      "register_sha256": hashlib.sha256(REGISTER.read_bytes()).hexdigest()}, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draft")
    d.add_argument("--end", required=True, help="inclusive end, YYYY-MM-DD (last day of a complete month)")
    d.add_argument("--multiplier", type=float, default=2.5, help="proposed cap = open windows x this, rounded up")
    d.add_argument("--checkpoint", default=None, help="read-only checkpoint to plan against (default: live)")
    d.add_argument("--overwrite", action="store_true")
    s = sub.add_parser("activate")
    s.add_argument("--package", required=True)
    s.add_argument("--package-sha256", required=True)
    s.add_argument("--approval-ref", required=True)
    s.add_argument("--authorized-by", default="AquaViz project owner (user)")
    s.add_argument("--authorized-date", default=date.today().isoformat())
    s.add_argument("--preflight-ref", default=PREFLIGHT_REF)
    s.add_argument("--close", nargs="*", default=[])
    a = ap.parse_args(argv)
    return cmd_draft(a) if a.cmd == "draft" else cmd_activate(a)


if __name__ == "__main__":
    sys.exit(main())
