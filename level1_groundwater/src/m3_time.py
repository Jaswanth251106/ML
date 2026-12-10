"""M3 date policy: the last complete calendar month, from an injected clock. No network, no files.

Bulk collection windows end on the last day of the last *complete* calendar month, in India Standard
Time (UTC+05:30, no daylight saving), so no bulk window is open-ended. The current, incomplete month is
collected only by revisit rounds (``m3_revisit``).

The clock is always supplied by the caller (an aware ``datetime``); nothing here reads the system time,
so tests and dry runs are reproducible. Naive datetimes are refused: their timezone would be a guess.

Example: any instant of 2026-12-02 IST gives November 2026 (2026-11-01 .. 2026-11-30).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")


class DatePolicyError(ValueError):
    pass


def local_today(now: datetime, tz: timezone = IST) -> date:
    """The calendar date at ``now`` in ``tz``. ``now`` must be timezone-aware."""
    if not isinstance(now, datetime):
        raise DatePolicyError(f"the clock must supply a datetime, got {type(now).__name__}")
    if now.tzinfo is None or now.utcoffset() is None:
        raise DatePolicyError("naive datetime refused: supply an aware clock value (e.g. UTC)")
    return now.astimezone(tz).date()


def last_complete_month(now: datetime, tz: timezone = IST) -> tuple[date, date]:
    """(first day, last day) of the last calendar month that has fully ended at ``now`` in ``tz``.

    Handles month and year boundaries and leap years (the last day is the day before the first day of
    the current month). A month is complete only after its last day has ended in ``tz``: at
    2026-11-30 23:59 IST November is still running, at 2026-12-01 00:00 IST it is complete.
    """
    today = local_today(now, tz)
    last = date(today.year, today.month, 1) - timedelta(days=1)
    return date(last.year, last.month, 1), last


def collection_end(now: datetime, requested_end: date | None = None, tz: timezone = IST) -> date:
    """The end date a bulk collection plan may use.

    ``None`` means the last day of the last complete month. An explicit end must not lie after that
    day: a future date, today, or any day of the running month is refused, never silently clamped
    (the operator states what is collected; the current month belongs to revisit rounds).
    """
    _first, last = last_complete_month(now, tz)
    if requested_end is None:
        return last
    if not isinstance(requested_end, date) or isinstance(requested_end, datetime):
        raise DatePolicyError(f"requested end must be a date, got {type(requested_end).__name__}")
    if requested_end > last:
        today = local_today(now, tz)
        what = "a future date" if requested_end > today else "inside the running month"
        raise DatePolicyError(f"end {requested_end} is {what}; the last complete month ends {last} "
                              f"({tz.tzname(None)} clock {today})")
    return requested_end


def month_label(first_day: date) -> str:
    return first_day.strftime("%Y-%m")


# ----------------------------------------------------------------------------- IR-3 range validation
COLLECTION_START = date(2020, 1, 1)   # project scope: config/project.json temporal_scope.collection_start_date
BULK, RECENT = "HISTORICAL_BULK", "RECENT_INCOMPLETE_MONTH"


def _as_date(value, label: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise DatePolicyError(f"{label} must be a date, got {type(value).__name__}")
    return value


def collection_segments(now: datetime, start: date | None = None, end: date | None = None,
                        include_recent: bool = False, tz: timezone = IST) -> dict:
    """The date segments an M3 collection may use, validated; nothing is shortened silently.

    - ``HISTORICAL_BULK``: ``start`` (default and earliest 2020-01-01) through ``end`` (default the last
      day of the last complete month). An explicit ``end`` after that day is refused, never clamped.
    - ``RECENT_INCOMPLETE_MONTH`` (only with ``include_recent``): the first day of the running month in
      ``tz`` through yesterday. It is provisional by definition (the month is not over and late arrivals
      are expected), is never part of a bulk plan and is collected only by revisit rounds
      (``m3_revisit``). On the first day of a month there is no recent segment (nothing has ended yet).
    - No window ever contains today or a future day.

    Raises ``DatePolicyError`` with an explicit reason for every unsupported range.
    """
    today = local_today(now, tz)
    start = _as_date(start, "start")
    end = _as_date(end, "end")
    first, last = last_complete_month(now, tz)
    s = COLLECTION_START if start is None else start
    if s < COLLECTION_START:
        raise DatePolicyError(f"start {s} is before the M3 collection start {COLLECTION_START} (unsupported range)")
    if s > today:
        raise DatePolicyError(f"start {s} is in the future ({tz.tzname(None)} clock {today})")
    e = collection_end(now, end, tz)             # refuses a running-month or future end with its reason
    out: dict = {"timezone": tz.tzname(None), "local_today": today.isoformat(),
                 "last_complete_month": [first.isoformat(), last.isoformat()], "segments": []}
    if s > e:
        if end is not None:
            raise DatePolicyError(f"start {s} is after end {e}")
        if not include_recent:
            raise DatePolicyError(f"start {s} lies after the last complete month (ends {e}): no historical bulk "
                                  "range exists; the running month is collected only by revisit rounds (include_recent)")
    else:
        out["segments"].append({"kind": BULK, "start": s.isoformat(), "end_inclusive": e.isoformat(),
                                "provisional": False})
    if include_recent:
        if end is not None:
            raise DatePolicyError("an explicit end and the recent segment cannot be combined: the recent segment "
                                  "always ends yesterday")
        rs, re_ = max(date(today.year, today.month, 1), s), today - timedelta(days=1)
        if rs <= re_:
            out["segments"].append({"kind": RECENT, "start": rs.isoformat(), "end_inclusive": re_.isoformat(),
                                    "provisional": True, "collected_by": "revisit rounds only (m3_revisit)"})
        else:
            out["recent_note"] = f"no complete day in the running month yet ({today})"
    return out
