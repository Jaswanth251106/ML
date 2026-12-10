"""Official geography for nationwide labels: LGD state and district identity (no geometry is produced here).

* LGD district lists of the four M7 states (and Chhattisgarh, archived by M7 as out of scope) are read from the M7
  raw archive, read only. The lists of the other states are fetched once from the official LGD web service
  (lgdirectory.gov.in, POST districtList, 3 s apart) with the M7 fetcher, into
  data/raw/official_groundwater_assessments/nationwide/lgd_reference/ with .meta.json sidecars; its own request
  registry is data/checkpoints/labels_nationwide_lgd.sqlite. M7 files and checkpoints are not written.
* District identity of a printed district name, within its LGD state:
    IDENTITY_VERIFIED   normalized name equal to the LGD English name (rule EXACT_NORMALIZED_NAME), or equal after
                        removing spaces/punctuation (rule SPACING_PUNCTUATION_VARIANT); exactly one LGD district;
    IDENTITY_CANDIDATE  exactly one LGD district within edit distance 2 of the letters-only key (spelling variant,
                        e.g. a transliteration); needs review before use;
    UNRESOLVED          anything else (renamed, split or historical districts are not guessed).
  LGD names are current names; a district printed as of an older assessment year can be UNRESOLVED although it
  existed then (recorded as such, never forced onto a current district).
* Assessment-unit identity and geometry come only from M7 (four states). For other states unit identity is
  UNRESOLVED and geometry GEOMETRY_UNAVAILABLE: no unit boundary or LGD block list is used here.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from level4_labels.src.label_normalizer import normalize_name

from . import states

M7_LGD = Path("data/raw/geography/administrative_references/lgd")
NW_LGD = Path("data/raw/official_groundwater_assessments/nationwide/lgd_reference")


def fetch_lgd_districts(root: Path, log=print) -> dict:
    from level4_geography.src.georef_registry import GeoRegistry
    from level4_geography.src.official_boundary_sources import Fetcher
    gcfg = json.loads((root / "config/geography_four_state_config.json").read_text(encoding="utf-8"))
    net = dict(gcfg["network"], allowed_hosts=["lgdirectory.gov.in"])
    net.pop("tls_chain_completion", None)
    reg = GeoRegistry(root / "data/checkpoints/labels_nationwide_lgd.sqlite")
    f = Fetcher(net, reg, root / NW_LGD, log)
    url = gcfg["lgd"]["base"] + gcfg["lgd"]["endpoints"]["districts"]
    out = {}
    have = {int(p.stem.split("_")[1]) for p in (root / M7_LGD).glob("districts*/state_*.json")
            if not p.name.endswith(".meta.json")}
    for name, code in sorted(states.lgd_states().items(), key=lambda kv: kv[1]):
        if code in have:
            out[name] = "M7_ARCHIVE"
            continue
        body, st = f.fetch(f"LGD:districts:{code}", url, {"stateCode": code}, f"districts/state_{code}.json")
        out[name] = st
        log(f"LGD districts {name} ({code}): {len(json.loads(body)) if body else 0} [{st}]")
    return out


@lru_cache(maxsize=1)
def lgd_districts(root: str) -> dict:
    """{state LGD code: [district records]} from the M7 archive and the nationwide archive."""
    out = {}
    for base in (Path(root) / M7_LGD / "districts", Path(root) / M7_LGD / "districts_out_of_scope",
                 Path(root) / NW_LGD / "districts"):
        for p in sorted(base.glob("state_*.json")):
            if p.name.endswith(".meta.json"):
                continue
            out.setdefault(int(p.stem.split("_")[1]), json.loads(p.read_text(encoding="utf-8")))
    return out


def _letters(s: str | None) -> str:
    return re.sub(r"[^A-Z]", "", (normalize_name(s) or ""))


def _edit(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def district_identity(root: str, state_code: int | None, printed: str | None) -> dict:
    none = {"district_lgd_code": None, "district_lgd_name": None}
    if state_code is None or not printed:
        return {**none, "district_identity_status": "UNRESOLVED", "district_match_rule": "NO_STATE_OR_NAME"}
    dl = lgd_districts(root).get(int(state_code))
    if not dl:
        return {**none, "district_identity_status": "UNRESOLVED", "district_match_rule": "LGD_DISTRICT_LIST_NOT_AVAILABLE"}
    n, k = normalize_name(printed), _letters(printed)
    for rule, test in (("EXACT_NORMALIZED_NAME", lambda d: normalize_name(d["districtNameEnglish"]) == n),
                       ("SPACING_PUNCTUATION_VARIANT", lambda d: _letters(d["districtNameEnglish"]) == k)):
        hits = [d for d in dl if test(d)]
        if len(hits) == 1:
            return {"district_lgd_code": hits[0]["districtCode"], "district_lgd_name": hits[0]["districtNameEnglish"],
                    "district_identity_status": "IDENTITY_VERIFIED", "district_match_rule": rule}
    near = [d for d in dl if len(k) >= 5 and _edit(k, _letters(d["districtNameEnglish"])) <= 2]
    if len(near) == 1:
        return {"district_lgd_code": near[0]["districtCode"], "district_lgd_name": near[0]["districtNameEnglish"],
                "district_identity_status": "IDENTITY_CANDIDATE", "district_match_rule": "SPELLING_VARIANT_EDIT_DISTANCE_LE_2"}
    return {**none, "district_identity_status": "UNRESOLVED",
            "district_match_rule": "AMBIGUOUS_SPELLING" if near else "NO_LGD_MATCH (renamed, split, historical or misspelt)"}
