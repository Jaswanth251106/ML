"""Name keys and rule-ordered matching against an official reference. Similarity never certifies a match.

Rules (M7 matching priority):
  1 IDENTICAL_OFFICIAL_ID      identical official identifier
  2 GOVERNMENT_CROSSWALK       government-provided crosswalk
  3 EXACT_NAME_SAME_PARENT     exact name (case, spacing and punctuation ignored) inside the same parent
  4 OFFICIAL_ALTERNATE_NAME    exact name equal to an alternate official spelling attached to the same identifier
  5 CANDIDATE_REVIEW           textual similarity only; never certified, identifier left blank
"""
from __future__ import annotations

import difflib
import re
import unicodedata

CERTIFIED_RULES = {"IDENTICAL_OFFICIAL_ID", "GOVERNMENT_CROSSWALK", "EXACT_NAME_SAME_PARENT", "OFFICIAL_ALTERNATE_NAME"}


def norm(s: str | None) -> str:
    """Upper-case ASCII name with punctuation as spaces: equal keys differ only in case, spacing or punctuation."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = s.upper().replace("&", " AND ")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", s)).strip()


def loose(s: str | None) -> str:
    return norm(s).replace(" ", "")


class Reference:
    """Official entities of one level: id -> primary name and alternate official names (each with provenance)."""

    def __init__(self):
        self.entities: dict = {}           # id -> {"name", "parent", "alts": {name: [sources]}}

    def add(self, eid, name: str, parent=None, extra: dict | None = None):
        e = self.entities.setdefault(eid, {"name": name, "parent": parent, "alts": {}, "extra": extra or {}})
        e["alts"].setdefault(name, []).append("primary")
        return e

    def add_alt(self, eid, name: str, source: str):
        if eid in self.entities and name and name.strip():
            self.entities[eid]["alts"].setdefault(name.strip(), []).append(source)

    def match(self, name: str, parent=None) -> dict:
        """Rule-ordered match of a printed name, optionally restricted to one parent id."""
        pool = {k: v for k, v in self.entities.items() if parent is None or v["parent"] == parent}
        n, ln = norm(name), loose(name)
        if not n:
            return {"status": "UNRESOLVED", "rule": None, "ids": [], "evidence": "empty name"}
        primary = [k for k, v in pool.items() if loose(v["name"]) == ln]
        if len(primary) == 1:
            k = primary[0]
            how = "identical" if norm(pool[k]["name"]) == n else "equal ignoring spacing/punctuation"
            return {"status": "MATCHED", "rule": "EXACT_NAME_SAME_PARENT", "ids": [k],
                    "evidence": f"name {how} to official name {pool[k]['name']!r}"}
        if len(primary) > 1:
            return {"status": "AMBIGUOUS", "rule": "EXACT_NAME_SAME_PARENT", "ids": sorted(primary),
                    "evidence": "same name for several official identifiers"}
        alt = {}
        for k, v in pool.items():
            for a, srcs in v["alts"].items():
                if loose(a) == ln and "primary" not in srcs:
                    alt.setdefault(k, set()).update(srcs)
        if len(alt) == 1:
            k, srcs = next(iter(alt.items()))
            return {"status": "MATCHED", "rule": "OFFICIAL_ALTERNATE_NAME", "ids": [k],
                    "evidence": f"official alternate spelling of {pool[k]['name']!r} in " + "; ".join(sorted(srcs))}
        if len(alt) > 1:
            return {"status": "AMBIGUOUS", "rule": "OFFICIAL_ALTERNATE_NAME", "ids": sorted(alt),
                    "evidence": "alternate spelling shared by several official identifiers"}
        cands = []
        for k, v in pool.items():
            best = max(difflib.SequenceMatcher(None, ln, loose(a)).ratio() for a in v["alts"])
            if best >= 0.8 or (len(ln) >= 5 and any(ln in loose(a) or loose(a) in ln for a in v["alts"] if len(loose(a)) >= 5)):
                cands.append((round(best, 3), k))
        if cands:
            cands.sort(reverse=True)
            return {"status": "CANDIDATE", "rule": "CANDIDATE_REVIEW", "ids": [k for _, k in cands[:3]],
                    "evidence": "textual similarity only: " + "; ".join(f"{pool[k]['name']} ({s})" for s, k in cands[:3])}
        return {"status": "UNRESOLVED", "rule": None, "ids": [], "evidence": "no official name or alternate matched"}
