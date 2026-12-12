"""NWDP CKAN catalogue: retrieval, immutable snapshot, per-resource classification and download selection.

Classification uses only the portal's own metadata (package name and extras, resource name). It never decides
coverage: that is established later from the observations actually present in the downloaded files.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .checkpoint import NwdpCheckpoint, utc_now
from .settings import Settings

STATES_UTS = [
    "Andaman And Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra And Nagar Haveli And Daman And Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu And Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal"]
ALIASES = {"orissa": "Odisha", "pondicherry": "Puducherry", "tamilnadu": "Tamil Nadu", "upgw": "Uttar Pradesh",
           "uttaranchal": "Uttarakhand", "nct of delhi": "Delhi", "andaman & nicobar": "Andaman And Nicobar Islands",
           "jammu & kashmir": "Jammu And Kashmir"}
STATE_CODES = {"_an_": "Andaman And Nicobar Islands", "_ap_": "Andhra Pradesh", "_ar_": "Arunachal Pradesh",
               "_as_": "Assam", "_br_": "Bihar", "_ch_": "Chandigarh", "_cg_": "Chhattisgarh", "_ct_": "Chhattisgarh",
               "_dl_": "Delhi", "_ga_": "Goa", "_gj_": "Gujarat", "_hr_": "Haryana", "_hp_": "Himachal Pradesh",
               "_jk_": "Jammu And Kashmir", "_jh_": "Jharkhand", "_ka_": "Karnataka", "_kl_": "Kerala",
               "_mp_": "Madhya Pradesh", "_mh_": "Maharashtra", "_mn_": "Manipur", "_ml_": "Meghalaya",
               "_mz_": "Mizoram", "_nl_": "Nagaland", "_od_": "Odisha", "_or_": "Odisha", "_py_": "Puducherry",
               "_pb_": "Punjab", "_rj_": "Rajasthan", "_sk_": "Sikkim", "_tn_": "Tamil Nadu", "_tg_": "Telangana",
               "_ts_": "Telangana", "_tr_": "Tripura", "_up_": "Uttar Pradesh", "_uk_": "Uttarakhand",
               "_ut_": "Uttarakhand", "_wb_": "West Bengal"}

GW_PACKAGE = re.compile(r"(ground-water-level|^gwl-|well-water-level|ground-water-telemetry|ground-water-manual|^andhra-pradesh-gw-sf$)")
RAIN_PACKAGE = re.compile(r"rainfall")
PERIOD = [re.compile(r"\((\d{4})\s*-\s*(\d{4})\)"), re.compile(r"[_ ](\d{4})[_\- ]+(\d{4})(?:\D|$)"),
          re.compile(r"\((\d{4})\)")]


def norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("_", " ").replace("-", " ")).strip().lower()


def state_hint(*texts: str) -> str | None:
    joined = " " + " | ".join(norm(t) for t in texts if t) + " "
    best = None
    for s in STATES_UTS:
        if f" {s.lower()} " in joined.replace("|", " ") and (best is None or len(s) > len(best)):
            best = s
    if best:
        return best
    for a, s in ALIASES.items():
        if f" {a} " in joined.replace("|", " "):
            return s
    raw = "_" + "_".join(t.lower() for t in texts if t) + "_"
    raw = re.sub(r"[^a-z0-9]+", "_", raw)
    for code, s in STATE_CODES.items():
        if code in raw:
            return s
    return None


def period(text: str) -> tuple[int | None, int | None]:
    for rx in PERIOD:
        m = rx.search(text or "")
        if m:
            ys = [int(g) for g in m.groups()]
            if all(1900 <= y <= 2100 for y in ys):
                return (ys[0], ys[-1]) if len(ys) > 1 else (ys[0], ys[0])
    return None, None


def extras(pkg: dict) -> dict:
    return {str(e.get("key", "")).strip(): str(e.get("value", "")).strip() for e in pkg.get("extras", []) or []}


def mode_freq_from_text(text: str) -> tuple[str | None, str | None]:
    """Mode and frequency as stated in a resource name or value-column header (None when not stated)."""
    t = (text or "").lower().replace("_", " ")
    mode = "Telemetry" if re.search(r"\btel(emetry|emetric)?\b", t) else "Manual" if "manual" in t else None
    freq = None
    for pat, f in ((r"\b(6|six) ?hourly\b", "Six Hourly"), (r"\bhourly\b", "Hourly"), (r"\bdaily\b", "Daily"),
                   (r"\bweekly\b", "Weekly"), (r"\bmonthly\b", "Monthly"), (r"\bquarterly\b", "Quarterly")):
        if re.search(pat, t):
            freq = f
            break
    return mode, freq


def classify(pkg: dict, res: dict, cfg: Settings) -> dict:
    """Metadata-only classification of one resource, with the reason for (non-)selection."""
    name, rname = pkg["name"], res.get("name") or ""
    ex = extras(pkg)
    low = f"{name} {rname}".lower()
    kind = None
    if GW_PACKAGE.search(name):
        kind = "groundwater"
    elif RAIN_PACKAGE.search(name) or "rainfall" in rname.lower():
        kind = "rainfall"
    excluded = [k for k in cfg.raw["selection"]["exclude_resource_keywords"] if k in low]
    unit = ex.get("Unit") or None
    freq = (ex.get("Frequency") or "").strip() or None
    mode = (ex.get("Mode of Acquisition") or "").strip() or None
    notes = []
    rmode, rfreq = mode_freq_from_text(rname)                    # the resource's own name wins over package extras
    if rmode and rmode != mode:
        notes.append(f"mode from resource name {rmode!r} (package metadata says {mode!r})")
        mode = rmode
    if rfreq and rfreq != freq:
        notes.append(f"frequency from resource name {rfreq!r} (package metadata says {freq!r})")
        freq = rfreq
    p0, p1 = period(rname)
    if p0 is None:
        p0, p1 = period(res.get("url", "").rsplit("/", 1)[-1])
    st = state_hint(rname, res.get("url", "").rsplit("/", 1)[-1], pkg.get("title", ""), name)
    imd = name == "rainfall-daily-imd"
    if kind == "groundwater":
        obs = f"GWL_{(mode or 'UNKNOWN_MODE').upper()}"
        agg = "STATION"
    elif kind == "rainfall":
        obs = "RAINFALL_DISTRICT_IMD" if imd else f"RAINFALL_STATION_{(mode or 'UNKNOWN_MODE').upper()}"
        agg = "DISTRICT_AGGREGATE_IMD" if imd else "STATION"
    else:
        obs, agg = None, None
    reasons, selected = [], True
    if kind is None:
        selected = False
        reasons.append("not a groundwater-level or rainfall dataset")
    if excluded:
        selected = False
        reasons.append(f"other parameter ({', '.join(excluded)})")
    if kind == "rainfall" and unit not in (None, "", "mm"):
        selected = False
        reasons.append(f"declared unit {unit!r} is not a rainfall depth")
    if kind == "groundwater" and unit not in (None, "", "m"):
        selected = False
        reasons.append(f"declared unit {unit!r} is not a groundwater level")
    if (res.get("format") or "").upper() != "CSV":
        selected = False
        reasons.append(f"format {res.get('format')!r} is not CSV")
    if p1 is not None and p1 < cfg.target_start.year and not cfg.raw["selection"]["include_pre_2020_only"]:
        selected = False
        reasons.append(f"period {p0}-{p1} ends before {cfg.target_start.year} (optional archive, not downloaded)")
    if p0 is None and not cfg.raw["selection"]["include_unknown_period"]:
        selected = False
        reasons.append("period not stated")
    pilot = st if st in cfg.pilot_states else None
    if selected:
        if pilot or imd:
            priority = 1
        elif p0 is None:
            priority = 3
        else:
            priority = 2
        reasons.append({1: "pilot state or nationwide district file", 2: "other state, period overlaps target",
                        3: "period not stated in metadata"}[priority])
    else:
        priority = 9
    return {"dataset_kind": kind or "other", "frequency": freq, "mode": mode, "unit": unit, "period_start": p0,
            "period_end": p1, "state_hint": st, "pilot_state": pilot, "observation_type": obs,
            "aggregation": agg, "selected": int(selected), "priority": priority,
            "selection_reason": "; ".join(reasons + notes)}


def fetch_catalogue(cfg: Settings, http_get) -> tuple[list[dict], bytes, str]:
    """All packages via package_search (pages of 1000). ``http_get(url) -> bytes`` is injected."""
    api = cfg.raw["source"]["ckan_api"]
    results, start, pages = [], 0, []
    while True:
        url = f"{api}/package_search?q=*:*&rows=1000&start={start}&sort=name%20asc"
        body = http_get(url)
        pages.append(body)
        doc = json.loads(body.decode("utf-8"))
        if not doc.get("success"):
            raise RuntimeError(f"CKAN package_search failed: {doc.get('error')}")
        res = doc["result"]
        results.extend(res["results"])
        start += len(res["results"])
        if not res["results"] or start >= res["count"]:
            break
    blob = b"[" + b",".join(pages) + b"]"
    return results, blob, f"{api}/package_search?q=*:*&rows=1000"


def store_snapshot(cp: NwdpCheckpoint, cfg: Settings, packages: list[dict], blob: bytes, url: str) -> dict:
    """Write the raw catalogue (immutable, content-addressed) and upsert classified resources."""
    sha = hashlib.sha256(blob).hexdigest()
    now = utc_now()
    d = cfg.p("raw_dir") / "catalogue"
    d.mkdir(parents=True, exist_ok=True)
    target = d / f"package_search_{now.replace(':', '').replace('-', '')}_{sha[:12]}.json"
    if not any(p.name.endswith(f"_{sha[:12]}.json") for p in d.glob("package_search_*.json")):
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(blob)
        tmp.replace(target)
    else:
        target = next(p for p in d.glob(f"package_search_*_{sha[:12]}.json"))
    rows = []
    for pkg in packages:
        for res in pkg.get("resources", []) or []:
            c = classify(pkg, res, cfg)
            rows.append((pkg, res, c))
    relevant = [r for r in rows if r[2]["dataset_kind"] in ("groundwater", "rainfall")]
    with cp.tx() as c:
        cur = c.execute("INSERT INTO catalogue_snapshots (retrieved_utc, url, rel_path, sha256, bytes, package_count, "
                        "relevant_packages, relevant_resources) VALUES (?,?,?,?,?,?,?,?)",
                        (now, url, target.relative_to(cfg.root).as_posix(), sha, len(blob), len(packages),
                         len({r[0]["name"] for r in relevant}), len(relevant)))
        sid = cur.lastrowid
        for pkg, res, cl in relevant:
            c.execute(
                "INSERT INTO resources (resource_id, snapshot_id, package_name, package_title, organization, "
                "dataset_kind, resource_name, url, format, size_declared, md5_declared, last_modified_declared, "
                "frequency, mode, unit, period_start, period_end, state_hint, pilot_state, observation_type, "
                "aggregation, selected, priority, selection_reason, package_json, resource_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(resource_id) DO UPDATE SET snapshot_id=excluded.snapshot_id, url=excluded.url, "
                "size_declared=excluded.size_declared, md5_declared=excluded.md5_declared, "
                "last_modified_declared=excluded.last_modified_declared, selected=excluded.selected, "
                "priority=excluded.priority, selection_reason=excluded.selection_reason, "
                "resource_name=excluded.resource_name, package_json=excluded.package_json, "
                "resource_json=excluded.resource_json, period_start=excluded.period_start, "
                "period_end=excluded.period_end, state_hint=excluded.state_hint, pilot_state=excluded.pilot_state, "
                "frequency=excluded.frequency, mode=excluded.mode, unit=excluded.unit, "
                "observation_type=excluded.observation_type, aggregation=excluded.aggregation",
                (res["id"], sid, pkg["name"], pkg.get("title"), (pkg.get("organization") or {}).get("title"),
                 cl["dataset_kind"], res.get("name"), res.get("url"), res.get("format"), res.get("size"),
                 res.get("hash") or None, res.get("last_modified") or res.get("metadata_modified"),
                 cl["frequency"], cl["mode"], cl["unit"], cl["period_start"], cl["period_end"], cl["state_hint"],
                 cl["pilot_state"], cl["observation_type"], cl["aggregation"], cl["selected"], cl["priority"],
                 cl["selection_reason"],
                 json.dumps({k: v for k, v in pkg.items() if k != "resources"}, ensure_ascii=False),
                 json.dumps(res, ensure_ascii=False)))
    return {"snapshot_id": sid, "sha256": sha, "path": target.relative_to(cfg.root).as_posix(),
            "packages": len(packages), "relevant_resources": len(relevant),
            "selected": sum(r[2]["selected"] for r in relevant)}
