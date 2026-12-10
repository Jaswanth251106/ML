"""Temporal alignment: predictor cutoff per assessment year, history windows and the no-future guard.

Every feature function receives observations through ``TimeGuard.admit``. A date after the cutoff is never
returned, whatever the caller does; the number refused is counted for the temporal audit. A window never extends
before the source start (2020-01-01); a window that would need earlier data is reported as insufficient history
instead of being shortened silently or filled.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta


def parse_day(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


@dataclass(frozen=True)
class Cutoff:
    year: int
    cutoff: date
    status: str               # DOCUMENTED_REFERENCE_DATE / DOCUMENTED_WATER_YEAR_BASIS / PROVISIONAL
    user_approved: bool

    @property
    def approved(self) -> bool:
        return self.user_approved and self.status.startswith("DOCUMENTED")


def cutoff_for(year: int, cfg: dict) -> Cutoff:
    t = cfg["temporal"]
    m, d = (int(x) for x in t["cutoff_month_day"].split("-"))
    return Cutoff(int(year), date(int(year), m, d), t["cutoff_status_by_year"].get(str(year), "PROVISIONAL"),
                  bool(t.get("cutoff_user_approved")))


def window(cut: date, days: int) -> tuple[date, date]:
    """Inclusive window of ``days`` days ending on the cutoff."""
    return cut - timedelta(days=days - 1), cut


def history(cut: Cutoff, cfg: dict) -> dict:
    src = date.fromisoformat(cfg["temporal"]["source_start_date"])
    need = int(cfg["temporal"]["required_history_days"])
    start_needed = window(cut.cutoff, need)[0]
    return {"feature_start_date": max(src, start_needed).isoformat(),
            "feature_cutoff_date": cut.cutoff.isoformat(),
            "history_days_available": max(0, (cut.cutoff - src).days + 1),
            "history_sufficient": start_needed >= src,
            "cutoff_status": cut.status, "cutoff_approved": cut.approved}


def months_between(a: date, b: date) -> list[str]:
    """YYYY-MM for every calendar month from a to b inclusive."""
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


@dataclass
class TimeGuard:
    """Admits only dates within [source_start, cutoff]; counts what it refuses."""
    cutoff: date
    source_start: date
    refused_after_cutoff: int = 0
    refused_before_source: int = 0
    _latest_admitted: date | None = field(default=None, repr=False)

    def admit(self, d: date | None) -> bool:
        if d is None:
            return False
        if d > self.cutoff:
            self.refused_after_cutoff += 1
            return False
        if d < self.source_start:
            self.refused_before_source += 1
            return False
        if self._latest_admitted is None or d > self._latest_admitted:
            self._latest_admitted = d
        return True

    @property
    def latest_admitted(self) -> date | None:
        return self._latest_admitted

    def assert_clean(self) -> None:
        if self._latest_admitted is not None and self._latest_admitted > self.cutoff:
            raise AssertionError("observation after cutoff admitted")        # cannot happen; defensive
