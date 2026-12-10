"""Read-only reconciliation and recovery planning for unresolved groundwater windows.

Reconciles the main checkpoint (groundwater.sqlite), revisit checkpoints
(groundwater_revisit_R01.sqlite, groundwater_revisit_R02.sqlite), controller progress,
and R02 audit tables without modifying any checkpoint or issuing any API requests.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

FIVE_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu", "Kerala")
UNRESOLVED_STATUSES = ("REVIEW_REQUIRED", "FAILED", "PARTIAL", "IN_PROGRESS")

INVENTORY_COLUMNS = [
    "original_window_id",
    "parent_window_id",
    "state",
    "district",
    "agency",
    "source_dataset",
    "measurement_mode",
    "start_date",
    "end_date_inclusive",
    "main_status",
    "r01_status",
    "r02_status",
    "r02_member",
    "main_attempts",
    "r02_attempts",
    "http_results",
    "api_errors",
    "ok_responses",
    "empty_responses",
    "retrieved_records",
    "pagination_status",
    "historical_data_exists",
    "report_verification_status",
    "discrepancy_status",
    "recovery_category",
    "recoverability",
    "proposed_recovery_method",
    "additional_api_requests",
    "review_priority",
]


def _ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def _inclusive_end(end_exclusive: str) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(end_exclusive) - timedelta(days=1)).isoformat()


def normalize_district(name: str) -> str:
    """Unicode-aware casefolding + whitespace normalization, preserving distinct districts."""
    return " ".join(str(name or "").split()).casefold()


def _read_auth_state(root: Path, con_r02: sqlite3.Connection | None) -> dict:
    """Read authorization register and R02 ledger dynamically; fail closed on missing/inconsistent evidence."""
    auth_path = root / "config/m3_authorizations.json"
    r02_used = con_r02.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] if con_r02 else 0
    if not auth_path.exists():
        return {
            "authorization_active": False,
            "authorization_evidence": "MISSING_AUTH_FILE",
            "r02_budget_used": r02_used,
            "r02_budget_cap": None,
            "r02_budget_remaining": None,
        }
    try:
        doc = json.loads(auth_path.read_text(encoding="utf-8"))
        records = doc.get("records") if isinstance(doc, dict) else None
        if not isinstance(records, list):
            raise ValueError("invalid records list")
    except (OSError, ValueError) as exc:
        return {
            "authorization_active": False,
            "authorization_evidence": f"INVALID_AUTH_FILE: {exc}",
            "r02_budget_used": r02_used,
            "r02_budget_cap": None,
            "r02_budget_remaining": None,
        }

    r02_rec = next((r for r in records if r.get("authorization_id") == "M3-D-R02-REVIEW"), None)
    r03_rec = next((r for r in records if str(r.get("authorization_id", "")).startswith("M3-D-R03")), None)
    r02_cap = int(r02_rec["max_requests"]) if r02_rec and r02_rec.get("max_requests") is not None else None
    r02_rem = max(0, r02_cap - r02_used) if r02_cap is not None else None
    r03_active = bool(r03_rec and r03_rec.get("status") == "ACTIVE")
    return {
        "authorization_active": r03_active,
        "authorization_evidence": "VALIDATED_FROM_REGISTER_AND_LEDGER" if r02_rec else "R02_RECORD_MISSING",
        "r02_budget_used": r02_used,
        "r02_budget_cap": r02_cap,
        "r02_budget_remaining": r02_rem,
    }
def _load_r02_csv(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["window_id"]: r for r in csv.DictReader(f)}


def _classify_window(
    main_row: sqlite3.Row,
    r01_row: sqlite3.Row | None,
    r02_row: sqlite3.Row | None,
    r02_csv_row: dict | None,
) -> tuple[str, str, str, str, int, str]:
    """Return (recovery_category, recoverability, discrepancy_status, proposed_method, extra_reqs, priority)."""
    wid = main_row["window_id"]
    st = main_row["state_name"]
    dist = main_row["district_name"]
    sd = main_row["start_date"]

    if r01_row is not None and r01_row["status"] == "VERIFIED_COMPLETE":
        return (
            "A_DOWNLOADED_NOT_RECONCILED_TO_MAIN",
            "FULLY_RECOVERABLE_OFFLINE",
            "NONE_IN_R01",
            f"Reconcile R01 verified window ({r01_row['record_count']} readings) into main checkpoint",
            0,
            "HIGH",
        )

    if r02_csv_row is not None:
        rs = r02_csv_row.get("recovery_status", "")
        if rs == "with_readings":
            return (
                "A_DOWNLOADED_NOT_RECONCILED_TO_MAIN",
                "FULLY_RECOVERABLE_OFFLINE",
                "NONE_IN_R02",
                f"Reconcile R02 verified readings ({r02_csv_row.get('verified_readings', 0)}) into main checkpoint",
                0,
                "HIGH",
            )
        if rs == "returned_empty":
            return (
                "D_CONTRADICTORY_EMPTY_RESPONSES",
                "NEEDS_INDEPENDENT_REVIEW",
                "CONTRADICTORY_EMPTY_AFTER_POSITIVE",
                "Preserve both MAIN positive page-0 and R02 empty responses; do not mark empty without audit",
                0,
                "MEDIUM",
            )
        rem = r02_csv_row.get("remaining_issues", "")
        if "API_ERROR" in rem:
            return (
                "C_API_ERRORS_SOURCE_BUG",
                "REQUIRES_PROVIDER_CLARIFICATION",
                "SERVER_NUMBER_FORMAT_GGZ",
                "Report India-WRIS statusCode=500 'For input string: \"GGZ\"' on agency='Odisha'; do not retry",
                0,
                "LOW",
            )
        if "PAGINATION_CROSS_PAGE_DUPLICATES" in rem:
            return (
                "B_INCOMPLETE_PAGINATION_OVERLAP",
                "NEEDS_INDEPENDENT_REVIEW",
                "NON_DETERMINISTIC_1DAY_PAGINATION",
                "1-day window >1000 rows repeats keys across pages; requires download=true or provider fix",
                0,
                "MEDIUM",
            )
        if st == "Rajasthan" and dist.casefold() == "churu" and sd == "2026-03-01":
            return (
                "D_CONTRADICTORY_EMPTY_RESPONSES",
                "PARTIALLY_RECOVERABLE_OFFLINE",
                "FIRST_HIT_EMPTY_FULL_PAGE_1000",
                "Sibling Churu (ab4dac08e920a0652ee670a6) verified 1,116 readings (2 pages) in R02; alias-reconcile or probe 2-4 reqs",
                2,
                "HIGH",
            )
        if st == "Tamil Nadu" and dist.casefold() == "ramanathapuram" and sd == "2024-02-01":
            return (
                "D_CONTRADICTORY_EMPTY_RESPONSES",
                "PARTIALLY_RECOVERABLE_OFFLINE",
                "FIRST_HIT_EMPTY_SHORT_PAGE_581",
                "4 identical 581-row (<1000) OK responses after first-hit EMPTY; verify SHA-256 parity offline or re-probe 2 reqs",
                2,
                "HIGH",
            )

    if main_row["status"] == "PARTIAL":
        return (
            "E_PARTIAL_WINDOW_COMPLETION",
            "REQUIRES_AUTHORIZED_API",
            "INTERRUPTED_PARTIAL_OUT_OF_SCOPE",
            "Out-of-scope Gujarat PARTIAL window from run 13; queue only if Gujarat is authorized",
            0,
            "LOW",
        )

    return (
        "G_SOURCE_COVERAGE_UNKNOWN",
        "NEEDS_INDEPENDENT_REVIEW",
        "UNCLASSIFIED",
        "Manual audit required",
        0,
        "MEDIUM",
    )


def build_reconciliation(root: Path) -> dict:
    """Build complete read-only reconciliation tables, inventory, and R03 plan."""
    main_cp = root / "data/checkpoints/groundwater.sqlite"
    r01_cp = root / "data/checkpoints/groundwater_revisit_R01.sqlite"
    r02_cp = root / "data/checkpoints/groundwater_revisit_R02.sqlite"
    r02_csv_path = root / "data/audit/m3/recovery/groundwater_R02_final_by_window.csv"
    prog_path = root / "data/audit/groundwater_four_state_progress.json"

    r02_csv = _load_r02_csv(r02_csv_path)
    prog = json.loads(prog_path.read_text(encoding="utf-8")) if prog_path.exists() else {}

    con_main = _ro(main_cp)
    con_r01 = _ro(r01_cp) if r01_cp.exists() else None
    con_r02 = _ro(r02_cp) if r02_cp.exists() else None

    try:
        # Defect C fix: explicit leaf-window filtering + distinct parent/logical counts
        main_unres = con_main.execute(
            "SELECT * FROM windows w "
            "WHERE w.status IN ('REVIEW_REQUIRED','FAILED','PARTIAL','IN_PROGRESS') "
            "AND NOT EXISTS (SELECT 1 FROM windows c WHERE c.parent_window_id = w.window_id) "
            "ORDER BY w.state_name, w.district_name, w.agency_name, w.start_date"
        ).fetchall()
        split_parents_count = con_main.execute(
            "SELECT COUNT(*) FROM windows WHERE status='SPLIT'"
        ).fetchone()[0]
        original_logical_unres = con_main.execute(
            "SELECT COUNT(*) FROM windows WHERE parent_window_id IS NULL "
            "AND status IN ('REVIEW_REQUIRED','FAILED','PARTIAL','IN_PROGRESS')"
        ).fetchone()[0]

        r01_by_id = {r["window_id"]: r for r in con_r01.execute("SELECT * FROM windows")} if con_r01 else {}
        r02_by_id = {r["window_id"]: r for r in con_r02.execute("SELECT * FROM windows")} if con_r02 else {}

        # Pre-aggregate attempt stats in MAIN and R02 for the unresolved window IDs only (fast, low RAM)
        wids = [r["window_id"] for r in main_unres]
        ph = ",".join("?" * len(wids))

        def _att_stats(con: sqlite3.Connection | None) -> dict[str, dict]:
            if con is None or not wids:
                return {}
            out: dict[str, dict] = defaultdict(lambda: {
                "count": 0, "http": Counter(), "cls": Counter(), "errors": set(), "max_ok_recs": 0
            })
            for a in con.execute(
                f"SELECT window_id, http_status, classification, api_message, record_count FROM attempts WHERE window_id IN ({ph})",
                wids,
            ):
                d = out[a["window_id"]]
                d["count"] += 1
                if a["http_status"] is not None:
                    d["http"][str(a["http_status"])] += 1
                if a["classification"]:
                    d["cls"][a["classification"]] += 1
                if a["classification"] not in ("OK", "EMPTY", None) and a["api_message"]:
                    d["errors"].add(str(a["api_message"])[:120])
                if a["classification"] == "OK" and (a["record_count"] or 0) > d["max_ok_recs"]:
                    d["max_ok_recs"] = int(a["record_count"] or 0)
            return out

        main_atts = _att_stats(con_main)
        r02_atts = _att_stats(con_r02)

        inventory: list[dict] = []
        cat_counts: Counter = Counter()
        rec_counts: Counter = Counter()
        contradictory_85: list[dict] = []
        scope_table: dict[str, dict] = {
            st: {"original_unresolved": 0, "unresolved_leaf": 0, "in_current_551": 0, "in_r02_125": 0}
            for st in (*FIVE_STATES, "Other states (Gujarat)")
        }

        for w in main_unres:
            wid = w["window_id"]
            st = w["state_name"]
            bucket = st if st in FIVE_STATES else "Other states (Gujarat)"
            scope_table[bucket]["original_unresolved"] += 1
            scope_table[bucket]["unresolved_leaf"] += 1
            if st in FIVE_STATES:
                scope_table[bucket]["in_current_551"] += 1

            r01_row = r01_by_id.get(wid)
            r02_row = r02_by_id.get(wid)
            r02_c = r02_csv.get(wid)
            if r02_c and r02_c.get("recovery_status") == "unresolved" and st in FIVE_STATES:
                scope_table[bucket]["in_r02_125"] += 1

            cat, recoverability, disc, method, extra_reqs, prio = _classify_window(w, r01_row, r02_row, r02_c)
            cat_counts[cat] += 1
            rec_counts[recoverability] += 1

            ma = main_atts.get(wid, {"count": 0, "http": Counter(), "cls": Counter(), "errors": set(), "max_ok_recs": 0})
            ra = r02_atts.get(wid, {"count": 0, "http": Counter(), "cls": Counter(), "errors": set(), "max_ok_recs": 0})

            ok_n = ma["cls"].get("OK", 0) + ra["cls"].get("OK", 0)
            emp_n = ma["cls"].get("EMPTY", 0) + ra["cls"].get("EMPTY", 0)
            http_summary = dict(ma["http"] + ra["http"])
            err_set = sorted(ma["errors"] | ra["errors"])
            if w["last_error_detail"] and w["last_error_category"] not in (None, ""):
                err_set = sorted(set(err_set) | {f"{w['last_error_category']}: {w['last_error_detail'][:100]}"})

            r02_recs = int(r02_c["verified_readings"]) if (r02_c and r02_c.get("verified_readings")) else 0
            r01_recs = int(r01_row["record_count"] or 0) if r01_row else 0
            retrieved = max(int(w["record_count"] or 0), r02_recs, r01_recs, ma["max_ok_recs"], ra["max_ok_recs"])

            row_dict = {
                "original_window_id": wid,
                "parent_window_id": w["parent_window_id"] or "",
                "state": st,
                "district": w["district_name"],
                "agency": w["agency_name"],
                "source_dataset": w["dataset_code"],
                "measurement_mode": "MIXED_RAW_UNVERIFIED",
                "start_date": w["start_date"],
                "end_date_inclusive": _inclusive_end(w["end_exclusive"]),
                "main_status": w["status"],
                "r01_status": r01_row["status"] if r01_row else "NOT_IN_R01",
                "r02_status": r02_c["recovery_status"] if r02_c else "NOT_IN_R02",
                "r02_member": "true" if r02_c else "false",
                "main_attempts": ma["count"],
                "r02_attempts": ra["count"],
                "http_results": json.dumps(http_summary, sort_keys=True),
                "api_errors": "; ".join(err_set),
                "ok_responses": ok_n,
                "empty_responses": emp_n,
                "retrieved_records": retrieved,
                "pagination_status": r02_c.get("remaining_issues", "") if r02_c else (w["status_reason"] or ""),
                "historical_data_exists": "YES" if retrieved > 0 else "UNKNOWN",
                "report_verification_status": "VERIFIED_IN_REVISIT" if (
                    (r01_row and r01_row["status"] == "VERIFIED_COMPLETE")
                    or (r02_c and r02_c.get("recovery_status") == "with_readings")
                ) else "UNVERIFIED",
                "discrepancy_status": disc,
                "recovery_category": cat,
                "recoverability": recoverability,
                "proposed_recovery_method": method,
                "additional_api_requests": extra_reqs,
                "review_priority": prio,
            }
            inventory.append(row_dict)

            if r02_c and r02_c.get("empty_after_earlier_readings") == "True":
                contradictory_85.append({
                    "window_id": wid,
                    "state": st,
                    "district": w["district_name"],
                    "agency": w["agency_name"],
                    "start_date": w["start_date"],
                    "end_date_inclusive": _inclusive_end(w["end_exclusive"]),
                    "main_status": w["status"],
                    "main_ok_attempts": ma["cls"].get("OK", 0),
                    "main_empty_attempts": ma["cls"].get("EMPTY", 0),
                    "main_max_ok_records": ma["max_ok_recs"],
                    "r02_status": r02_row["status"] if r02_row else "NOT_IN_R02",
                    "r02_empty_attempts": ra["cls"].get("EMPTY", 0),
                    "discrepancy": "MAIN had OK+EMPTY (0 pages saved); R02 returned VERIFIED_EMPTY",
                })

        # Defect A fix: explicit 5-state filtering on all three checkpoints; separate other states
        ph5 = ",".join("?" * len(FIVE_STATES))
        main_5 = con_main.execute(
            f"SELECT COALESCE(SUM(record_count),0) FROM windows WHERE status='VERIFIED_COMPLETE' "
            f"AND state_name IN ({ph5})", FIVE_STATES
        ).fetchone()[0]
        r01_5 = con_r01.execute(
            f"SELECT COALESCE(SUM(record_count),0) FROM windows WHERE status='VERIFIED_COMPLETE' "
            f"AND state_name IN ({ph5})", FIVE_STATES
        ).fetchone()[0] if con_r01 else 0
        r01_other = con_r01.execute(
            f"SELECT COALESCE(SUM(record_count),0) FROM windows WHERE status='VERIFIED_COMPLETE' "
            f"AND state_name NOT IN ({ph5})", FIVE_STATES
        ).fetchone()[0] if con_r01 else 0
        r02_5 = con_r02.execute(
            f"SELECT COALESCE(SUM(record_count),0) FROM windows WHERE status='VERIFIED_COMPLETE' "
            f"AND state_name IN ({ph5})", FIVE_STATES
        ).fetchone()[0] if con_r02 else 0
        r02_other = con_r02.execute(
            f"SELECT COALESCE(SUM(record_count),0) FROM windows WHERE status='VERIFIED_COMPLETE' "
            f"AND state_name NOT IN ({ph5})", FIVE_STATES
        ).fetchone()[0] if con_r02 else 0

        # Defect B fix: read authorization state and R02 ledger dynamically (fail closed)
        auth_state = _read_auth_state(root, con_r02)
        r03_candidates = [r for r in inventory if r["additional_api_requests"] > 0]
        min_r03_reqs = sum(r["additional_api_requests"] for r in r03_candidates)

        return {
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "totals": {
                "main_unresolved_all_states": len(inventory),
                "main_unresolved_five_states": sum(v["in_current_551"] for v in scope_table.values()),
                "main_unresolved_other_states": scope_table["Other states (Gujarat)"]["original_unresolved"],
                "main_split_parents_all_states": split_parents_count,
                "main_original_logical_unresolved": original_logical_unres,
                "r02_unresolved_five_states": sum(v["in_r02_125"] for v in scope_table.values()),
                "r02_unresolved_all_states": sum(1 for r in r02_csv.values() if r.get("recovery_status") == "unresolved"),
                "contradictory_empty_85": len(contradictory_85),
                "controller_progress_unresolved": sum(
                    v.get("unresolved_windows", 0) for v in prog.get("selected_states", {}).values()
                ),
            },
            "observation_reconciliation": {
                "main_five_states_verified": main_5,
                "revisit_r01_five_states_verified": r01_5,
                "revisit_r01_other_states_verified": r01_other,
                "revisit_r02_five_states_verified": r02_5,
                "revisit_r02_other_states_verified": r02_other,
                "combined_five_states_verified": main_5 + r01_5 + r02_5,
            },
            "scope_table": scope_table,
            "category_counts": dict(sorted(cat_counts.items())),
            "recoverability_counts": dict(sorted(rec_counts.items())),
            "r03_plan": {
                **auth_state,
                "five_state_candidate_windows": len(r03_candidates),
                "minimum_additional_requests": min_r03_reqs,
                "proposed_r03_cap_with_retries": min_r03_reqs * 2 if min_r03_reqs else 0,
                "candidates": r03_candidates,
            },
            "inventory": inventory,
            "contradictory_85": contradictory_85,
        }
    finally:
        con_main.close()
        if con_r01:
            con_r01.close()
        if con_r02:
            con_r02.close()


def write_manifests(root: Path, result: dict) -> list[Path]:
    out_dir = root / "data/audit/m3/recovery"
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = out_dir / "groundwater_unresolved_inventory_v2.csv"
    with inv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=INVENTORY_COLUMNS)
        w.writeheader()
        w.writerows(result["inventory"])

    emp_path = out_dir / "groundwater_85_contradictory_empty_audit_v2.csv"
    emp_cols = list(result["contradictory_85"][0].keys()) if result["contradictory_85"] else ["window_id"]
    with emp_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=emp_cols)
        w.writeheader()
        w.writerows(result["contradictory_85"])

    rec_path = out_dir / "groundwater_551_vs_125_reconciliation_v2.json"
    rec_doc = {k: v for k, v in result.items() if k not in ("inventory", "contradictory_85")}
    rec_path.write_text(json.dumps(rec_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    r03_path = out_dir / "groundwater_r03_recovery_plan_v2.json"
    r03_path.write_text(json.dumps(result["r03_plan"], indent=2, ensure_ascii=False), encoding="utf-8")

    return [inv_path, emp_path, rec_path, r03_path]


def _obs_identity(row: dict) -> tuple[tuple | None, str | None]:
    """Return (observation_key, ambiguity_reason) using station, timestamp, agency, mode, datatype, unit."""
    station = str(row.get("stationCode") or "").strip()
    ts = str(row.get("dataTime") or "").strip()
    if not station or not ts:
        return None, "MISSING_STATION_OR_TIMESTAMP"
    agency = str(row.get("agencyName") or "").strip()
    mode = str(row.get("dataAcquisitionMode") or "").strip()
    dtype = str(row.get("datatypeCode") or "").strip()
    unit = str(row.get("unit") or "").strip()
    return (agency, station, ts, dtype, mode, unit), None


def _values_agree(v1, v2) -> bool:
    if v1 == v2:
        return True
    try:
        return abs(float(v1) - float(v2)) < 1e-9
    except (TypeError, ValueError):
        return False


def _stream_window_rows(con: sqlite3.Connection, raw_dir: Path, window_id: str) -> list[dict]:
    rows: list[dict] = []
    for pg in con.execute("SELECT body_rel FROM pages WHERE window_id=? ORDER BY page", (window_id,)):
        p = raw_dir / pg["body_rel"]
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8")).get("data") or []
            rows.extend(r for r in data if isinstance(r, dict))
    return rows


def run_deduplication_dry_run(root: Path) -> dict:
    """Memory-bounded dry-run deduplicating overlapping R01/R02 VERIFIED_COMPLETE windows against MAIN."""
    main_cp = root / "data/checkpoints/groundwater.sqlite"
    r01_cp = root / "data/checkpoints/groundwater_revisit_R01.sqlite"
    r02_cp = root / "data/checkpoints/groundwater_revisit_R02.sqlite"
    main_raw = root / "data/raw/groundwater/collection"
    r01_raw = root / "data/raw/groundwater/revisit/R01"
    r02_raw = root / "data/raw/groundwater/revisit/R02"

    con_main = _ro(main_cp)
    con_r01 = _ro(r01_cp) if r01_cp.exists() else None
    con_r02 = _ro(r02_cp) if r02_cp.exists() else None

    try:
        ph5 = ",".join("?" * len(FIVE_STATES))
        main_vc = con_main.execute(
            f"SELECT window_id, state_name, district_name, agency_name, dataset_code, start_date, end_exclusive, record_count "
            f"FROM windows WHERE status='VERIFIED_COMPLETE' AND state_name IN ({ph5})", FIVE_STATES
        ).fetchall()
        main_by_scope: dict[tuple[str, str, str, str, str, str], list[sqlite3.Row]] = defaultdict(list)
        for w in main_vc:
            key = (w["state_name"], normalize_district(w["district_name"]), w["agency_name"],
                   w["dataset_code"], w["start_date"], w["end_exclusive"])
            main_by_scope[key].append(w)

        r01_vc = con_r01.execute(
            f"SELECT window_id, state_name, district_name, agency_name, dataset_code, start_date, end_exclusive, record_count "
            f"FROM windows WHERE status='VERIFIED_COMPLETE' AND state_name IN ({ph5})", FIVE_STATES
        ).fetchall() if con_r01 else []
        r02_vc = con_r02.execute(
            f"SELECT window_id, state_name, district_name, agency_name, dataset_code, start_date, end_exclusive, record_count "
            f"FROM windows WHERE status='VERIFIED_COMPLETE' AND state_name IN ({ph5})", FIVE_STATES
        ).fetchall() if con_r02 else []

        windows_already_in_main = 0
        new_verified_windows_eligible = 0
        overlapping_pairs: list[dict] = []
        r01_only_obs = 0
        r02_only_obs = 0
        exact_duplicates = 0
        conflicting_obs = 0
        ambiguous_identities = 0
        main_overlap_obs_total = 0

        for src_name, con_src, raw_src, vc_rows in (
            ("R01", con_r01, r01_raw, r01_vc),
            ("R02", con_r02, r02_raw, r02_vc),
        ):
            for w in vc_rows:
                key = (w["state_name"], normalize_district(w["district_name"]), w["agency_name"],
                       w["dataset_code"], w["start_date"], w["end_exclusive"])
                matches = main_by_scope.get(key, [])
                if not matches:
                    new_verified_windows_eligible += 1
                    src_rows = _stream_window_rows(con_src, raw_src, w["window_id"])
                    seen_src: dict[tuple, object] = {}
                    for r in src_rows:
                        k, amb = _obs_identity(r)
                        if amb:
                            ambiguous_identities += 1
                            continue
                        if k in seen_src:
                            if _values_agree(seen_src[k], r.get("dataValue")):
                                exact_duplicates += 1
                            else:
                                conflicting_obs += 1
                        else:
                            seen_src[k] = r.get("dataValue")
                            if src_name == "R01":
                                r01_only_obs += 1
                            else:
                                r02_only_obs += 1
                    continue

                windows_already_in_main += 1
                main_map: dict[tuple, object] = {}
                for mw in matches:
                    for mr in _stream_window_rows(con_main, main_raw, mw["window_id"]):
                        mk, m_amb = _obs_identity(mr)
                        if m_amb:
                            ambiguous_identities += 1
                            continue
                        if mk not in main_map:
                            main_map[mk] = mr.get("dataValue")
                            main_overlap_obs_total += 1
                w_dup = w_conf = w_new = 0
                for sr in _stream_window_rows(con_src, raw_src, w["window_id"]):
                    sk, s_amb = _obs_identity(sr)
                    if s_amb:
                        ambiguous_identities += 1
                        continue
                    if sk in main_map:
                        if _values_agree(main_map[sk], sr.get("dataValue")):
                            exact_duplicates += 1
                            w_dup += 1
                        else:
                            conflicting_obs += 1
                            w_conf += 1
                    else:
                        if src_name == "R01":
                            r01_only_obs += 1
                        else:
                            r02_only_obs += 1
                        w_new += 1
                overlapping_pairs.append({
                    "source": src_name,
                    "revisit_window_id": w["window_id"],
                    "main_window_ids": [mw["window_id"] for mw in matches],
                    "state": w["state_name"],
                    "revisit_district": w["district_name"],
                    "main_districts": [mw["district_name"] for mw in matches],
                    "agency": w["agency_name"],
                    "start_date": w["start_date"],
                    "exact_duplicates": w_dup,
                    "conflicting_observations": w_conf,
                    "new_observations": w_new,
                })

        main_5_total = sum(int(w["record_count"] or 0) for w in main_vc)
        dry_run = {
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "scope": list(FIVE_STATES),
            "main_five_state_verified_total": main_5_total,
            "r01_only_observations": r01_only_obs,
            "r02_only_observations": r02_only_obs,
            "exact_duplicates_with_main": exact_duplicates,
            "conflicting_observations": conflicting_obs,
            "ambiguous_identities": ambiguous_identities,
            "windows_already_in_main": windows_already_in_main,
            "new_verified_windows_eligible": new_verified_windows_eligible,
            "unique_five_state_observations_after_r01_r02_dedup": main_5_total + r01_only_obs + r02_only_obs,
            "note": "main_five_state_verified_total is checkpoint record_count sum; R01/R02 delta is station-timestamp deduplicated against MAIN",
            "overlapping_pairs_count": len(overlapping_pairs),
            "overlapping_pairs": overlapping_pairs,
        }
        out_path = root / "data/audit/m3/recovery/groundwater_dedup_dry_run_v2.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(dry_run, indent=2, ensure_ascii=False), encoding="utf-8")
        return dry_run
    finally:
        con_main.close()
        if con_r01:
            con_r01.close()
        if con_r02:
            con_r02.close()
