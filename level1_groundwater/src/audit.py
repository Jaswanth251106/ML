"""Read-only verification of checkpoint evidence, normalisation to derived outputs, coverage audit.

``verify`` and export use the shared validator in ``evidence.py`` (M2 correction, Codex
defects 7 and 8). The checkpoint verifies (PASS) only when all of these hold:
- every attempt is resolved (none RESERVED);
- no run is still RUNNING and no window is IN_PROGRESS;
- every archive file is referenced and matches its checksum;
- every receipt is sound;
- every window's status is supported by its evidence;
- the budget is respected;
- (Revision 5) every attempt's provenance markers agree: run, ledger parser version, and the
  archived sidecar's writer version and format (``evidence.attempt_provenance``).
- (Revision 7) every attempt references only its own canonical archive paths, and its archived request
  (method, URL, query) is the ledger's request; integrity problems of windows that are not certified are
  listed as warnings and in ``pagination_constraints`` (with ``requirement_status``).
Export runs only on a checkpoint that verifies, and only from windows that pass deep validation.
The result reports evidence provenance (attempts by era, conflicts) and, per window, every
pagination total an archived response advertised, with its source attempt.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import api_contract as ac
from .checkpoint import RESERVED, UNCERTAIN, Checkpoint
from .evidence import advertised_constraints, attempt_provenance, read_sidecar, window_issues
from .observations import dedupe, normalise, parse_body_exact, write_mode_csvs
from .response_archive import ResponseArchive, sha256_file


class ExportRefused(RuntimeError):
    """Derived outputs are not written from evidence that does not verify."""


def verify(cp: Checkpoint, archive: ResponseArchive, empty_confirm: int, budget: int | None = None) -> dict:
    """Re-check every attempt, archive file and receipt, and every status against its evidence."""
    issues: list[str] = []
    warnings: list[str] = []
    con = cp.con
    n_att = n_pages = 0
    referenced: set[str] = set()
    # A damaged or missing archive file stays a FAIL until the damage has been recorded against that
    # exact attempt (an ARCHIVE_* error, written when resume/--revalidate invalidated its receipt) and
    # no VALID receipt relies on the attempt any more. It is then an acknowledged, permanent loss:
    # still reported (warning + ``acknowledged_evidence_losses``), never silently dropped.
    acknowledged = {r[0] for r in con.execute(
        "SELECT DISTINCT attempt_uid FROM errors WHERE attempt_uid IS NOT NULL AND substr(category, 1, 8) = 'ARCHIVE_'")}
    relied_on = {r[0] for r in con.execute("SELECT attempt_uid FROM pages WHERE validation_status='VALID'")}
    losses: list[str] = []
    by_era: Counter = Counter()
    conflicts: list[str] = []

    def file_problem(uid: str, text: str) -> None:
        if uid in acknowledged and uid not in relied_on:
            losses.append(text)
            warnings.append(text + " (acknowledged loss: its receipt was invalidated; the page was fetched again "
                                   "or is pending)")
        else:
            issues.append(text)
    for a in con.execute("SELECT * FROM attempts"):
        n_att += 1
        uid = a["attempt_uid"]
        if a["classification"] == RESERVED:
            issues.append(f"attempt {uid}: RESERVED without an outcome (run interrupted; the next writer start "
                          "resolves it, the request stays charged)")
            continue
        if a["classification"] == UNCERTAIN:
            warnings.append(f"attempt {uid}: UNCERTAIN (no archived response; charged against the budget)")
            if a["body_rel"]:
                referenced.add(a["body_rel"])
            continue
        if a["meta_rel"] == "ARCHIVE_WRITE_FAILED":
            issues.append(f"attempt {uid}: archive write failed (recorded)")
            if a["body_rel"]:   # body written before the metadata write failed: kept and still checked
                referenced.add(a["body_rel"])
                st = archive.verify(a["body_rel"], a["body_sha256"])
                if st != "OK":
                    file_problem(uid, f"attempt {uid}: body {st}")
            continue
        referenced.add(a["meta_rel"])
        # Revision 7 (Codex finding 3): an attempt owns exactly its own archive paths; nothing re-pointed
        canon = {archive.rel(x) for x in archive.paths_for(a["kind"], a["window_id"], uid)}
        stray = [f"{c}={a[c]!r}" for c in ("meta_rel", "body_rel") if a[c] and a[c] not in canon]
        if stray:
            issues.append(f"attempt {uid}: ARCHIVE_CLAIM_CONFLICT: ledger references a path that is not the "
                          f"attempt's own ({', '.join(stray)})")
        st = archive.verify(a["meta_rel"], a["meta_sha256"])
        if st != "OK":
            file_problem(uid, f"attempt {uid}: metadata {st}")
        else:
            meta = read_sidecar(archive, a["meta_rel"])
            if meta is None or meta.get("attempt_uid") != uid or meta.get("body_sha256") != a["body_sha256"]:
                file_problem(uid, f"attempt {uid}: metadata sidecar does not match the ledger row")
            elif ledger_diffs := ([f"{k}: ledger {a[col]!r} != archive {meta.get(k)!r}"
                                   for k, col in (("http_status", "http_status"), ("window_id", "window_id"),
                                                  ("page", "page"), ("kind", "kind"), ("body_file", "body_rel"))
                                   if (k in meta or k in ("http_status", "window_id", "page")) and meta.get(k) != a[col]]
                                  + _request_diffs(a, meta)):
                # Revision 6 (Codex H1): intact archive files that disagree with the ledger mean the ledger was
                # changed. That is never an acknowledged loss: it is an issue until resolved.
                issues.append(f"attempt {uid}: LEDGER_ARCHIVE_CONFLICT: " + "; ".join(ledger_diffs))
            else:
                prov = attempt_provenance(cp, archive, uid, deep=True)
                by_era[prov.era] += 1
                if prov.problem:
                    conflicts.append(prov.problem)
                    issues.append(prov.problem)
        if a["body_rel"]:
            referenced.add(a["body_rel"])
            st = archive.verify(a["body_rel"], a["body_sha256"])
            if st != "OK":
                file_problem(uid, f"attempt {uid}: body {st}")
    n_pages = con.execute("SELECT COUNT(*) FROM pages WHERE validation_status='VALID'").fetchone()[0]
    windows = con.execute("SELECT * FROM windows").fetchall()
    broken: dict[str, list[str]] = {}
    constraints: dict[str, dict] = {}
    for w in windows:
        cons = advertised_constraints(cp, archive, w["window_id"], w["page_size"])
        if cons.sources or cons.problems:
            constraints[w["window_id"]] = cons.summary()
        if cons.problems and w["status"] not in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY", "SPLIT"):
            # Revision 7: a window that is not certified is not exported, but its blocked evidence stays visible
            warnings.append(f"{w['window_id']} ({w['status']}): evidence integrity blocks completion: "
                            f"{cons.integrity_problem()[1][:300]}")
        found = window_issues(cp, archive, w, empty_confirm, deep=True)
        if found:
            broken[w["window_id"]] = [i.code for i in found]
            issues += [i.text() for i in found]
    orphan = con.execute("SELECT COUNT(*) FROM pages p WHERE NOT EXISTS "
                         "(SELECT 1 FROM windows w WHERE w.window_id=p.window_id)").fetchone()[0]
    if orphan:
        issues.append(f"{orphan} receipt(s) reference no window")
    running = [r[0] for r in con.execute("SELECT run_id FROM runs WHERE status='RUNNING'")]
    if running:
        issues.append(f"run(s) {running} still RUNNING (active or interrupted)")
    unreferenced = [f.relative_to(archive.root).as_posix() for f in archive.all_files()
                    if f.relative_to(archive.root).as_posix() not in referenced]
    if unreferenced:
        issues.append(f"{len(unreferenced)} archive file(s) not referenced by any attempt (kept, not deleted): "
                      f"{unreferenced[:5]}")
    if budget is not None and n_att > budget:
        issues.append(f"budget exceeded: {n_att} > {budget}")
    block = cp.meta("retry_operator_review")
    if block:
        warnings.append(f"requests blocked for operator review: {block}")
    return {"status": "PASS" if not issues else "FAIL", "attempts": n_att, "valid_receipts": n_pages,
            "windows": len(windows), "window_status": cp.status_counts(), "issues": issues, "warnings": warnings,
            "windows_with_evidence_issues": broken, "unreferenced_archive_files": unreferenced,
            "acknowledged_evidence_losses": losses,
            "evidence_provenance": {"by_era": dict(by_era), "conflicts": conflicts},
            "pagination_constraints": constraints}


def _request_diffs(a, meta: dict) -> list[str]:
    """Revision 7: the archived request (method, URL, query) must be the ledger's request."""
    req = meta.get("request")
    if not isinstance(req, dict):
        return []
    try:
        q = json.loads(a["query_json"] or "null")
    except ValueError:
        q = None
    return [f"request {k}: ledger {v!r} != archive {req.get(k)!r}"
            for k, v in (("method", a["method"]), ("url", a["url"]), ("query", q)) if req.get(k) != v]


def normalise_profile(cp: Checkpoint, archive: ResponseArchive, out_dir: Path, empty_confirm: int = 2) -> dict:
    """Derived observations from VERIFIED_COMPLETE windows whose evidence validates; raw archive is never changed."""
    rows = []
    good = set()
    for w in cp.con.execute("SELECT * FROM windows WHERE status='VERIFIED_COMPLETE'").fetchall():
        if window_issues(cp, archive, w, empty_confirm, deep=True):
            raise ExportRefused(f"window {w['window_id']} fails evidence validation; nothing exported (run verify)")
        good.add(w["window_id"])
    q = ("SELECT w.window_id, w.api_startdate, w.api_enddate, p.page, p.attempt_uid, p.body_rel, p.body_sha256, "
         "p.http_status FROM windows w JOIN pages p ON p.window_id=w.window_id "
         "WHERE w.status='VERIFIED_COMPLETE' AND p.validation_status='VALID' AND p.outcome=? ORDER BY w.window_id, p.page")
    for r in cp.con.execute(q, (ac.OK,)).fetchall():
        if r["window_id"] not in good or archive.verify(r["body_rel"], r["body_sha256"]) != "OK":
            raise ExportRefused(f"archive check failed for {r['body_rel']}; run verify")
        raw = archive.read_body(r["body_rel"])
        if ac.classify(r["http_status"], raw).kind != ac.OK:   # the same strict contract as collection
            raise ExportRefused(f"{r['body_rel']} does not satisfy the response contract")
        obj = parse_body_exact(raw)
        for i, rec in enumerate(obj.get("data") or []):
            rows.append(normalise(rec, window_id=r["window_id"], page=r["page"], attempt_uid=r["attempt_uid"],
                                  body_sha256=r["body_sha256"], index=i, window_start=r["api_startdate"],
                                  window_end_inclusive=r["api_enddate"]))
    out, st = dedupe(rows)
    paths = write_mode_csvs(out, out_dir)
    # Revision 6: every window whose observations are not in the verified export, with its recorded reason
    excluded = [{"window_id": w["window_id"], "status": w["status"], "reason_category": w["last_error_category"],
                 "reason": w["last_error_detail"] or w["status_reason"]}
                for w in cp.con.execute("SELECT * FROM windows WHERE status NOT IN "
                                        "('VERIFIED_COMPLETE','VERIFIED_EMPTY','SPLIT') ORDER BY window_id").fetchall()]
    summary = {"records_in": st.records_in, "exact_duplicates_dropped": st.exact_duplicates_dropped,
               "windows_excluded_from_verified_export": excluded,
               "conflicting_keys": st.conflicting_keys, "conflicting_rows": st.conflicting_rows,
               "rows_out_by_mode": dict(st.rows_out), "qc_flag_counts": dict(st.flags),
               "identity_status": dict(st.identity_status),
               "same_name_multiple_station_codes": st.same_name_multiple_codes,
               "unresolved_station_identities": {
                   "note": "records without an official station code; each is its own identity, never merged by name "
                           "and never counted as a verified physical well",
                   "observations": sum(st.unresolved_station_descriptors.values()),
                   "descriptors": st.unresolved_station_descriptors},
               "outputs": {k: str(v) for k, v in paths.items()},
               "output_sha256": {k: sha256_file(v) for k, v in paths.items()}}
    (out_dir / "normalisation_summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True), encoding="utf-8")
    return {"summary": summary, "rows": out}


COVERAGE_COLUMNS = ["state", "district", "agency_requested", "mode", "year", "observations", "stations",
                    "unresolved_identity_observations", "months_with_data", "days_requested", "days_in_year",
                    "window_status", "note"]


def coverage(cp: Checkpoint, rows: list[dict], aliases=None) -> list[dict]:
    """Year-wise completeness per requested (state, district, agency) x mode x year.

    Observations are attributed through their provenance (``source_window_id``), never by matching
    names. Requests are grouped by exact source spelling; only a VERIFIED alias
    (``request_planner.AliasMap``) joins two spellings (M2 correction, Codex defect 10). Stations
    are counted from official station codes only. Observations without one are counted
    separately, never as stations (Codex defect 9). Requested days come from the windows
    themselves, so a partial year is reported as partial, and a year whose windows are not all
    verified is reported as incomplete.
    """
    win = {}
    for w in cp.con.execute("SELECT window_id, state_name, district_name, agency_name, start_date, end_exclusive, "
                            "status FROM windows WHERE status<>'SPLIT'"):
        win[w[0]] = w
    # SPLIT parents' children carry the data; map every window (incl. split parents) to its group
    group_of = {}
    for w in cp.con.execute("SELECT window_id, state_name, district_name, agency_name FROM windows"):
        group_of[w[0]] = aliases.request_key(w[1], w[2], w[3]) if aliases else (w[1], w[2], w[3])
    label, statuses, req_days = {}, defaultdict(Counter), defaultdict(set)
    for wid, s, d, a, st, ex, status in win.values():
        g = group_of[wid]
        label.setdefault(g, (s, d, a))
        day = date.fromisoformat(st)
        stop = date.fromisoformat(ex)
        while day < stop:
            req_days[(g, str(day.year))].add(day)
            day = date.fromordinal(day.toordinal() + 1)
        last = date.fromordinal(stop.toordinal() - 1)
        for y in range(date.fromisoformat(st).year, last.year + 1):
            statuses[(g, str(y))][status] += 1
    cells = defaultdict(lambda: {"observations": 0, "stations": set(), "unresolved": 0, "months": set()})
    unattributed = 0
    for r in rows:
        g = group_of.get(r["source_window_id"])
        if g is None:
            unattributed += 1
            continue
        y = (r["data_time_parsed"] or r["data_time_original"])[:4]
        c = cells[(g, r["mode_dataset"], y)]
        c["observations"] += 1
        if r["source_station_code"]:
            c["stations"].add(r["source_station_code"])     # official codes only, never an observation key
        else:
            c["unresolved"] += 1
        c["months"].add((r["data_time_parsed"] or "")[:7])
    out = []
    for (g, y), st in sorted(statuses.items()):
        s, d, a = label[g]
        days = req_days[(g, y)]
        full = date(int(y), 12, 31).toordinal() - date(int(y), 1, 1).toordinal() + 1
        verified = set(st) <= {"VERIFIED_COMPLETE", "VERIFIED_EMPTY"}
        base = {"state": s, "district": d, "agency_requested": a, "year": y, "days_requested": len(days),
                "days_in_year": full, "window_status": json.dumps(dict(st), sort_keys=True)}
        if not verified:
            note = "collection incomplete (not every requested window is verified)"
        elif len(days) < full:
            note = "partial year: only part of the year was requested"
        else:
            note = "all requested windows verified"
        modes = sorted((m, v) for (g2, m, y2), v in cells.items() if g2 == g and y2 == y)
        if not modes:
            out.append({**base, "mode": "", "observations": 0, "stations": 0, "unresolved_identity_observations": 0,
                        "months_with_data": 0, "note": note + ("; no observations returned" if verified else "")})
        for m, v in modes:
            out.append({**base, "mode": m, "observations": v["observations"], "stations": len(v["stations"]),
                        "unresolved_identity_observations": v["unresolved"], "months_with_data": len(v["months"]),
                        "note": note + ("; some observations have no official station code (not counted as stations)"
                                        if v["unresolved"] else "")})
    if unattributed:
        out.append({"state": "", "district": "", "agency_requested": "", "year": "", "mode": "",
                    "observations": unattributed, "note": "observations without a known source window"})
    return out


def write_csv(path: Path, rows: list[dict], columns: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = columns or (list(rows[0]) if rows else ["empty"])
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in r.items()})
    tmp.replace(path)


def export_tables(cp: Checkpoint, out_dir: Path) -> dict[str, int]:
    """Plain CSV copies of the checkpoint ledger tables for reviewers."""
    counts = {}
    for table, order in (("windows", "state_name, district_name, agency_name, start_date, depth"),
                         ("pages", "window_id, page"), ("attempts", "attempt_id"), ("errors", "error_id"),
                         ("status_history", "history_id"), ("runs", "run_id"), ("geo_states", "state_code"),
                         ("geo_districts", "state_code, district_id"), ("geo_agencies", "state_name_source, district_name_source")):
        rows = [dict(r) for r in cp.con.execute(f"SELECT * FROM {table} ORDER BY {order}")]
        cols = [d[1] for d in cp.con.execute(f"PRAGMA table_info({table})")]
        write_csv(out_dir / f"{table}.csv", rows, cols)
        counts[table] = len(rows)
    return counts
