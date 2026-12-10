"""Official document inventory for the nationwide label pipeline.

Sources of the inventory (no link is invented):
1. the 25 documents of the M6 four-state run (config/label_four_state_config.json), registered with their existing
   files and sha256 from their .meta.json sidecars; they are never downloaded again (origin M6_EXISTING);
2. every entry of the archived CGWB publications catalogue, category 'Resource Assessment'
   (data/raw/official_groundwater_assessments/catalogue/catalogue_parsed.json and the archived HTML pages), classified
   by its published title. Source URL = the publication-detail page, resource URL = /cgwbpnm/download/<id>
   (the repository's own download route, used by M6).

Each entry gets a plan status: DOWNLOAD (label-relevant), or NOT_PLANNED with the reason (methodology text, short
leaflet, summary, out of the requested year range). A NOT_PLANNED entry stays in the inventory.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import states

DETAIL_URL = "https://cgwb.gov.in/cgwbpnm/public/publication-detail/{id}"
DOWNLOAD_URL = "https://cgwb.gov.in/cgwbpnm/download/{id}"
CGWB = "Central Ground Water Board (CGWB), Ministry of Jal Shakti, Government of India"
HINDI_STATES = {"उत्तर प्रदेश": "Uttar Pradesh"}
TITLE_ABBREVIATIONS = {"JK": "Jammu And Kashmir", "MP": "Madhya Pradesh", "UP": "Uttar Pradesh"}


def clean_title(t: str) -> str:
    t = re.sub(r"^\s*/?span>\s*", "", t or "").strip()
    half = len(t) // 2                                          # the catalogue prints title + description
    for cut in range(half - 3, half + 4):
        if 0 < cut < len(t) and t[:cut].strip() and t[cut:].strip().startswith(t[:cut].strip()[:25]):
            return t[:cut].strip()
    return t[:200]


def title_state(title: str) -> str | None:
    """The single state/UT named in a title (longest alias found as a whole-word phrase), else None."""
    for h, s in HINDI_STATES.items():
        if h in title:
            return s
    m = re.search(r"resources of (JK|MP|UP)\b", title)
    if m:
        return TITLE_ABBREVIATIONS[m.group(1)]
    words = re.findall(r"[A-Za-z&]+", title.upper().replace("&", " AND "))
    best = None
    for i in range(len(words)):
        for j in range(min(len(words), i + 9), i, -1):
            m = states.match_state(" ".join(words[i:j]))
            if m and (best is None or j - i > best[0]):
                best = (j - i, m["name"])
                break
    return best[1] if best else None


def title_year(title: str) -> int | None:
    ys = [int(y) for y in re.findall(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)", title)]
    return ys[-1] if ys else None


def classify(title: str) -> tuple[str, str]:
    t = title.lower()
    if re.search(r"methodology|committee|guidelines|standard operating|international practices", t):
        return "methodology", "methodology or committee text; no assessment-unit labels"
    if re.search(r"block\s*-?\s*wise", t):
        return "national_blockwise_categorization", ""
    if "state/ut-wise categorisation" in t or "state/ut-wise categorization" in t:
        return "national_category_lists", ""
    if "appendices" in t:
        return "national_appendices", ""
    if re.search(r"national compilation|resources of india", t):
        return "national_report", ""
    if t.startswith("summary on status"):
        return "state_summary", "state summary note (as on 2023); unit labels come from the national list"
    if "ground water quality" in t or re.match(r"dynamic ground water resources, 20\d\d [a-z]", t):
        return "state_leaflet", "state resource/level/quality leaflet; M6 checked one (pnm 1841, 3 pages): no unit table"
    if re.search(r"ground\s*w?ater resource|गतिशील भूजल", t):
        return "state_report", ""
    return "other", "not an assessment publication"


def m6_documents(root: Path) -> list[dict]:
    cfg = json.loads((root / "config/label_four_state_config.json").read_text(encoding="utf-8"))
    raw = root / cfg["storage"]["raw_dir"]
    out = []
    for d in cfg["documents"]:
        metas = sorted((raw / d["doc_id"]).glob("*.meta.json"))
        meta = json.loads(metas[-1].read_text(encoding="utf-8")) if metas else {}
        fp = metas[-1].with_name(metas[-1].name[:-len(".meta.json")]) if metas else None
        out.append({
            "doc_id": d["doc_id"], "pnm_id": d.get("pnm_id"), "title": d["title"], "kind": d["kind"],
            "assessment_year": d["assessment_year"], "coverage": d["coverage"], "origin": "M6_EXISTING",
            "issuing_organization": CGWB, "publication_date": meta.get("catalogue_posted_on"),
            "source_url": DETAIL_URL.format(id=d["pnm_id"]) if d.get("pnm_id") else None,
            "resource_url": meta.get("final_url") or meta.get("requested_url"),
            "file_path": str(fp.relative_to(root)) if fp else None, "bytes": meta.get("bytes"),
            "sha256": meta.get("sha256"), "download_utc": meta.get("retrieved_utc"),
            "download_status": "PRESENT_M6" if fp and fp.is_file() else "MISSING_M6_FILE",
            "file_format": "pdf" if fp and fp.suffix.lower() == ".pdf" else None,
            "plan_status": "EXISTING", "plan_reason": "downloaded and verified by the M6 run; not requested again",
            "priority": 0,
        })
    return out


def latest_catalogue(root: Path, cfg: dict) -> dict:
    """The newest parsed catalogue: the M6 archive or a later crawl under <raw_dir>/catalogue_crawl_*/."""
    paths = [root / cfg["catalogue"]["parsed"]]
    paths += sorted((root / cfg["storage"]["raw_dir"]).glob("catalogue_crawl_*/catalogue/catalogue_parsed.json"))
    cats = [json.loads(p.read_text(encoding="utf-8")) | {"_path": str(p)} for p in paths if p.is_file()]
    return max(cats, key=lambda c: c["retrieved_utc"])


def catalogue_documents(root: Path, cfg: dict, m6_pnm: set) -> list[dict]:
    cat = latest_catalogue(root, cfg)
    want_years = set(cfg["plan"]["recent_years"]) | set(cfg["plan"]["historical_years"])
    out = []
    for e in cat["entries"]:
        pid = int(e["pnm_id"])
        if pid in m6_pnm:
            continue
        title = clean_title(e["title_and_description"])
        kind, reason = classify(title)
        year = title_year(title)
        cov = "India" if kind.startswith("national") else title_state(title)
        if kind == "national_category_lists":
            year = None
        plan, prio = "NOT_PLANNED", 9
        if kind in ("methodology", "other", "state_summary", "state_leaflet"):
            pass
        elif kind == "national_blockwise_categorization":
            plan, prio = "DOWNLOAD", 1
        elif kind == "national_category_lists":
            plan, prio, reason = "DOWNLOAD", 2, ""
        elif kind in ("national_report", "national_appendices"):
            if year in want_years:
                plan, prio = "DOWNLOAD", 3 if year in cfg["plan"]["historical_years"] else 5
            else:
                reason = f"assessment year {year} outside the requested years"
        elif kind == "state_report":
            if cov is None:
                reason = "state not identifiable from the title"
            elif year in cfg["plan"]["recent_years"]:
                plan, prio = "DOWNLOAD", 4
            elif year is None:
                plan, prio = "DOWNLOAD", 6
                reason = "assessment year not in the title: it must be read from the document before any use"
            else:
                reason = f"assessment year {year} outside the requested years"
        if plan == "DOWNLOAD" and year is not None:
            reason = ""
        out.append({
            "doc_id": f"PNM{pid}", "pnm_id": pid, "title": title, "kind": kind, "assessment_year": year,
            "coverage": cov, "origin": "CGWB_CATALOGUE", "issuing_organization": CGWB,
            "publication_date": f"catalogue posting date {e['posted_on']}",
            "source_url": DETAIL_URL.format(id=pid), "resource_url": DOWNLOAD_URL.format(id=pid),
            "plan_status": plan, "plan_reason": reason, "priority": prio,
        })
    return out


def build(root: Path, cfg: dict) -> list[dict]:
    m6 = m6_documents(root)
    return m6 + catalogue_documents(root, cfg, {d["pnm_id"] for d in m6 if d.get("pnm_id")})
