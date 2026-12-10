"""M3 revisit rounds for late-arriving observations. Planning and comparison only: read-only, no network.

Why rounds: the source can publish readings late. A window verified today may gain records later, but a
verified window is never re-requested in the same checkpoint, and raw responses are immutable. So a
revisit is a **new round** with its own identity and its own storage:

- round ``R00`` is the base collection (``data/checkpoints/groundwater.sqlite``);
- round ``R<NN>`` (01..99) has its own checkpoint ``data/checkpoints/groundwater_revisit_R<NN>.sqlite``
  and raw folder ``data/raw/groundwater/revisit/R<NN>/`` (allowed by ``m3_paths``);
- nothing of an earlier round is reset, rewritten or deleted.

``next_round`` decides whether a new round is due and which windows it revisits. It terminates by
construction: rounds are numbered contiguously and capped (``max_rounds``), a round cannot start while
the previous one is open, every window is revisited at most ``max_revisits_per_window`` times and not
again within ``min_gap_days``, a window revisited after its late-arrival lag is final, and when nothing
is due the answer is NOTHING_DUE (no empty rounds).

``compare`` sets the observations of all rounds side by side, keyed by (station code, data time,
datatype code). Every sighting keeps its provenance (round, attempt UID, window, request). Classes:

- ``SINGLE``                 seen once;
- ``DUPLICATE``              seen again with identical values (all provenances kept, one value merged);
- ``LATE_ARRIVAL``           first seen in a revisit round;
- ``CONFLICT``               different values for the same key: kept visible, never resolved silently,
                             excluded from the merged view;
- ``ABSENT_IN_LATER_ROUND``  (flag) seen earlier, missing from a later round whose verified window
                             covered it: the earlier observation is kept and the absence reported.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

from . import api_contract as ac
from . import m3_planning as mp

BASE_ROUND = "R00"
ROUND_RE = re.compile(r"^R(\d{2})$")
DUE_CLASSES = ("CURRENT_PERIOD", "DUE_FINAL_REVISIT")
DEFAULT_MAX_ROUNDS = 24
DEFAULT_MAX_REVISITS_PER_WINDOW = 3
DEFAULT_MIN_GAP_DAYS = 7

SINGLE, DUPLICATE, LATE, CONFLICT = "SINGLE", "DUPLICATE", "LATE_ARRIVAL", "CONFLICT"
ABSENT = "ABSENT_IN_LATER_ROUND"


class RevisitError(RuntimeError):
    pass


def round_number(round_id: str) -> int:
    m = ROUND_RE.match(round_id or "")
    if not m:
        raise RevisitError(f"invalid round id {round_id!r} (expected R00..R99)")
    return int(m.group(1))


def round_id(n: int) -> str:
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n <= 99:
        raise RevisitError(f"round number must be 0..99, got {n!r}")
    return f"R{n:02d}"


def round_storage(n: int) -> dict:
    """Project-relative storage of round ``n`` (never shared between rounds)."""
    if n == 0:
        return {"checkpoint": "data/checkpoints/groundwater.sqlite", "raw_dir": "data/raw/groundwater/collection"}
    rid = round_id(n)
    return {"checkpoint": f"data/checkpoints/groundwater_revisit_{rid}.sqlite", "raw_dir": f"data/raw/groundwater/revisit/{rid}"}


def window_key(w: dict) -> tuple:
    """Request identity of a window across checkpoints: names and half-open dates."""
    return (w["state_name"], w["district_name"], w["agency_name"], w["start_date"], w["end_exclusive"])


# ----------------------------------------------------------------------------- round planning
def next_round(previous: list[dict], schedule: dict, today: date, *, max_rounds: int = DEFAULT_MAX_ROUNDS,
               max_revisits_per_window: int = DEFAULT_MAX_REVISITS_PER_WINDOW, min_gap_days: int = DEFAULT_MIN_GAP_DAYS,
               existing_storage: Iterable[str] = ()) -> dict:
    """Whether a new revisit round is due, and its specification.

    ``previous``: earlier revisit rounds (``round_id``, ``status`` OPEN|COMPLETED, ``created_for`` ISO date,
    ``windows`` as lists of window-key fields). ``schedule``: ``m3_planning.revisit_schedule`` output of the
    base round (window rows with ``state_name`` etc. are looked up by key). ``existing_storage``: round
    storage paths that already exist on disk (a path of a round not in ``previous`` is an orphan).
    """
    nums = []
    for r in previous:
        nums.append(round_number(r["round_id"]))
    if sorted(nums) != list(range(1, len(nums) + 1)):
        return {"decision": "REFUSED", "reasons": [f"revisit rounds are not contiguous from R01: {sorted(nums)}"]}
    open_rounds = [r["round_id"] for r in previous if r.get("status") != "COMPLETED"]
    if open_rounds:
        return {"decision": "REFUSED", "reasons": [f"round(s) {open_rounds} not COMPLETED: finish or close them first"]}
    n = len(nums) + 1
    if n > max_rounds or n > 99:
        return {"decision": "REFUSED", "reasons": [f"round cap reached ({max_rounds}); revisits end, remaining "
                                                   "provisional days stay reported as provisional"]}
    storage = round_storage(n)
    orphans = [p for p in existing_storage if p in storage.values()]
    if orphans:
        return {"decision": "REFUSED", "reasons": [f"storage of {round_id(n)} already exists without a round record: "
                                                   f"{orphans} (operator review; never reused or reset)"]}
    history: dict[tuple, list[date]] = defaultdict(list)
    for r in previous:
        for k in r.get("windows", []):
            history[tuple(k)].append(date.fromisoformat(r["created_for"]))
    due, skipped = [], defaultdict(list)
    for cls in DUE_CLASSES:
        for w in schedule.get("windows", {}).get(cls, []):
            k = (w["state_name"], w["district_name"], w["agency_name"], w["start_date"], w["end_exclusive"])
            seen = sorted(history.get(k, []))
            final_after = date.fromisoformat(w["final_after"])
            if len(seen) >= max_revisits_per_window:
                skipped["revisit_limit_reached"].append(list(k))
            elif any(d >= final_after for d in seen):
                skipped["final_after_lag_revisit"].append(list(k))
            elif seen and (today - seen[-1]).days < min_gap_days:
                skipped["revisited_recently"].append(list(k))
            else:
                due.append(list(k))
    due = sorted(due)
    if not due:
        return {"decision": "NOTHING_DUE", "reasons": ["no window is due for a revisit"],
                "skipped": {k: sorted(v) for k, v in sorted(skipped.items())}}
    spec = {"round_id": round_id(n), "number": n, "parent_round": round_id(n - 1), "created_for": today.isoformat(),
            "status": "OPEN", "storage": storage, "windows": due}
    spec["round_key"] = hashlib.sha256(mp.canonical_json({k: spec[k] for k in ("round_id", "created_for", "windows")})
                                       .encode("utf-8")).hexdigest()
    return {"decision": "NEW_ROUND", "round": spec, "skipped": {k: sorted(v) for k, v in sorted(skipped.items())}}


# ----------------------------------------------------------------------------- observations
@dataclass(frozen=True)
class Observation:
    station: str
    data_time: str
    datatype: str
    value: str          # canonical JSON of the value fields (dataValue, unit, dataAcquisitionMode)
    round_id: str
    attempt_uid: str
    window_id: str
    request: str        # state|district|agency

    @property
    def key(self) -> tuple:
        return (self.station, self.data_time, self.datatype)


VALUE_FIELDS = ("dataValue", "unit", "dataAcquisitionMode")


def load_observations(checkpoint: Path, raw_dir: Path, rid: str) -> tuple[list[Observation], list[dict], list[str]]:
    """Observations, verified window coverage and problems of one round. Read-only (immutable SQLite view).

    Only VALID pages are read; each archived body is checksum-verified before use. A page whose body is
    missing or altered is reported as a problem and contributes nothing.
    """
    round_number(rid)
    obs: list[Observation] = []
    problems: list[str] = []
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        wins = {r["window_id"]: dict(r) for r in reg.con.execute(
            "SELECT window_id, state_name, district_name, agency_name, start_date, end_exclusive, status FROM windows")}
        pages = reg.con.execute("SELECT window_id, page, attempt_uid, body_rel, body_sha256 FROM pages "
                                "WHERE validation_status='VALID' ORDER BY window_id, page").fetchall()
    for p in pages:
        w = wins[p["window_id"]]
        if not p["body_rel"]:
            continue
        try:
            data = (Path(raw_dir) / p["body_rel"]).read_bytes()
        except OSError as exc:
            problems.append(f"{rid} {p['window_id']} page {p['page']}: body unreadable ({exc})")
            continue
        if hashlib.sha256(data).hexdigest() != p["body_sha256"]:
            problems.append(f"{rid} {p['window_id']} page {p['page']}: body checksum mismatch")
            continue
        for r in ac.classify(200, data).records or []:
            obs.append(Observation(str(r.get("stationCode")), str(r.get("dataTime")), str(r.get("datatypeCode")),
                                   json.dumps({k: r.get(k) for k in VALUE_FIELDS}, sort_keys=True), rid,
                                   p["attempt_uid"], p["window_id"],
                                   f"{w['state_name']}|{w['district_name']}|{w['agency_name']}"))
    coverage = [{"round_id": rid, "request": f"{w['state_name']}|{w['district_name']}|{w['agency_name']}",
                 "start_date": w["start_date"], "end_exclusive": w["end_exclusive"]}
                for w in wins.values() if w["status"] in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY")]
    return obs, sorted(coverage, key=lambda c: (c["request"], c["start_date"])), problems


def compare(observations: Iterable[Observation], coverage: Iterable[dict] = ()) -> dict:
    """Classify every observation key across rounds; provenance is never dropped."""
    by_key: dict[tuple, list[Observation]] = defaultdict(list)
    for o in observations:
        round_number(o.round_id)
        by_key[o.key].append(o)
    cov = defaultdict(list)
    for c in coverage:
        cov[(c["round_id"], c["request"])].append((c["start_date"], c["end_exclusive"]))
    rounds = sorted({rid for rid, _ in cov} | {o.round_id for obs in by_key.values() for o in obs}, key=round_number)
    rows, counts, absent = [], defaultdict(int), []
    for key in sorted(by_key):
        obs = sorted(by_key[key], key=lambda o: (round_number(o.round_id), o.window_id, o.attempt_uid))
        values = sorted({o.value for o in obs})
        first = obs[0].round_id
        if len(values) > 1:
            cls = CONFLICT
        elif first != BASE_ROUND:
            cls = LATE
        elif len(obs) > 1:
            cls = DUPLICATE
        else:
            cls = SINGLE
        counts[cls] += 1
        seen_rounds = {o.round_id for o in obs}
        day = key[1][:10]
        missing = [rid for rid in rounds if round_number(rid) > round_number(first) and rid not in seen_rounds
                   and any(s <= day < e for o in obs for s, e in cov.get((rid, o.request), []))]
        if missing:
            absent.append({"key": list(key), "absent_in": missing})
        rows.append({"key": list(key), "class": cls, "values": [json.loads(v) for v in values],
                     "first_round": first, "absent_in_later_rounds": missing,
                     "provenance": [{"round_id": o.round_id, "attempt_uid": o.attempt_uid, "window_id": o.window_id,
                                     "request": o.request, "value": json.loads(o.value)} for o in obs]})
    return {"rounds": rounds, "keys": len(rows), "counts": dict(sorted(counts.items())),
            "absent_in_later_round": absent, "rows": rows}


def merged_view(comparison: dict) -> list[dict]:
    """One row per key without conflict (duplicates collapsed, provenance listed); conflicts excluded."""
    out = []
    for r in comparison["rows"]:
        if r["class"] == CONFLICT:
            continue
        out.append({"station": r["key"][0], "data_time": r["key"][1], "datatype": r["key"][2], **r["values"][0],
                    "class": r["class"], "sightings": len(r["provenance"]),
                    "provenance": [f"{p['round_id']}:{p['attempt_uid']}" for p in r["provenance"]]})
    return out


def round_record(spec: dict) -> dict:
    """The durable record of a planned round (written by the round's owner when it starts; not here)."""
    return {k: spec[k] for k in ("round_id", "number", "parent_round", "created_for", "status", "storage", "windows",
                                 "round_key")}


__all__ = ["BASE_ROUND", "Observation", "RevisitError", "compare", "load_observations", "merged_view", "next_round",
           "round_id", "round_number", "round_record", "round_storage", "window_key"]
