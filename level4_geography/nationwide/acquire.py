"""Acquisition of official LGD lists and Bharat Maps polygons for the states outside M7 (see config scope).

Reuses M7's Fetcher (allow-listed hosts, fixed pause, TLS verification on, every response stored unchanged with a
.meta.json, refusals recorded and never bypassed) with a separate checkpoint and raw folder. Resumable: a stored
response is never fetched again.
"""
from __future__ import annotations

import json
import re
import shutil
import urllib.parse
from pathlib import Path

from level4_geography.src.georef_registry import GeoRegistry
from level4_geography.src.official_boundary_sources import AccessRefused, Fetcher

LIST_FOR_TYPE = {"BLOCK": "blocks", "DISTRICT": "blocks", "VALLEY": "blocks", "ISLAND": "blocks", "UT": "blocks",
                 "TALUK": "subdistricts", "MANDAL": "subdistricts", "TEHSIL": "subdistricts", "REGION": "subdistricts",
                 "FIRKA": "subdistricts"}


def tag(name: str) -> str:
    return re.sub(r"[^A-Za-z]+", "_", name).strip("_")


def plan(cfg: dict, unit_types: dict, lgd_states: list, stored_districts: dict) -> dict:
    """Which LGD list each state needs and which layers; derived from the official unit types only."""
    by_state = {}
    for yr, m in unit_types.items():
        for st, t in m.items():
            by_state.setdefault(st, set()).add(t)
    out = {"lgd_lists": {}, "bm_block_states": [], "bm_district_states": [], "bm_subdistrict_karnataka_states": []}
    for s in lgd_states:
        name = s["stateNameEnglish"].strip()
        if name in cfg["m7_states"] or name not in by_state:
            continue
        kinds = sorted({LIST_FOR_TYPE[t] for t in by_state[name]})
        out["lgd_lists"][name] = {"state_code": s["stateCode"], "lists": kinds,
                                  "district_list_stored": s["stateCode"] in stored_districts}
        # Collect BM_BLOCK_2017 for all non-M7 states in the layer (needed for pending BLOCK coverage & TALUK/BLOCK states)
        out["bm_block_states"].append(name)
        out["bm_district_states"].append(name)
        if name == "Karnataka":
            out["bm_subdistrict_karnataka_states"].append(name)
    return out


def preflight(root: Path, cfg: dict) -> None:
    free = shutil.disk_usage(root).free / 1024 ** 3
    if free < cfg["resources"]["min_free_disk_gib"]:
        raise RuntimeError(f"disk {free:.1f} GiB free < {cfg['resources']['min_free_disk_gib']} GiB")


def run(root: Path, cfg: dict, unit_types: dict, log, max_requests: int | None = None) -> dict:
    preflight(root, cfg)
    raw = root / cfg["storage"]["raw_dir"]
    reg = GeoRegistry(root / cfg["storage"]["checkpoint"])
    f = Fetcher(cfg["network"], reg, raw, log)
    base, ep = cfg["lgd"]["base"], cfg["lgd"]["endpoints"]
    body, st = f.fetch("LGD:states", base + ep["states"], {}, "lgd/states.json")
    if body is None:
        raise AccessRefused(f"LGD stateList: {st}")
    states = json.loads(body)
    ddir = root / cfg["m7_inputs"]["nationwide_lgd_districts_dir"]
    stored = {int(p.stem.split("_")[1]): p for p in ddir.glob("state_*.json") if not p.name.endswith(".meta.json")}
    P = plan(cfg, unit_types, states, stored)
    (root / cfg["storage"]["audit_dir"]).mkdir(parents=True, exist_ok=True)
    (root / cfg["storage"]["audit_dir"] / "acquisition_plan.json").write_text(json.dumps(P, indent=1), encoding="utf-8")
    summary = {"lgd": {}, "bm": {}}
    n_req = 0
    for name, p in sorted(P["lgd_lists"].items()):
        code = p["state_code"]
        if p["district_list_stored"]:
            districts = json.loads(stored[code].read_text(encoding="utf-8"))
        else:
            b, st = f.fetch(f"LGD:districts:{code}", base + ep["districts"], {"stateCode": code},
                            f"lgd/districts/state_{code}.json")
            districts = json.loads(b) if b else []
            log(f"LGD districts {name} ({code}): {len(districts)} [{st}]")
        got = {}
        for d in districts:
            for kind in p["lists"]:
                b, st = f.fetch(f"LGD:{kind}:{d['districtCode']}", base + ep[kind], {"districtCode": d["districtCode"]},
                                f"lgd/{kind}/district_{d['districtCode']}.json")
                got[st] = got.get(st, 0) + 1
                n_req += st != "PRESENT_UNCHANGED"
                if max_requests and n_req >= max_requests:
                    return {"stopped": "max_requests", **summary}
        summary["lgd"][name] = {"districts": len(districts), "lists": p["lists"], "results": got}
        log(f"LGD {name}: {len(districts)} districts {p['lists']} {got}")
    bm_targets = [("BM_BLOCK_2017", P["bm_block_states"]), ("BM_DISTRICT_CURRENT", P["bm_district_states"])]
    if "BM_SUBDISTRICT_KARNATAKA" in cfg.get("boundary_layers", {}):
        bm_targets.append(("BM_SUBDISTRICT_KARNATAKA", P["bm_subdistrict_karnataka_states"]))
    for lid, states_for in bm_targets:
        L = cfg["boundary_layers"][lid]
        svc, n, fld = L["service"], L["layer"], L["state_field"]
        f.fetch(f"BM:{lid}:layer_metadata", f"{svc}/{n}?f=json", None, f"bharatmaps/{lid}/layer_metadata.json")
        f.fetch(f"BM:{lid}:service_metadata", f"{svc}?f=json", None, f"bharatmaps/{lid}/service_metadata.json")
        q = urllib.parse.urlencode({"where": "1=1", "outFields": fld, "returnDistinctValues": "true",
                                    "returnGeometry": "false", "f": "json"})
        b, st = f.fetch(f"BM:{lid}:distinct_states", f"{svc}/{n}/query?{q}", None, f"bharatmaps/{lid}/distinct_states.json")
        names = sorted({(x.get("attributes") or {}).get(fld) for x in (json.loads(b).get("features") or [])} - {None}) if b else []
        from level4_labels.nationwide.states import match_state
        layer_name = {}
        for v in names:
            m = match_state(v)
            alias = cfg.get("layer_state_aliases", {}).get(v.upper())
            if m or alias:
                layer_name.setdefault(m["name"] if m else alias, []).append(v)
        summary["bm"][lid] = {}
        for name in states_for:
            vals = layer_name.get(name, [])
            if not vals:
                summary["bm"][lid][name] = "STATE_NOT_IN_LAYER"
                log(f"{lid} {name}: state not in layer's distinct values")
                continue
            where = " OR ".join(f"{fld} = '{v}'" for v in vals)
            rel = f"bharatmaps/{lid}/{tag(name)}"
            q = urllib.parse.urlencode({"where": where, "returnIdsOnly": "true", "f": "json"})
            b, st = f.fetch(f"BM:{lid}:{tag(name)}:ids", f"{svc}/{n}/query?{q}", None, f"{rel}/object_ids.json")
            ids = sorted(json.loads(b).get("objectIds") or []) if b else []
            per = int(cfg["ids_per_request"])
            res = {}
            for i in range(0, len(ids), per):
                chunk = ids[i:i + per]
                q = urllib.parse.urlencode({"objectIds": ",".join(map(str, chunk)), "outFields": "*",
                                            "returnGeometry": "true", "f": "json"})
                _, st = f.fetch(f"BM:{lid}:{tag(name)}:{chunk[0]}-{chunk[-1]}", f"{svc}/{n}/query?{q}", None,
                                f"{rel}/features_{chunk[0]:07d}_{chunk[-1]:07d}.json")
                res[st] = res.get(st, 0) + 1
            summary["bm"][lid][name] = {"layer_values": vals, "features": len(ids), "pages": res}
            log(f"{lid} {name}: {len(ids)} features {res}")
    reg.close()
    return summary
