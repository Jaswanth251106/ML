"""Read-only audits of legacy checkpoint databases and response archives.

Each audit returns (checks, summary). A check row compares a CLAIM made by the legacy
project with what the saved evidence actually shows. SQLite files are opened only via
``SqliteCopy`` (a temporary copy), never in place.
"""
from __future__ import annotations

import gzip
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from .common import SqliteCopy, sha256_file
from .profilers import split_http_body

VERIFIED, MISMATCH, NOT_VERIFIED, INFO = "VERIFIED", "MISMATCH", "NOT VERIFIED", "INFO"


def _check(item, asset, path, check, claimed, observed, status, evidence=""):
    return {"item_id": item, "asset_id": asset, "path": str(path), "check": check,
            "claimed": "" if claimed is None else str(claimed), "observed": "" if observed is None else str(observed),
            "status": status, "evidence": evidence}


def _cmp(claimed, observed):
    return VERIFIED if str(claimed) == str(observed) else MISMATCH


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days + 1


# ============================================================================ pilot (deleted 'classification model')
def audit_pilot(db: Path, base: Path, claims: dict, asset="GW06") -> tuple[list, dict, list]:
    checks, summary = [], {}
    item = "CK-PILOT"
    with SqliteCopy(db) as sc:
        con = sc.con
        checks.append(_check(item, asset, db, "original unchanged by read-only copy", sc.sha_before, sc.sha_after,
                             VERIFIED if sc.unchanged else MISMATCH, f"sidecars present: {sc.sidecars or 'none'}"))
        cols = ("window_id scope state_name district_name agency_name start_date end_date page_size parent_window_id "
                "depth status attempt_count page_count record_count raw_rel_path compressed_sha256 api_status_code "
                "api_message error_detail").split()
        wins = [dict(zip(cols, r)) for r in con.execute(f"select {','.join(cols)} from windows")]
        attempts = Counter(r[0] for r in con.execute("select window_id from request_attempts"))
        attempt_outcomes = Counter(r[0] for r in con.execute("select outcome from request_attempts"))
        meta = dict(con.execute("select key, value from run_metadata").fetchall())
    status = Counter(w["status"] for w in wins)
    scope = Counter(w["scope"] for w in wins)
    summary.update({"windows_total": len(wins), "status_counts": dict(status), "scope_counts": dict(scope),
                    "attempt_outcomes": dict(attempt_outcomes), "run_metadata": meta})
    for st, key in (("COMPLETE", "complete_windows"), ("VERIFIED_EMPTY", "verified_empty_windows"),
                    ("MANUAL_REVIEW", "manual_review_windows")):
        checks.append(_check(item, asset, db, f"windows with status {st}", claims.get(key), status.get(st, 0),
                             _cmp(claims.get(key), status.get(st, 0))))
    rec_complete = sum(w["record_count"] for w in wins if w["status"] == "COMPLETE")
    checks.append(_check(item, asset, db, "sum of record_count over COMPLETE windows", claims.get("records"),
                         rec_complete, _cmp(claims.get("records"), rec_complete)))
    checks.append(_check(item, asset, db, "PENDING (never attempted) windows in the saved plan", "", status.get("PENDING", 0),
                         INFO, "a national plan was registered but only the pilot ran"))
    stale = sum(status.get(s, 0) for s in ("IN_PROGRESS", "RETRY_PENDING", "FAILED", "SCHEMA_REVIEW"))
    checks.append(_check(item, asset, db, "windows left IN_PROGRESS/RETRY_PENDING/FAILED/SCHEMA_REVIEW", 0, stale,
                         _cmp(0, stale)))

    # raw evidence per terminal window
    files_seen = set()
    ok = missing = sha_bad = rec_bad = 0
    examples = []
    empty_evidence = []
    for w in wins:
        if w["status"] not in ("COMPLETE", "VERIFIED_EMPTY"):
            continue
        rel = w["raw_rel_path"]
        if not rel:
            missing += 1
            continue
        p = base / rel
        files_seen.add(p.resolve())
        if not p.exists():
            missing += 1
            examples.append(f"missing {rel}")
            continue
        if sha256_file(p) != w["compressed_sha256"]:
            sha_bad += 1
            examples.append(f"sha mismatch {rel}")
            continue
        n = 0
        pages = []
        with gzip.open(p, "rt", encoding="utf-8") as g:
            for line in g:
                env = json.loads(line)
                body = env.get("response_body") or {}
                data = body.get("data") or []
                n += len(data)
                pages.append((env.get("http_status"), body.get("statusCode"), str(body.get("message"))[:80], len(data)))
        if n != w["record_count"] or len(pages) != w["page_count"]:
            rec_bad += 1
            examples.append(f"count mismatch {rel}: file={n}/{len(pages)} db={w['record_count']}/{w['page_count']}")
            continue
        ok += 1
        if w["status"] == "VERIFIED_EMPTY":
            empty_evidence.append({"window_id": w["window_id"], "state": w["state_name"], "district": w["district_name"],
                                   "agency": w["agency_name"], "start": w["start_date"], "end": w["end_date"],
                                   "logged_attempts": attempts.get(w["window_id"], 0), "archived_pages": pages})
    terminal = status.get("COMPLETE", 0) + status.get("VERIFIED_EMPTY", 0)
    checks.append(_check(item, asset, base, "terminal windows whose raw file exists, matches its SHA-256 and record/page counts",
                         terminal, ok, _cmp(terminal, ok),
                         f"missing={missing} sha_mismatch={sha_bad} count_mismatch={rec_bad} {examples[:5]}"))
    on_disk = {p.resolve() for p in base.rglob("*.jsonl.gz")}
    orphans = len(on_disk - files_seen)
    checks.append(_check(item, asset, base, "raw files not referenced by any terminal window", 0, orphans, _cmp(0, orphans)))
    single = sum(1 for e in empty_evidence if e["logged_attempts"] <= 1)
    checks.append(_check(item, asset, db, "VERIFIED_EMPTY windows backed by an archived empty envelope", claims.get("verified_empty_windows"),
                         len(empty_evidence), _cmp(claims.get("verified_empty_windows"), len(empty_evidence)),
                         f"{single} of them have only one logged attempt; the client's 3 empty re-confirmations are "
                         f"not individually logged, so repeat-confirmation is NOT VERIFIED"))
    review = [w for w in wins if w["status"] == "MANUAL_REVIEW"]
    checks.append(_check(item, asset, db, "MANUAL_REVIEW windows (no raw body archived)", claims.get("manual_review_windows"),
                         len(review), _cmp(claims.get("manual_review_windows"), len(review)),
                         "; ".join(f"{w['state_name']}/{w['district_name']}/{w['agency_name']} {w['start_date']}..{w['end_date']}: "
                                   f"{(w['api_message'] or '')[:60]}" for w in review)))
    # split integrity
    children = defaultdict(list)
    for w in wins:
        if w["parent_window_id"]:
            children[w["parent_window_id"]].append(w)
    bad_split = 0
    for w in wins:
        if w["status"] != "SPLIT":
            continue
        kids = sorted(children.get(w["window_id"], []), key=lambda k: k["start_date"])
        if not kids or kids[0]["start_date"] != w["start_date"] or kids[-1]["end_date"] != w["end_date"] or any(
                date.fromisoformat(a["end_date"]) + timedelta(days=1) != date.fromisoformat(b["start_date"])
                for a, b in zip(kids, kids[1:])):
            bad_split += 1
    checks.append(_check(item, asset, db, "SPLIT windows whose children exactly tile the parent range", status.get("SPLIT", 0),
                         status.get("SPLIT", 0) - bad_split, _cmp(status.get("SPLIT", 0), status.get("SPLIT", 0) - bad_split),
                         "records from the page that triggered a split are discarded, not archived"))
    # request completion by (state, district, agency) over leaf windows
    pairs = defaultdict(Counter)
    plan_ranges = {}
    for w in wins:
        key = (w["scope"], w["state_name"], w["district_name"], w["agency_name"])
        if w["parent_window_id"] is None:
            lo, hi = plan_ranges.get(key, (w["start_date"], w["end_date"]))
            plan_ranges[key] = (min(lo, w["start_date"]), max(hi, w["end_date"]))
        if w["status"] != "SPLIT":
            pairs[key][w["status"]] += _days(w["start_date"], w["end_date"])
    completion = []
    for key in sorted(pairs):
        sc_, st, di, ag = key
        c = pairs[key]
        lo, hi = plan_ranges.get(key, ("", ""))
        completion.append({"scope": sc_, "state": st, "district": di, "agency": ag, "planned_start": lo, "planned_end": hi,
                           "planned_days": _days(lo, hi) if lo else "", "complete_days": c.get("COMPLETE", 0),
                           "verified_empty_days": c.get("VERIFIED_EMPTY", 0), "manual_review_days": c.get("MANUAL_REVIEW", 0),
                           "pending_days": c.get("PENDING", 0),
                           "other_days": sum(v for k, v in c.items() if k not in ("COMPLETE", "VERIFIED_EMPTY", "MANUAL_REVIEW", "PENDING"))})
    attempted = [r for r in completion if r["complete_days"] or r["verified_empty_days"] or r["manual_review_days"]]
    summary.update({
        "planned_states": len({w["state_name"] for w in wins}),
        "planned_state_district_pairs": len({(w["state_name"], w["district_name"]) for w in wins}),
        "planned_state_district_agency_triples": len({(w["state_name"], w["district_name"], w["agency_name"]) for w in wins}),
        "attempted_state_district_agency_triples": len(attempted),
        "attempted_states": sorted({r["state"] for r in attempted}),
        "attempted_districts": sorted({f"{r['state']}|{r['district']}" for r in attempted}),
        "verified_empty_evidence": empty_evidence,
        "sum_record_count_complete": rec_complete,
    })
    return checks, summary, completion


# ============================================================================ E:\MODEL Tamil Nadu collector
def audit_model(db: Path, archive: Path, logs: Path, export: Path, claims: dict, asset="GW11") -> tuple[list, dict, dict]:
    checks, summary = [], {}
    item = "CK-MODEL"
    with SqliteCopy(db) as sc:
        con = sc.con
        checks.append(_check(item, asset, db, "original unchanged by read-only copy", sc.sha_before, sc.sha_after,
                             VERIFIED if sc.unchanged else MISMATCH))
        pages = con.execute("select job, page, file, sha, n from pages").fetchall()
        failures = con.execute("select job, page, reason from failures").fetchall()
        exports = con.execute("select path, previous, staged from exports").fetchall()
    jobs = defaultdict(list)
    ok = bad = 0
    bad_examples = []
    labels = {}
    for job, page, fname, sha, n in pages:
        jobs[job].append((page, n))
        p = archive / fname
        labels[fname] = f"{job}#p{page}"
        if p.exists() and sha256_file(p) == sha:
            ok += 1
        else:
            bad += 1
            bad_examples.append(fname)
    checks.append(_check(item, asset, archive, "checkpoint page rows whose archived body exists and matches SHA-256",
                         len(pages), ok, _cmp(len(pages), ok), f"bad={bad_examples[:5]}"))
    plan = json.loads((logs / "collection-plan.json").read_text(encoding="utf-8"))
    size = plan.get("size", 1000)
    finished = [j for j, ps in jobs.items() if sorted(ps)[-1][1] < size]
    summary.update({"page_rows": len(pages), "jobs_with_pages": len(jobs), "records_in_page_rows": sum(n for _, _, _, _, n in pages),
                    "jobs_whose_last_saved_page_is_short": len(finished), "failures": [list(f) for f in failures],
                    "plan_window_days": plan.get("window"), "plan_start": plan.get("start"), "plan_end": plan.get("end"),
                    "plan_pairs": len(plan.get("pairs", []))})
    checks.append(_check(item, asset, db, "jobs whose last saved page is short (pagination finished)", "",
                         len(finished), INFO,
                         "a short last page ends pagination, but no job is marked complete in the checkpoint schema"))
    audit = json.loads((logs / "audit.json").read_text(encoding="utf-8"))
    checks.append(_check(item, asset, logs / "audit.json", "planned windows (audit.json windows list)",
                         claims.get("windows"), len(audit.get("windows", [])), _cmp(claims.get("windows"), len(audit.get("windows", [])))))
    checks.append(_check(item, asset, logs / "audit.json", "completed windows", claims.get("completed_windows"),
                         audit.get("completed_windows"), _cmp(claims.get("completed_windows"), audit.get("completed_windows"))))
    for job, page, reason in failures:
        body_name = reason.split("see ")[-1].rstrip(".") if "see " in reason else None
        note = ""
        if body_name and (archive / body_name).exists():
            note = f"referenced body exists ({(archive / body_name).stat().st_size} bytes)"
        elif body_name:
            note = "referenced body NOT in archive (transport failure, no response)"
        checks.append(_check(item, asset, db, f"failure row {job} page {page}", "failed", reason, INFO, note))
    export_sha = sha256_file(export)
    n_export = sum(1 for line in open(export, encoding="utf-8") if line.strip())
    checks.append(_check(item, asset, export, "export SHA-256 equals checkpoint exports.staged",
                         exports[0][2] if exports else "", export_sha, _cmp(exports[0][2] if exports else "", export_sha)))
    checks.append(_check(item, asset, export, "export observation count", claims.get("observations"), n_export,
                         _cmp(claims.get("observations"), n_export)))
    return checks, summary, labels


# ============================================================================ E:\Aqua ET collector
def audit_et(db: Path, base: Path, export: Path, claims: dict, asset="ET03") -> tuple[list, dict, list]:
    checks, summary = [], {}
    item = "CK-ET"
    with SqliteCopy(db) as sc:
        con = sc.con
        checks.append(_check(item, asset, db, "original unchanged by read-only copy", sc.sha_before, sc.sha_after,
                             VERIFIED if sc.unchanged else MISMATCH))
        active = con.execute("select t.id, t.district, t.name, t.start, t.end, t.seen, t.done, t.error, s.phase "
                             "from tasks t join schedule s on s.task=t.id").fetchall()
        all_tasks = con.execute("select count(*) from tasks").fetchone()[0]
        obs = con.execute("select row, district, day, unit, raw, copies from obs").fetchall()
        excluded = con.execute("select count(*) from excluded_dates").fetchone()[0]
        wstats = con.execute("select w.task, t.district, w.earliest, w.latest, w.accepted from window_stats w "
                             "join tasks t on t.id=w.task").fetchall()
    coll = [t for t in active if t[8] == "collection"]
    done = [t for t in coll if t[6] == 1]
    failed = [t for t in coll if t[6] != 1 and t[7]]
    unattempted = [t for t in coll if t[6] != 1 and not t[7]]
    summary.update({"tasks_total": all_tasks, "scheduled_tasks": len(active), "collection_tasks": len(coll),
                    "collection_done": len(done), "collection_failed": len(failed), "collection_unattempted_or_interrupted": len(unattempted),
                    "failed_error_types": dict(Counter((t[7] or "").split(" [")[0][:60] for t in failed)),
                    "obs_rows": len(obs), "excluded_out_of_window_rows": excluded})
    claim_ws = claims.get("window_status_counts", {})
    successful = sum(1 for t in active if t[6] == 1)
    checks.append(_check(item, asset, db, "obs rows (checkpoint)", claims.get("observation_count"), len(obs),
                         _cmp(claims.get("observation_count"), len(obs))))
    checks.append(_check(item, asset, db, "scheduled tasks marked done", claim_ws.get("successful"), successful,
                         _cmp(claim_ws.get("successful"), successful)))
    # The audit.json "failed" figure counts failed tasks in every scheduled phase (availability probes too),
    # the same basis as "successful"; compare on that basis and show the per-phase split.
    failed_all = [t for t in active if t[6] != 1 and t[7]]
    by_phase = dict(Counter(t[8] for t in failed_all))
    summary["failed_by_phase"] = by_phase
    checks.append(_check(item, asset, db, "scheduled tasks failed (error recorded, not done), all phases", claim_ws.get("failed"),
                         len(failed_all), _cmp(claim_ws.get("failed"), len(failed_all)),
                         f"by phase {by_phase}; collection-phase error types {summary['failed_error_types']}"))
    checks.append(_check(item, asset, db, "collection tasks never finished (unattempted or interrupted)", claim_ws.get("unverified"),
                         len(unattempted), _cmp(claim_ws.get("unverified"), len(unattempted))))
    # obs <-> export
    with open(export, encoding="utf-8") as f:
        export_rows = Counter(line.strip() for line in f if line.strip())
    obs_rows = Counter(r[0] for r in obs)
    same = export_rows == obs_rows
    checks.append(_check(item, asset, export, "export rows are exactly the checkpoint obs rows (multiset)", len(obs_rows),
                         sum(export_rows.values()), VERIFIED if same else MISMATCH,
                         f"export_only={sum((export_rows - obs_rows).values())} obs_only={sum((obs_rows - export_rows).values())}"))
    raws = {r[4] for r in obs}
    missing_raw = [r for r in raws if not (base / r.replace("\\", "/")).exists()]
    checks.append(_check(item, asset, base, "obs rows whose cited raw response file exists", len(raws), len(raws) - len(missing_raw),
                         _cmp(len(raws), len(raws) - len(missing_raw)), f"missing={missing_raw[:5]}"))
    # each obs row present in its cited raw body
    present = absent = 0
    cache = {}
    for row, _, _, _, raw, _ in obs:
        if raw not in cache:
            _, body = split_http_body((base / raw.replace("\\", "/")).read_bytes())
            try:
                data = json.loads(body.decode("utf-8")).get("data") or []
            except (ValueError, AttributeError):
                data = []
            cache[raw] = {json.dumps(d, sort_keys=True, separators=(",", ":")) for d in data}
        if json.dumps(json.loads(row), sort_keys=True, separators=(",", ":")) in cache[raw]:
            present += 1
        else:
            absent += 1
    checks.append(_check(item, asset, base, "obs rows found verbatim in their cited raw response", len(obs), present,
                         _cmp(len(obs), present), f"absent={absent}"))
    units = Counter(r[3] for r in obs)
    checks.append(_check(item, asset, db, "unit field of obs rows", "", dict(units), INFO,
                         "the source returns no unit; 'mm/day' is an assumption, NOT VERIFIED from source metadata"))
    copies = sum(1 for r in obs if (r[5] or 1) > 1)
    checks.append(_check(item, asset, db, "obs rows returned more than once (copies>1)", "", copies, INFO,
                         "repeat deliveries from overlapping/retried windows; stored once"))
    # per district-year day coverage from accepted observations
    cov = defaultdict(set)
    for _, district, day, *_ in obs:
        cov[(district, day[:4])].add(day)
    coverage = [{"district": d, "year": y, "days_with_value": len(s)} for (d, y), s in sorted(cov.items())]
    districts = sorted({r[1] for r in obs})
    summary.update({"districts_with_obs": districts, "district_year_days": coverage,
                    "failed_tasks": [{"district": t[1], "start": t[3], "end": t[4], "error": (t[7] or "")[:120]} for t in failed],
                    "unattempted_tasks": [{"district": t[1], "start": t[3], "end": t[4]} for t in unattempted]})
    return checks, summary, coverage


def audit_et_secondary(db: Path, label: str, asset: str) -> tuple[list, dict]:
    with SqliteCopy(db) as sc:
        obs = sc.con.execute("select count(*), min(day), max(day), count(distinct district) from obs").fetchone()
        unchanged = sc.unchanged
    return ([_check(f"CK-{label}", asset, db, "original unchanged by read-only copy", "", unchanged,
                    VERIFIED if unchanged else MISMATCH),
             _check(f"CK-{label}", asset, db, "obs rows / date range / districts", "", obs, INFO,
                    "older checkpoint state; superseded by checkpoint.sqlite")],
            {"obs": obs[0], "min_day": obs[1], "max_day": obs[2], "districts": obs[3]})
