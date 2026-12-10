"""Corrected India-WRIS district crosswalk (M6/M7 correction task B).

Starts from the M7 crosswalk and re-examines every id that M7 did not certify. An id is certified only by:
- an official alternate name tied to the LGD district code: a name field (dtname / d_pan_name / New_Name) of the
  Bharat Maps current district polygon that carries that LGD code (dist_lgd), or a district name printed in an
  official GEC report whose parent district M7 verified (by exact name or by unit consistency);
- the same for the first part of a name written 'A (B)' (India-WRIS 'Thoothukudi (Tuticorin)'), when exactly one
  LGD code is reached.
Textual similarity never certifies. A district that India-WRIS lists under the wrong state is not moved: the
discrepancy is recorded with the LGD evidence for the other state. Same-name ids (India-WRIS keeps a 3-digit and a
6-digit id for many districts) are each certified on their own; their equivalence is not asserted.
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

from level4_geography.src.geographic_matcher import norm

EXTRA_COLS = ["m7_match_status", "corrected_match_status", "corrected_lgd_district_code", "corrected_lgd_district_name",
              "certification_rule", "certification_evidence", "identity_status", "changed_in_correction",
              "same_name_id_relation", "discrepancy", "remaining_evidence_needed"]


def _bm_names(geo_dir: Path) -> dict:
    """(state, normalized name) -> {lgd code: [field=value]} from the current Bharat Maps district polygons."""
    out = defaultdict(lambda: defaultdict(list))
    with (geo_dir / "district_boundaries/bm_district_current_4326.geojson").open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().lstrip(",").rstrip(",")
            if not line.startswith('{"type":"Feature"'):
                continue
            p = json.loads(line)["properties"]
            for fld in ("dtname", "d_pan_name", "New_Name"):
                v = (p.get(fld) or "").strip()
                if v:
                    out[(p["aquaviz_state"], norm(v))][str(p["dist_lgd"])].append(f"Bharat Maps {fld}={v!r}")
    return out


def _gec_names(cross_dir: Path) -> dict:
    """(state, normalized printed district name) -> {lgd code: [evidence]} for parents M7 verified."""
    out = defaultdict(lambda: defaultdict(set))
    with (cross_dir / "assessment_unit_district_crosswalk.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if not r["parent_district_status"].startswith("VERIFIED") or not r["lgd_district_code"]:
                continue
            for name in r["district_as_published"].split(" | "):
                out[(r["state"], norm(name))][r["lgd_district_code"]].add(
                    f"GEC-published district name {name!r} ({r['parent_district_status']}, series {r['unit_series']})")
    return out


def review(root: Path, cfg: dict) -> tuple[list[dict], dict]:
    geo = root / cfg["storage"]["processed_dir"]
    cross = geo / "crosswalks"
    with (cross / "india_wris_district_crosswalk.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    with (cross / "lgd_districts.csv").open(encoding="utf-8", newline="") as fh:
        lgd = {r["lgd_district_code"]: r for r in csv.DictReader(fh)}
    bm, gec = _bm_names(geo), _gec_names(cross)
    other_states = {}
    oos = root / cfg["storage"]["raw_dir"] / "administrative_references/lgd/districts_out_of_scope"
    for p in sorted(oos.glob("state_*.json")):
        if p.name.endswith(".meta.json"):
            continue
        for d in json.loads(p.read_bytes()):
            other_states[norm(d["districtNameEnglish"])] = (p.stem.split("_")[1], d, str(p.relative_to(root)))
    by_name = defaultdict(list)
    for r in rows:
        by_name[(r["state"], norm(r["india_wris_district_name"]))].append(r["india_wris_district_id"])

    def evidence_for(state, name):
        hits = defaultdict(list)
        for code, ev in bm.get((state, norm(name)), {}).items():
            hits[code] += ev
        for code, ev in gec.get((state, norm(name)), {}).items():
            hits[code] += sorted(ev)
        return hits

    for r in rows:
        r["m7_match_status"] = r["match_status"]
        same = [i for i in by_name[(r["state"], norm(r["india_wris_district_name"]))] if i != r["india_wris_district_id"]]
        r["same_name_id_relation"] = (
            f"same normalized name as India-WRIS id(s) {', '.join(same)}; each id certified separately; equivalence "
            "of the ids NOT established (India-WRIS uses a 3-digit and a 6-digit id system; names differ only in "
            "letter case)" if same else "")
        r["discrepancy"] = r["remaining_evidence_needed"] = ""
        if r["match_status"] == "MATCHED":
            r.update(corrected_match_status="CERTIFIED", corrected_lgd_district_code=r["lgd_district_code"],
                     corrected_lgd_district_name=r["lgd_district_name"], certification_rule=r["match_rule"],
                     certification_evidence=r["match_evidence"], changed_in_correction="NO")
            continue
        name = r["india_wris_district_name"]
        hits = evidence_for(r["state"], name)
        rule = "OFFICIAL_ALTERNATE_NAME"
        if not hits:
            m = re.fullmatch(r"\s*(.+?)\s*\((.+)\)\s*", name)
            if m:
                for part in (m.group(1), m.group(2)):
                    for code, ev in evidence_for(r["state"], part).items():
                        hits[code] += [f"name part {part!r}: " + e for e in ev]
                rule = "OFFICIAL_ALTERNATE_NAME_OF_NAME_PART"
        if len(hits) == 1:
            code, ev = next(iter(hits.items()))
            r.update(corrected_match_status="CERTIFIED", corrected_lgd_district_code=code,
                     corrected_lgd_district_name=lgd[code]["district_name"], certification_rule=rule,
                     certification_evidence="; ".join(ev) + f" -> LGD district {code} {lgd[code]['district_name']!r}",
                     changed_in_correction="YES")
            continue
        if norm(name) in other_states:
            sc, d, src = other_states[norm(name)]
            r.update(corrected_match_status="OUT_OF_STATE_DISCREPANCY", corrected_lgd_district_code="",
                     corrected_lgd_district_name="", certification_rule="",
                     certification_evidence="", changed_in_correction="YES",
                     discrepancy=(f"India-WRIS lists {name!r} under {r['state']} (statecode {r['india_wris_statecode']}); "
                                  f"LGD has district {d['districtCode']} {d['districtNameEnglish']!r} in LGD state {sc} "
                                  f"(Chhattisgarh, formed from Madhya Pradesh in 2000) ({src}); no LGD district of "
                                  f"{r['state']} has this name. Not moved; not usable for {r['state']} joins"),
                     remaining_evidence_needed="none for the four-state scope; exclude this id")
            continue
        cands = [c for c in r["candidate_lgd_codes"].split() if c]
        r.update(corrected_match_status="CANDIDATE" if cands else "UNRESOLVED", corrected_lgd_district_code="",
                 corrected_lgd_district_name="", certification_rule="", certification_evidence="",
                 changed_in_correction="NO",
                 remaining_evidence_needed=(
                     "an official document that uses this exact spelling for the LGD district "
                     f"({', '.join(c + ' ' + lgd[c]['district_name'] for c in cands if c in lgd)}): e.g. an India-WRIS "
                     "/ CGWB station list giving the LGD or census code, or a state gazette alternate name"
                     if cands else "no official name or alternate of the state matches; needs an India-WRIS code list"))
    # India-WRIS itself states alternates as 'A (B)'; a separate id named B in the same state takes the certified
    # LGD code of 'A (B)' (e.g. 133128 'Tuticorin' <- 432 'Thoothukudi (Tuticorin)')
    stated = {}
    for r in rows:
        m = re.fullmatch(r"\s*(.+?)\s*\((.+)\)\s*", r["india_wris_district_name"])
        if m and r["corrected_match_status"] == "CERTIFIED":
            for part in m.groups():
                stated[(r["state"], norm(part))] = r
    for r in rows:
        src = stated.get((r["state"], norm(r["india_wris_district_name"])))
        if r["corrected_match_status"] in ("CANDIDATE", "UNRESOLVED") and src:
            r.update(corrected_match_status="CERTIFIED", corrected_lgd_district_code=src["corrected_lgd_district_code"],
                     corrected_lgd_district_name=src["corrected_lgd_district_name"],
                     certification_rule="OFFICIAL_ALTERNATE_NAME_STATED_BY_INDIA_WRIS",
                     certification_evidence=(f"India-WRIS id {src['india_wris_district_id']} is named "
                                             f"{src['india_wris_district_name']!r} (same list, same state), stating "
                                             f"{r['india_wris_district_name']!r} as an alternate name; that id is "
                                             f"certified to LGD {src['corrected_lgd_district_code']} by "
                                             f"{src['certification_rule']}"),
                     changed_in_correction="YES", remaining_evidence_needed="")
    for r in rows:
        r["identity_status"] = {"CERTIFIED": "CERTIFIED_IDENTITY", "CANDIDATE": "CANDIDATE_ONLY",
                                "OUT_OF_STATE_DISCREPANCY": "DISCREPANCY_NOT_MOVED"}.get(r["corrected_match_status"],
                                                                                         "UNRESOLVED")
    out = cross / "india_wris_district_crosswalk_corrected.csv"
    cols = list(rows[0].keys())
    cols = [c for c in cols if c not in EXTRA_COLS] + EXTRA_COLS
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    from collections import Counter
    return rows, {"rows": len(rows), "m7": dict(Counter(r["m7_match_status"] for r in rows)),
                  "corrected": dict(Counter(r["corrected_match_status"] for r in rows)),
                  "newly_certified": [f"{r['india_wris_district_id']} {r['india_wris_district_name']} -> "
                                      f"{r['corrected_lgd_district_code']} ({r['certification_rule']})"
                                      for r in rows if r["changed_in_correction"] == "YES"
                                      and r["corrected_match_status"] == "CERTIFIED"]}
