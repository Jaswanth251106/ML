"""Re-verify the nationwide label database against the official source documents (offline, read only on inputs).

    .venv\\Scripts\\python.exe -B level4_labels\\verify_nationwide_labels.py

Writes data/audit/labels_nationwide/independent_verification/* plus
data/audit/labels_nationwide/independent_state_year_reconciliation.csv and four_state_dedup_verification.csv.
Low-memory: compact records, at most 4 documents' text held at once; a RAM guard refuses to start (or aborts) when
available memory would approach the live collectors' 1024 MiB safety limit.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_labels.nationwide.states import lgd_states  # noqa: E402
from level4_labels.verification import checks as C  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start-ram-mib", type=float, default=1300.0)
    ap.add_argument("--abort-ram-mib", type=float, default=1150.0)
    a = ap.parse_args(argv)
    t0 = time.time()
    guard = C.RamGuard(a.start_ram_mib, a.abort_ram_mib)
    guard.check("start", start=True)
    out, aud = ROOT / C.OUT, ROOT / C.AUD
    tc = C.TextCache(ROOT)
    recs = C.load_records(ROOT)
    guard.check("records loaded")
    log = lambda m: print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
    log(f"{len(recs)} source records")
    S = {"records": len(recs)}

    prov, S["provenance"] = C.provenance(ROOT, recs, tc)
    C.write_csv(out / "provenance_check.csv", prov)
    log(f"provenance {S['provenance']}")
    guard.check("provenance")

    src_rows, S["source_rows"] = C.source_rows(recs, tc)
    src = {r["record_id"]: r for r in src_rows}
    C.write_csv(out / "source_row_check_failures.csv", [r for r in src_rows if r["result"] != "PASS"],
                ["record_id", "unit", "category", "district", "result"])
    S["source_rows_detail"] = {k: dict(collections.Counter(r[k] for r in src_rows)) for k in ("unit", "category", "district")}
    log(f"source rows {S['source_rows']}")
    guard.check("source rows")

    ann_all, dist_all, probs = [], [], []
    S["annexure"], S["district_tables"] = {}, {}
    for yr in C.RECENT:
        ann, st, pr = C.annexure_check(recs, tc, yr)
        ann_all += ann
        probs += pr
        S["annexure"][yr] = st
        dr, states_with = C.district_check(recs, tc, yr)
        dist_all += dr
        S["district_tables"][yr] = dict(collections.Counter(d["result"] for d in dr), states=len(states_with))
        log(f"{yr}: annexure {st}; district tables {S['district_tables'][yr]}")
        guard.check(f"official tables {yr}")
    C.write_csv(out / "annexure_unit_check.csv", ann_all,
                ["assessment_year", "state", "annexure_district", "annexure_unit", "annexure_category", "annexure_ref",
                 "list_record_id", "list_district", "list_unit", "list_category", "match", "result"])
    C.write_csv(out / "annexure_parse_problems.csv", probs)
    C.write_csv(out / "district_table_check.csv", dist_all,
                ["assessment_year", "state", "table_district", "list_district", "match", "official_total", "list_total"]
                + [f"official_{c}" for c in C.ALL_CATS] + [f"list_{c}" for c in C.ALL_CATS]
                + ["table_flags", "table_ref", "result"])

    summ = C.summary_rows(ROOT, tc)
    conflict_ids = {r["record_id"] for r in recs if r["conflict_resolution"] == "UNRESOLVED"}
    states = sorted(set(lgd_states()) | {r["state_name"] for r in recs if r["state_name"]})
    dup, pair, dup_rows = C.duplicate_primaries(recs, summ)
    C.write_csv(out / "duplicate_primary_findings.csv", dup_rows,
                ["state", "assessment_year", "list_record_id", "list_district", "list_unit", "list_category",
                 "state_report_record_id", "state_report_unit", "state_report_category", "finding", "candidates"])
    S["duplicate_primaries"] = dict(collections.Counter(d for d in dup.values()))
    log(f"duplicate primaries {S['duplicate_primaries']}")
    sy = C.state_year(recs, summ, ann_all, dist_all, src, conflict_ids, states, dup)
    C.write_csv(aud / "independent_state_year_reconciliation.csv", sy,
                list(dict.fromkeys(k for r in sy for k in r)))
    S["state_year_recent"] = dict(collections.Counter(r["result"] for r in sy if r["cohort"] == "RECENT"))
    S["state_year_2017"] = dict(collections.Counter(r["result"] for r in sy if r["cohort"] == "HISTORICAL"))
    log(f"state-years {S['state_year_recent']}")

    dd, S["four_state_dedup"] = C.four_state_dedup(ROOT, recs)
    C.write_csv(aud / "four_state_dedup_verification.csv", dd, list(dict.fromkeys(k for r in dd for k in r)))
    log(f"four-state {S['four_state_dedup']}")

    cf = C.conflicts(recs, ann_all)
    # Assam 2025 and any other unit-level disagreement between official publications
    for a in ann_all:
        if a["result"] != "AGREE":
            cf.append({"conflict_group": f"ANNEXURE:{a['assessment_year']}:{a['state']}", "state": a["state"],
                       "assessment_year": a["assessment_year"], "district": a.get("list_district") or a.get("annexure_district"),
                       "unit": a.get("list_unit") or a.get("annexure_unit"), "record_id": a.get("list_record_id", ""),
                       "source_document": C.LIST_DOC[a["assessment_year"]],
                       "category_normalized": a.get("list_category", ""),
                       "national_compilation_annexure": (a.get("annexure_category") or "not named (=> not SC/C/OE)")
                       + (f" [{a['annexure_ref']}]" if a.get("annexure_ref") else ""),
                       "criteria_reference": a["result"]})
    C.write_csv(out / "source_conflicts.csv", cf, list(dict.fromkeys(k for r in cf for k in r)))

    h, S["historical_2017"] = C.historical(recs, tc)
    prev = {r["record_id"] for r in C.read_csv(ROOT / C.NAT / "training_candidate_labels.csv", ("record_id",))}
    S["historical_2017"]["any_2017_in_recent_training_candidates"] = any(
        rid in prev for rid in (r["record_id"] for r in recs if C.year(r) == 2017))
    C.write_csv(out / "historical_2017_check.csv", h)

    el, S["eligibility"] = C.eligibility(recs, src, ann_all, dist_all, sy, prev, dup, pair)
    C.write_csv(out / "verified_label_eligibility.csv", el)
    S["eligibility_by_category"] = {k: dict(v) for k, v in _by(el, "verified_eligibility", "category").items()}
    S["previous_training_candidates"] = len(prev)
    S["runtime_s"] = round(time.time() - t0, 1)
    S["ram_available_mib_end"] = guard.available()
    (out / "verification_summary.json").write_text(json.dumps(S, indent=1, default=str), encoding="utf-8")
    log(f"eligibility {S['eligibility']}")
    return 0


def _by(rows, a, b):
    d = collections.defaultdict(collections.Counter)
    for r in rows:
        d[r[a]][r[b]] += 1
    return d


if __name__ == "__main__":
    sys.exit(main())
