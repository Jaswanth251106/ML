"""Official district reference (LGD codes + official alternate spellings) and the India-WRIS district crosswalk.

The India-WRIS registry is read from the groundwater collector's archived master_districts responses (files only;
the collector's SQLite checkpoint is never opened). Nothing in the registry is edited.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .geographic_matcher import CERTIFIED_RULES, Reference, loose, norm

CONFIDENCE = {"EXACT_NAME_SAME_PARENT": "HIGH", "OFFICIAL_ALTERNATE_NAME": "HIGH", "CANDIDATE_REVIEW": "LOW"}


def review_status(m: dict) -> str:
    if m["status"] == "MATCHED" and m["rule"] in CERTIFIED_RULES:
        return "ACCEPTED_BY_RULE"
    if m["status"] == "CANDIDATE":
        return "MANUAL_REVIEW_REQUIRED"
    return "UNRESOLVED"


def build_district_reference(cfg: dict, lgd: dict, layers: dict) -> dict:
    """state name -> Reference of LGD districts, with alternate official spellings from the boundary layers."""
    codes = {s["stateNameEnglish"].strip().upper(): s["stateCode"] for s in lgd["states"]}
    refs = {}
    for s in cfg["states"]:
        sc = codes[s["name"].upper()]
        ref = Reference()
        for d in lgd["districts"].get(sc, []):
            ref.add(d["districtCode"], d["districtNameEnglish"].strip(), parent=s["name"],
                    extra={"census2011": (d.get("census2011Code") or "").strip(),
                           "census2001": (d.get("census2001Code") or "").strip(),
                           "local_name": (d.get("districtNameLocal") or "").strip(), "lgd_state_code": sc})
        refs[s["name"]] = ref
    # official alternate spellings attached to an LGD code inside the boundary layers
    alt_fields = {"BM_DISTRICT_CURRENT": [("dist_lgd", "dtname"), ("dist_lgd", "New_Name")],
                  "BM_DISTRICT_2017": [("Dist_LGD", "dtname")],
                  "BM_BLOCK_2017": [("Dist_LGD", "district")]}
    for lid, pairs in alt_fields.items():
        for state, feats in layers.get(lid, {}).items():
            ref = refs.get(state)
            for f in feats:
                for code_f, name_f in pairs:
                    code, name = f["attributes"].get(code_f), f["attributes"].get(name_f)
                    if ref and code in ref.entities and name and str(name).strip():
                        ref.add_alt(code, str(name).strip(), f"Bharat Maps {lid}.{name_f}")
    return refs


def read_india_wris_districts(cfg: dict, root: Path) -> list[dict]:
    """Latest archived master_districts response per state code (GWATERLVL registry)."""
    d = root / cfg["inputs"]["india_wris_master_districts_dir"]
    latest = {}
    for meta_p in d.rglob("*.meta.json"):
        m = json.loads(meta_p.read_text(encoding="utf-8"))
        sc = (m.get("request", {}).get("json_body") or {}).get("statecode")
        if m.get("http_status") != 200 or sc is None:
            continue
        if sc not in latest or m["received_utc"] > latest[sc][0]["received_utc"]:
            latest[sc] = (m, meta_p)
    rows = []
    for s in cfg["states"]:
        if s["india_wris_statecode"] not in latest:
            rows.append({"state": s["name"], "missing": True})
            continue
        m, meta_p = latest[s["india_wris_statecode"]]
        body_p = meta_p.with_name(meta_p.name.replace(".meta.json", ".body"))
        body = body_p.read_bytes()
        if hashlib.sha256(body).hexdigest() != m.get("body_sha256"):
            raise ValueError(f"India-WRIS archive {body_p} does not match its recorded sha256")
        for r in json.loads(body).get("data") or []:
            rows.append({"state": s["name"], "statecode": s["india_wris_statecode"], "district_id": str(r["district_id"]),
                         "district_name": r["districtname"], "dataset_code": r.get("datasetcode") or m.get("dataset_code"),
                         "source_file": body_p.relative_to(root).as_posix(), "source_sha256": m["body_sha256"],
                         "received_utc": m["received_utc"], "source_url": m.get("final_url")})
    return rows


def read_request_aliases(root: Path) -> list[dict]:
    p = root / "config" / "groundwater_request_aliases.json"
    if not p.is_file():
        return []
    return json.loads(p.read_text(encoding="utf-8")).get("aliases", [])


def alt_names(ref: Reference, code) -> str:
    e = ref.entities[code]
    return " | ".join(f"{a} [{'; '.join(sorted(set(s)))}]" for a, s in sorted(e["alts"].items()) if a != e["name"])


def build_wris_crosswalk(cfg: dict, refs: dict, wris: list[dict], aliases: list[dict], lgd_retrieved: str) -> list[dict]:
    same_name = defaultdict(list)
    for w in wris:
        if not w.get("missing"):
            same_name[(w["state"], loose(w["district_name"]))].append(w["district_id"])
    out = []
    for w in wris:
        if w.get("missing"):
            out.append({"state": w["state"], "match_status": "UNRESOLVED",
                        "match_evidence": "no archived India-WRIS district list for this state"})
            continue
        ref = refs[w["state"]]
        m = ref.match(w["district_name"])
        code = m["ids"][0] if m["status"] == "MATCHED" else ""
        e = ref.entities.get(code) if code != "" else None
        twins = [i for i in same_name[(w["state"], loose(w["district_name"]))] if i != w["district_id"]]
        alias_ev = [a for a in aliases if a.get("state") == w["state"] and w["district_name"] in a.get("district_variants", [])]
        out.append({
            "state": w["state"], "india_wris_statecode": w["statecode"], "india_wris_district_id": w["district_id"],
            "india_wris_district_name": w["district_name"], "india_wris_dataset_code": w["dataset_code"],
            "lgd_state_code": e["extra"]["lgd_state_code"] if e else "",
            "lgd_district_code": code, "lgd_district_name": e["name"] if e else "",
            "census2011_district_code": e["extra"]["census2011"] if e else "",
            "alternate_official_names": alt_names(ref, code) if e else "",
            "validity": f"current LGD (retrieved {lgd_retrieved}); India-WRIS list received {w['received_utc']}; "
                        "historical validity not established",
            "match_rule": m["rule"] or "", "match_status": m["status"], "match_confidence": CONFIDENCE.get(m["rule"], "NONE")
            if m["status"] in ("MATCHED", "CANDIDATE") else "NONE",
            "match_evidence": m["evidence"],
            "candidate_lgd_codes": " ".join(map(str, m["ids"])) if m["status"] != "MATCHED" else "",
            "candidate_lgd_names": " | ".join(ref.entities[i]["name"] for i in m["ids"]) if m["status"] != "MATCHED" else "",
            "other_wris_ids_same_name": " ".join(twins),
            "same_name_ids_request_equivalence": (
                "; ".join(f"{a['status']} alias {a.get('district_variants')} ({a.get('agency')})" for a in alias_ev)
                if alias_ev else ("UNVERIFIED: separate India-WRIS ids with the same name (case/spacing may differ); "
                                  "not merged" if twins else "")),
            "review_status": review_status(m),
            "india_wris_source_file": w["source_file"], "india_wris_source_sha256": w["source_sha256"],
            "india_wris_source_url": w["source_url"]})
    return out
