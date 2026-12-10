"""Official assessment-unit type of every state/UT per assessment year, read from the National Compilation's own
note under the state-wise categorization table ('Blocks- Arunachal Pradesh, Assam, ... / Taluks- Goa, ... /
Mandals- ... / District- ... / Valley- ... / Islands- ... / Firka- ... / UT- ... / Tehsil- ...').
"""
from __future__ import annotations

import re

LABELS = {"blocks": "BLOCK", "taluks": "TALUK", "mandals": "MANDAL", "district": "DISTRICT", "districts": "DISTRICT",
          "valley": "VALLEY", "valleys": "VALLEY", "islands": "ISLAND", "firka": "FIRKA", "ut": "UT", "tehsil": "TEHSIL", "region": "REGION"}
LABEL_RX = re.compile(r"(?i)(?<![A-Za-z])(Blocks|Taluks|Mandals|Districts?|Valleys?|Islands|Firka|UT|Tehsil|Region)\s*-\s*")


def parse(pages: list[str], match_state) -> tuple[dict, dict]:
    """({state name: unit type}, evidence {page, text}). Uses the first page whose line starts with 'Blocks-'."""
    for pno, text in enumerate(pages, 1):
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        start = next((i for i, ln in enumerate(lines) if re.match(r"(?i)blocks\s*-", ln)), None)
        if start is None:
            continue
        block = []
        for ln in lines[start:start + 20]:
            if re.fullmatch(r"\d{1,4}", ln):                    # page number
                break
            block.append(ln)
        joined = " ".join(block)
        parts = LABEL_RX.split(joined)
        out, unmatched = {}, []
        for i in range(1, len(parts) - 1, 2):
            utype = LABELS[parts[i].lower()]
            for name in re.split(r",", parts[i + 1].split("*")[0]):          # '*' starts a footnote
                name = re.sub(r"\s+", " ", name).strip(" .")
                if not name:
                    continue
                m = match_state(name) or match_state(name + "s")             # 'Andaman & Nicobar Island'

                if m:
                    out[m["name"]] = utype
                else:
                    unmatched.append(name)
        return out, {"page": pno, "text": joined, "unmatched": unmatched}
    return {}, {"page": None, "text": "", "unmatched": []}
