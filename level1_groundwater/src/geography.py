"""State/UT, district and agency discovery from India-WRIS master endpoints, with provenance.

Every registry row keeps the source's own name, the source identifier, the evidence attempt (archived
response) and a validation status. Names are never merged across identifiers: two district IDs with
the same name are kept as two rows and reported as aliases. The registry is complete only when every
discovered state has a district list and every district an agency list; otherwise it is reported
INCOMPLETE, never as nationwide coverage.

Legacy basis: pilot ``geo_registry`` / ``agency_registry`` (M1 components C08, C09), rewritten to
archive the raw discovery responses and to fail loudly instead of silently dropping districts.

Revision 4 (Codex re-verification, geographic whitespace): request triples are the exact source
spellings. A spelling with surrounding whitespace cannot be sent as its own request (the request
validator refuses padded names), and trimming it would assume an equivalence nobody has verified.
Such a row is therefore never stripped or merged here: it is returned by ``unrepresentable_rows``
and reported as UNRESOLVED coverage, unless a VERIFIED alias with archived evidence maps it to a
sendable spelling (decided by the planner).
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from . import api_contract as ac
from .checkpoint import Checkpoint, utc_now
from .request_planner import Pair

SRC_MASTER = "INDIA_WRIS_MASTER_API"
SRC_LEGACY = "LEGACY_PILOT_SNAPSHOT"


def canonical(name: str) -> str:
    """Whitespace-normalised name for display and matching hints only (never an identity)."""
    return " ".join(str(name).split())


def representable(*names: str) -> bool:
    """True when every name can be sent exactly as the source spells it (non-empty, no surrounding whitespace)."""
    return all(isinstance(n, str) and n and n == n.strip() for n in names)


def _get(d: dict, *names: str) -> Any:
    low = {k.lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in low:
            return low[n.lower()]
    return None


class DiscoveryError(RuntimeError):
    pass


def _master_records(res, what: str, allow_empty: bool = False) -> list[dict]:
    if allow_empty and res.cls.kind == ac.EMPTY:
        return []
    if res.cls.kind != ac.OK:
        raise DiscoveryError(f"{what}: {res.cls.kind} {res.cls.detail or res.cls.api_message}")
    return res.cls.records or []


def discover_states(client, cp: Checkpoint, run_id: int) -> list[dict]:
    res = client.master("states", ac.master_payload_states(client.cfg.dataset_code))
    recs = _master_records(res, "StateList")
    out = []
    with cp.tx() as c:
        for r in recs:
            code, name = _get(r, "statecode", "stateCode", "state_code"), _get(r, "state", "stateName", "statename")
            if code is None or not name:
                raise DiscoveryError(f"StateList record without code/name: {r}")
            c.execute("INSERT OR IGNORE INTO geo_states VALUES (?,?,?,?,?,?,?)",
                      (str(code), str(name), canonical(name), SRC_MASTER, res.archived.uid,
                       "VERIFIED_MASTER_API", utc_now()))
            out.append({"state_code": str(code), "state_name": str(name)})
    return out


def discover_districts(client, cp: Checkpoint, run_id: int, state_code: str, state_name: str) -> list[dict]:
    res = client.master("districts", ac.master_payload_districts(client.cfg.dataset_code, state_code))
    recs = _master_records(res, f"getDistrictbyState({state_name})")
    out = []
    with cp.tx() as c:
        for r in recs:
            did, dname = _get(r, "district_id", "districtId", "districtcode"), _get(r, "districtname", "districtName", "district")
            if did is None or not dname:
                raise DiscoveryError(f"district record without id/name: {r}")
            status = "VERIFIED_MASTER_API" if str(dname) == str(dname).strip() else "VERIFIED_MASTER_API_NAME_HAS_WHITESPACE"
            c.execute("INSERT OR IGNORE INTO geo_districts VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (str(state_code), state_name, str(did), str(dname), canonical(dname), None, SRC_MASTER,
                       res.archived.uid, status, utc_now()))
            out.append({"district_id": str(did), "district_name": str(dname)})
        _update_aliases(c, state_code)
    return out


def _update_aliases(c, state_code: str) -> None:
    rows = c.execute("SELECT district_id, district_name_canonical FROM geo_districts WHERE state_code=? AND registry_source=?",
                     (state_code, SRC_MASTER)).fetchall()
    by_name: dict[str, list[str]] = {}
    for did, cname in rows:
        by_name.setdefault(cname.upper(), []).append(did)
    for ids in by_name.values():
        if len(ids) > 1:
            for did in ids:
                c.execute("UPDATE geo_districts SET aliases=? WHERE state_code=? AND district_id=? AND registry_source=?",
                          (";".join(i for i in sorted(ids) if i != did), state_code, did, SRC_MASTER))


def discover_agencies(client, cp: Checkpoint, run_id: int, state_name: str, district_id: str,
                      district_name: str) -> list[dict]:
    res = client.master("agencies", ac.master_payload_agencies(client.cfg.dataset_code, district_id))
    # a district with no agency is a documented no-data envelope, not an error; it stays without agency rows
    # and therefore keeps the registry INCOMPLETE (reported, never silently treated as covered)
    recs = _master_records(res, f"AgencyListInAnyCase({district_name})", allow_empty=True)
    out = []
    with cp.tx() as c:
        for r in recs:
            aname, aid = _get(r, "agencyname", "agencyName"), _get(r, "agencyid", "agencyId")
            if not aname:
                raise DiscoveryError(f"agency record without a name for district {district_name} ({district_id}): {r}")
            c.execute("INSERT OR IGNORE INTO geo_agencies VALUES (?,?,?,?,?,?,?,?,?)",
                      (state_name, district_name, str(district_id), None if aid is None else str(aid), str(aname),
                       SRC_MASTER, res.archived.uid, "VERIFIED_MASTER_API", utc_now()))
            out.append({"agency_id": aid, "agency_name": str(aname)})
    return out


def import_legacy_pairs(cp: Checkpoint, csv_path: Path) -> int:
    """Import the legacy pilot's (state, district, agency) snapshot read-only, marked LEGACY_UNVERIFIED.

    Names are stored exactly as the snapshot spells them (Revision 4): a padded spelling is reported
    as unresolved by the planner instead of being trimmed on import.
    """
    n = 0
    with open(csv_path, newline="", encoding="utf-8-sig") as f, cp.tx() as c:
        for r in csv.DictReader(f):
            for did in (r.get("source_district_ids") or "").split(";"):
                cur = c.execute("INSERT OR IGNORE INTO geo_agencies VALUES (?,?,?,?,?,?,?,?,?)",
                                (r["state_name"], r["district_name"], did.strip() or "UNKNOWN",
                                 r.get("agency_id"), r["agency_name"], SRC_LEGACY, None,
                                 "LEGACY_UNVERIFIED", utc_now()))
                n += cur.rowcount
    return n


def _agency_rows(cp: Checkpoint, include_unverified: bool) -> list:
    sql = ("SELECT state_name_source, district_name_source, district_id, agency_name_source, validation_status "
           "FROM geo_agencies")
    if not include_unverified:
        sql += " WHERE validation_status LIKE 'VERIFIED%'"
    return cp.con.execute(sql + " ORDER BY 1,2,3,4").fetchall()


def pairs(cp: Checkpoint, include_unverified: bool = False) -> list[Pair]:
    """Distinct (state, district, agency) request triples, exactly as the source spells them.

    Never stripped or merged (Revision 4). Rows whose spelling cannot be sent exactly are left out
    here and returned by ``unrepresentable_rows`` instead, so they are reported, not dropped.
    """
    return sorted({Pair(s, d, a) for s, d, _, a, _ in _agency_rows(cp, include_unverified) if representable(s, d, a)},
                  key=lambda p: (p.state, p.district, p.agency))


def unrepresentable_rows(cp: Checkpoint, include_unverified: bool = False) -> list[dict]:
    """Registry rows whose source spelling has surrounding whitespace (cannot be sent as a separate request)."""
    return [{"state_name_source": s, "district_name_source": d, "district_id": did, "agency_name_source": a,
             "validation_status": vs}
            for s, d, did, a, vs in _agency_rows(cp, include_unverified) if not representable(s, d, a)]


UNRESOLVED_WHITESPACE_REASON = ("source spelling has surrounding whitespace: it cannot be sent as a separate request "
                                "(padded names are refused) and no VERIFIED alias with archived evidence shows that a "
                                "trimmed spelling returns the same data; not requested, coverage UNRESOLVED")


def variant_notes(cp: Checkpoint, include_unverified: bool = False) -> list[dict]:
    """Registry rows that become the same or similar requests. Reported, never resolved silently.

    The data API takes names, not IDs, so:
    - two source district IDs with the same exact name become one request (the API cannot be asked
      for one ID only). Whether it returns both districts' data is UNVERIFIED;
    - a spelling with surrounding whitespace is not requested at all: it is UNRESOLVED unless a
      VERIFIED alias maps it (see the planner's ``unresolved_geographic_variants``);
    - names differing in letter case or internal whitespace are separate requests unless a
      VERIFIED alias covers them (see ``request_planner.AliasMap``).
    """
    by_request: dict[tuple, list] = {}
    by_fold: dict[tuple, set] = {}
    notes = []
    for s, d, did, a, vs in _agency_rows(cp, include_unverified):
        if not representable(s, d, a):
            notes.append({"request": None, "kind": "WHITESPACE_VARIANT", "district_ids": [did],
                          "source_names": [s, d, a], "status": f"UNRESOLVED: {UNRESOLVED_WHITESPACE_REASON}"})
            continue
        key = (s, d, a)
        by_request.setdefault(key, []).append({"district_id": did, "validation_status": vs})
        by_fold.setdefault(tuple(" ".join(x.split()).casefold() for x in key), set()).add(key)
    for key, rows in sorted(by_request.items()):
        ids = sorted({r["district_id"] for r in rows})
        if len(ids) > 1:
            notes.append({"request": "|".join(key), "kind": "SHARED_NAME_MULTIPLE_DISTRICT_IDS", "district_ids": ids,
                          "status": "UNVERIFIED: one name-based request covers all IDs"})
    for fold, keys in sorted(by_fold.items()):
        if len(keys) > 1:
            notes.append({"request": sorted("|".join(k) for k in keys), "kind": "CASE_VARIANTS",
                          "status": "requested separately unless a VERIFIED alias applies"})
    return notes


def registry_summary(cp: Checkpoint) -> dict:
    con = cp.con
    states = con.execute("SELECT COUNT(*) FROM geo_states WHERE registry_source=?", (SRC_MASTER,)).fetchone()[0]
    states_with_districts = con.execute("SELECT COUNT(DISTINCT state_code) FROM geo_districts WHERE registry_source=?",
                                        (SRC_MASTER,)).fetchone()[0]
    districts = con.execute("SELECT COUNT(*) FROM geo_districts WHERE registry_source=?", (SRC_MASTER,)).fetchone()[0]
    districts_with_agencies = con.execute(
        "SELECT COUNT(DISTINCT district_id) FROM geo_agencies WHERE registry_source=?", (SRC_MASTER,)).fetchone()[0]
    verified_pairs = len(pairs(cp))
    legacy_pairs = con.execute("SELECT COUNT(*) FROM geo_agencies WHERE registry_source=?", (SRC_LEGACY,)).fetchone()[0]
    aliases = con.execute("SELECT COUNT(*) FROM geo_districts WHERE aliases IS NOT NULL").fetchone()[0]
    unresolved = unrepresentable_rows(cp)
    complete = states > 0 and states_with_districts == states and districts > 0 and districts_with_agencies == districts
    status = "INCOMPLETE" if not complete else ("COMPLETE_WITH_UNRESOLVED_SPELLINGS" if unresolved else "COMPLETE")
    return {"states_discovered": states, "states_with_district_lists": states_with_districts,
            "districts_discovered": districts, "districts_with_agency_lists": districts_with_agencies,
            "verified_request_triples": verified_pairs, "legacy_unverified_rows": legacy_pairs,
            "district_rows_sharing_a_name": aliases,
            "unresolved_source_spellings": len(unresolved),
            "unresolved_source_spelling_rows": unresolved[:50],
            "registry_status": status}
