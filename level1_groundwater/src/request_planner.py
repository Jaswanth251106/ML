"""Request planning: half-open date windows, stable IDs, splitting and plan validation.

Internally a window is the half-open interval [start, end_exclusive). India-WRIS takes inclusive
whole-day dates (startdate..enddate, both YYYY-MM-DD), so a window is sent as
startdate=start, enddate=end_exclusive - 1 day. Calendar-month windows replace the legacy pilot's
calendar-year windows (M1 component C04), which needed many splits for dense telemetry districts.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable

from .checkpoint import Window

PROJECT_START = date(2020, 1, 1)


class PlanError(ValueError):
    pass


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    return date(d.year + y, m + 1, 1)


def month_windows(start: date, end_inclusive: date, months: int = 1) -> list[tuple[date, date]]:
    """Half-open windows aligned to calendar months, clipped to [start, end_inclusive + 1 day)."""
    if months < 1:
        raise PlanError("window size must be at least one month")
    if start > end_inclusive:
        return []
    stop = end_inclusive + timedelta(days=1)
    out = []
    cur = start
    while cur < stop:
        nxt = min(add_months(date(cur.year, cur.month, 1), months), stop)
        out.append((cur, nxt))
        cur = nxt
    return out


def window_id(dataset_code: str, state: str, district: str, agency: str, start: date, end_exclusive: date,
              page_size: int) -> str:
    key = f"{dataset_code}|{state}|{district}|{agency}|{start.isoformat()}|{end_exclusive.isoformat()}|{page_size}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def make_window(dataset_code: str, state: str, district: str, agency: str, start: date, end_exclusive: date,
                page_size: int, today: date, parent: str | None = None, depth: int = 0) -> Window:
    if end_exclusive <= start:
        raise PlanError(f"empty window {start}..{end_exclusive}")
    if start < PROJECT_START:
        raise PlanError(f"window starts before {PROJECT_START}: {start}")
    if end_exclusive > today + timedelta(days=1):
        raise PlanError(f"window extends into the future: ends {end_exclusive - timedelta(days=1)} > today {today}")
    for label, v in (("state", state), ("district", district), ("agency", agency)):
        if not v or v != v.strip():
            raise PlanError(f"{label} name must be non-empty without surrounding whitespace: {v!r}")
    return Window(
        window_id=window_id(dataset_code, state, district, agency, start, end_exclusive, page_size),
        parent_window_id=parent, depth=depth, dataset_code=dataset_code,
        state_name=state, district_name=district, agency_name=agency,
        start_date=start.isoformat(), end_exclusive=end_exclusive.isoformat(),
        api_startdate=start.isoformat(), api_enddate=(end_exclusive - timedelta(days=1)).isoformat(),
        page_size=page_size, open_ended=int(end_exclusive > today))


def split_window(w: Window, min_days: int, today: date) -> list[Window] | None:
    """Two contiguous halves (by days) of ``w``, or None if it cannot be split further."""
    s, e = date.fromisoformat(w.start_date), date.fromisoformat(w.end_exclusive)
    span = (e - s).days
    if span <= max(1, min_days):
        return None
    mid = s + timedelta(days=span // 2)
    return [make_window(w.dataset_code, w.state_name, w.district_name, w.agency_name, a, b, w.page_size, today,
                        parent=w.window_id, depth=w.depth + 1) for a, b in ((s, mid), (mid, e))]


@dataclass(frozen=True)
class Pair:
    state: str
    district: str
    agency: str


def filter_pairs(pairs: Iterable[Pair], states=(), districts=(), agencies=()) -> list[Pair]:
    st = {s.strip().upper() for s in states if s.strip()}
    di = {d.strip().upper() for d in districts if d.strip()}
    ag = {a.strip().upper() for a in agencies if a.strip()}
    out = []
    for p in pairs:
        if st and p.state.upper() not in st:
            continue
        if di and p.district.upper() not in di:
            continue
        if ag and p.agency.upper() not in ag:
            continue
        out.append(p)
    return out


def pair_key(p: Pair) -> tuple[str, str, str]:
    """Case-insensitive grouping key: used only to *report* variant groups, never by itself to drop a request."""
    return (p.state.casefold(), p.district.casefold(), p.agency.casefold())


class AliasMap:
    """Request aliases proven equivalent by archived evidence (M2 correction, Codex defect 10).

    A variant is suppressed only when a VERIFIED entry covers it exactly: the same state and agency
    spelling, the district variant in its list, and the canonical variant also selected. The M2 live
    sample proved one case only (Tamil Nadu / Coimbatore vs COIMBATORE / CGWB). That is not evidence
    for any other district, state or agency, so every other variant is kept and requested.
    """

    def __init__(self, entries: Iterable[dict] | None = None) -> None:
        self.canon: dict[tuple[str, str, str], tuple[str, dict]] = {}
        for e in entries or []:
            if e.get("status") != "VERIFIED":
                continue
            for v in e["district_variants"]:
                self.canon[(e["state"], v, e["agency"])] = (e["canonical"], e)

    def canonical_district(self, state: str, district: str, agency: str) -> str:
        hit = self.canon.get((state, district, agency))
        return hit[0] if hit else district

    def request_key(self, state: str, district: str, agency: str) -> tuple[str, str, str]:
        """Exact names, except a verified alias maps to its canonical variant."""
        return (state, self.canonical_district(state, district, agency), agency)

    def entry(self, state: str, district: str, agency: str) -> dict | None:
        hit = self.canon.get((state, district, agency))
        return hit[1] if hit else None


def apply_verified_aliases(pairs: Iterable[Pair], aliases: AliasMap) -> tuple[list[Pair], list[tuple[Pair, Pair]],
                                                                             list[list[Pair]]]:
    """(kept, [(dropped, kept_instead)], unverified variant groups).

    A pair is dropped only when a verified alias maps it to another selected pair. Case or
    whitespace variants without verified evidence are kept (both requested) and reported.
    """
    pairs = list(dict.fromkeys(pairs))
    selected = set(pairs)
    kept, dropped = [], []
    for p in pairs:
        canon = Pair(*aliases.request_key(p.state, p.district, p.agency))
        if canon != p and canon in selected:
            dropped.append((p, canon))
        else:
            kept.append(p)
    groups: dict[tuple, list[Pair]] = {}
    for p in kept:
        groups.setdefault(tuple(" ".join(x.split()).casefold() for x in (p.state, p.district, p.agency)), []).append(p)
    unverified = [sorted(g, key=lambda q: (q.state, q.district, q.agency)) for g in groups.values() if len(g) > 1]
    return kept, dropped, unverified


def casefold_variants(pairs: Iterable[Pair]) -> tuple[list[Pair], list[tuple[Pair, Pair]]]:
    """Unconditional case-insensitive grouping (kept for analysis; NOT used to drop requests any more).

    Deterministic: within a group the pair that sorts first is kept. Since the M2 correction the
    planner uses ``apply_verified_aliases`` instead, because the M2 sample proves case-insensitive
    matching for one district only.
    """
    groups: dict[tuple, list[Pair]] = {}
    for p in dict.fromkeys(pairs):
        groups.setdefault(pair_key(p), []).append(p)
    kept, dropped = [], []
    for members in groups.values():
        members = sorted(members, key=lambda q: (q.state, q.district, q.agency))
        kept.append(members[0])
        dropped += [(m, members[0]) for m in members[1:]]
    return kept, dropped


def plan(pairs: Iterable[Pair], dataset_code: str, start: date, end_inclusive: date, months: int, page_size: int,
         today: date) -> list[Window]:
    """All windows for the pairs; duplicate pairs and duplicate windows are collapsed.

    Name variants are not collapsed here; callers apply ``apply_verified_aliases`` first.
    """
    if start < PROJECT_START:
        raise PlanError(f"start {start} is before the project start {PROJECT_START}")
    end_inclusive = min(end_inclusive, today)
    slices = month_windows(start, end_inclusive, months)
    seen: dict[str, Window] = {}
    for p in dict.fromkeys(pairs):   # stable de-duplication of pairs
        for a, b in slices:
            w = make_window(dataset_code, p.state, p.district, p.agency, a, b, page_size, today)
            seen.setdefault(w.window_id, w)
    windows = list(seen.values())
    validate_plan(windows, start, end_inclusive)
    return windows


def validate_plan(windows: list[Window], start: date, end_inclusive: date) -> None:
    """Every pair's windows must tile [start, end_inclusive] exactly: no gap, no overlap."""
    by_pair: dict[tuple, list[Window]] = {}
    for w in windows:
        by_pair.setdefault((w.state_name, w.district_name, w.agency_name), []).append(w)
    stop = (end_inclusive + timedelta(days=1)).isoformat()
    for key, ws in by_pair.items():
        ws = sorted(ws, key=lambda w: w.start_date)
        if ws[0].start_date != start.isoformat() or ws[-1].end_exclusive != stop:
            raise PlanError(f"{key}: plan does not span {start}..{end_inclusive}")
        for a, b in zip(ws, ws[1:]):
            if a.end_exclusive != b.start_date:
                raise PlanError(f"{key}: gap or overlap between {a.end_exclusive} and {b.start_date}")
