"""India-WRIS evapotranspiration source contract: parameters, response classification, row checks.

Source basis (all read-only evidence):
- ``POST /Dataset/Evapo Transpiration`` (OpenAPI operation ``getevapoTranspirationByState``): query
  parameters stateName, districtName, agencyName (example "NRSC VIC MODEL"), startdate, enddate
  (YYYY-MM-DD), download (default false), page (>= 0), size (1..1000). No authentication.
- 1,584 archived legacy ET responses (E:/Aqua/data/raw/india_wris/evapotranspiration): envelope
  ``{statusCode, message, data}``; rows ``{stateName, stateCode, districtName, date, dataValue}``: one
  value per district and date, no unit, agency, station or coordinate field. A request also returns the
  day after ``enddate`` (1,547 of 1,547 out-of-window rows were end+1).
- ET never returned the generic "No data found for the given criteria." envelope in the archive. Its
  no-data answer is ``{statusCode: 500, message: "Data NOT Fetch", data: []}`` (322 responses): for
  periods without data (e.g. 1900-1904), for district spellings the source does not know, and after the
  last page. Because the same message could hide a server-side problem, it is a separate kind
  (``NO_DATA_ET``) that the collector confirms twice and reports separately; it is never treated as a
  success with rows.

The envelope classifier is a copy of the M2/Level-2 strict contract (not imported: Level 3 stays
independent of the code of the other collectors).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

OK = "OK"
EMPTY = "EMPTY"                # the generic documented no-data envelope
NO_DATA_ET = "NO_DATA_ET"      # ET's archived no-data answer: statusCode 500 "Data NOT Fetch", data []
API_ERROR = "API_ERROR"
TRANSIENT = "TRANSIENT"
PERMANENT = "PERMANENT"
AUTH = "AUTH"
SCHEMA_ERROR = "SCHEMA_ERROR"
UNKNOWN = "UNKNOWN"
REDIRECT = "REDIRECT"
NO_DATA_KINDS = (EMPTY, NO_DATA_ET)

TRANSIENT_HTTP = {408, 425, 429, 500, 502, 503, 504}
AUTH_HTTP = {401, 403}
APP_RATE_LIMIT = {429, 503}
NO_DATA_STATUS = 500
NO_DATA_MESSAGE = "no data found for the given criteria"
ET_NO_DATA_MESSAGE = "data not fetch"
ENVELOPE_FIELDS = ("statusCode", "message", "data")
PAGINATION_INT_FIELDS = ("totalPages", "totalElements", "totalRecords", "total", "totalCount",
                         "number", "pageNumber", "currentPage", "page", "size", "numberOfElements", "count")
TOTAL_RECORD_FIELDS = ("totalElements", "totalRecords", "total", "totalCount")
RETRYABLE_SCHEMA_PREFIXES = ("invalid JSON", "invalid UTF-8")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ROW_FIELDS = ("stateName", "stateCode", "districtName", "date", "dataValue")
REQUIRED_ROW_FIELDS = ("date", "dataValue")


class ContractBlocked(RuntimeError):
    pass


class _StrictJSONError(ValueError):
    pass


def _no_constants(name: str) -> Any:
    raise _StrictJSONError(f"non-standard JSON constant {name}")


def _no_duplicate_keys(pairs):
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise _StrictJSONError(f"duplicate key {k!r}")
        out[k] = v
    return out


def decode_strict(body: bytes | None) -> Any:
    try:
        text = (body or b"").decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"invalid UTF-8: {exc}") from exc
    try:
        return json.loads(text, parse_constant=_no_constants, object_pairs_hook=_no_duplicate_keys)
    except ValueError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc


def _msg_is(message: Any, expected: str) -> bool:
    return isinstance(message, str) and message.strip().rstrip(".").casefold() == expected


@dataclass(frozen=True)
class Classified:
    kind: str
    api_status_code: int | None = None
    api_message: str | None = None
    records: list | None = None
    detail: str | None = None
    body: Any = None


def classify(http_status: int | None, body: bytes | None, network_error: str | None = None) -> Classified:
    if network_error is not None or http_status is None:
        return Classified(TRANSIENT, detail=network_error or "no HTTP status")
    preview = (body or b"")[:200].decode("utf-8", errors="replace")
    if 300 <= http_status < 400:
        return Classified(REDIRECT, detail=f"HTTP {http_status} redirect not followed")
    if http_status in AUTH_HTTP:
        return Classified(AUTH, detail=f"HTTP {http_status}: {preview}")
    if http_status in TRANSIENT_HTTP:
        if http_status == 500 and b"could not be parsed" in (body or b""):
            return Classified(PERMANENT, detail=f"HTTP 500 date parse error: {preview}")
        return Classified(TRANSIENT, detail=f"HTTP {http_status}: {preview}")
    if http_status != 200:
        return Classified(PERMANENT, detail=f"HTTP {http_status}: {preview}")
    try:
        obj = decode_strict(body)
    except ValueError as exc:
        return Classified(SCHEMA_ERROR, detail=str(exc))
    if not isinstance(obj, dict):
        return Classified(SCHEMA_ERROR, detail=f"expected a JSON object, got {type(obj).__name__}")
    missing = [k for k in ENVELOPE_FIELDS if k not in obj]
    if missing:
        return Classified(SCHEMA_ERROR, detail=f"envelope field(s) missing: {missing}", body=obj)
    sc, msg, data = obj["statusCode"], obj["message"], obj["data"]
    if not isinstance(sc, int) or isinstance(sc, bool):
        return Classified(SCHEMA_ERROR, detail="statusCode is not an integer", body=obj)
    if not isinstance(msg, str):
        return Classified(SCHEMA_ERROR, sc, detail="message is not a string", body=obj)
    extra = sorted(k for k in obj if k not in ENVELOPE_FIELDS and k not in PAGINATION_INT_FIELDS)
    if extra:
        return Classified(UNKNOWN, sc, msg, detail=f"unexpected envelope field(s) {extra}: source contract changed",
                          body=obj)
    bad_meta = [k for k in obj if k in PAGINATION_INT_FIELDS and (not isinstance(obj[k], int) or isinstance(obj[k], bool))]
    if bad_meta:
        return Classified(SCHEMA_ERROR, sc, msg, detail=f"pagination field(s) not integers: {bad_meta}", body=obj)
    if sc == 200:
        if not isinstance(data, list):
            return Classified(SCHEMA_ERROR, sc, msg, detail=f"statusCode 200 but data is {type(data).__name__}", body=obj)
        if any(not isinstance(r, dict) for r in data):
            return Classified(SCHEMA_ERROR, sc, msg, detail="data rows are not all objects", body=obj)
        if not data:
            return Classified(UNKNOWN, sc, msg, [], detail="statusCode 200 with an empty data list (undocumented)",
                              body=obj)
        return Classified(OK, sc, msg, data, body=obj)
    if sc in APP_RATE_LIMIT:
        return Classified(TRANSIENT, sc, msg, detail=f"application statusCode {sc}: {msg[:200]}", body=obj)
    for expected, kind in ((NO_DATA_MESSAGE, EMPTY), (ET_NO_DATA_MESSAGE, NO_DATA_ET)):
        if _msg_is(msg, expected):
            if sc == NO_DATA_STATUS and isinstance(data, list) and not data:
                return Classified(kind, sc, msg, [], body=obj)
            return Classified(UNKNOWN, sc, msg, detail=f"no-data message with statusCode={sc}: not the archived form",
                              body=obj)
    return Classified(API_ERROR, sc, msg, detail=f"API statusCode={sc}: {msg[:200]}", body=obj)


def is_retryable(cls: Classified) -> bool:
    return cls.kind == TRANSIENT or (cls.kind == SCHEMA_ERROR and (cls.detail or "").startswith(RETRYABLE_SCHEMA_PREFIXES))


def total_metadata(body: Any) -> dict[str, int]:
    out = {}
    if isinstance(body, dict):
        for key in PAGINATION_INT_FIELDS:
            v = body.get(key)
            if isinstance(v, int) and not isinstance(v, bool):
                out[key] = v
    return out


def data_params(state: str, district: str, agency: str, startdate: str, enddate: str,
                page: int, size: int, download: bool = False) -> dict[str, str]:
    for label, v in (("startdate", startdate), ("enddate", enddate)):
        if not DATE_RE.match(v):
            raise ValueError(f"{label} must be YYYY-MM-DD, got {v!r}")
        date.fromisoformat(v)
    if enddate < startdate:
        raise ValueError(f"enddate {enddate} before startdate {startdate}")
    if page < 0:
        raise ValueError("page must be >= 0")
    if not 1 <= size <= 1000:
        raise ValueError("size must be within 1..1000 (documented maximum)")
    for label, v in (("stateName", state), ("districtName", district), ("agencyName", agency)):
        if not v or v != v.strip():
            raise ValueError(f"{label} must be non-empty without surrounding whitespace: {v!r}")
    return {"stateName": state, "districtName": district, "agencyName": agency,
            "startdate": startdate, "enddate": enddate,
            "download": "true" if download else "false", "page": str(page), "size": str(size)}


def payload_states(code: str) -> dict:
    return {"datasetcode": code}


def payload_districts(code: str, statecode: str) -> dict:
    return {"statecode": str(statecode), "datasetcode": code}


def payload_agencies(code: str, district_id: str) -> dict:
    return {"district_id": str(district_id), "datasetcode": code, "localriverid": 0, "tributaryid": 0}


def _norm(text: Any) -> str:
    return re.sub(r"[^a-z]", "", str(text or "").casefold())


class NoCatalogueCode(RuntimeError):
    """The catalogue lists NO ET dataset. A fact to record, never a gap to fill with another dataset's code."""


def select_dataset_code(rows: list[dict], match_terms: list[str], configured: str | None) -> tuple[str, dict, list[dict]]:
    """(code, catalogue row, other ET-like rows). ContractBlocked unless exactly one exact match."""
    entries = [r for r in rows if isinstance(r, dict) and isinstance(r.get("datasetcode"), str) and r["datasetcode"]]
    desc = lambda r: next((r.get(f) for f in ("datasetdescription", "datasetname", "description") if r.get(f)), "")
    related = [r for r in entries if "evapo" in _norm(desc(r)) or "transpiration" in _norm(desc(r))]
    if configured:
        hits = [r for r in entries if r["datasetcode"] == configured]
        if len(hits) != 1:
            raise ContractBlocked(f"configured dataset_code {configured!r} is not listed exactly once in the catalogue")
        return configured, hits[0], [r for r in related if r is not hits[0]]
    terms = {_norm(t) for t in match_terms}
    hits = [r for r in entries if _norm(desc(r)) in terms]
    codes = sorted({r["datasetcode"] for r in hits})
    if not codes and not related:
        listing = "; ".join(f"{r.get('datasetcode')}={desc(r)}" for r in entries)
        raise NoCatalogueCode(f"source catalogue lists no evapotranspiration dataset (0 exact and 0 ET-like rows; "
                              f"rows: {listing[:2000]}). No other dataset's code is substituted.")
    if len(codes) != 1:
        listing = "; ".join(f"{r.get('datasetcode')}={desc(r)}" for r in (related or entries))
        raise ContractBlocked(f"source catalogue gives {len(codes)} exact ET dataset codes {codes}; ET-like rows: "
                              f"{listing[:2000]}. Set source.dataset_code from this evidence (distinct ET products "
                              f"are never merged).")
    hit = [r for r in hits if r["datasetcode"] == codes[0]][0]
    return codes[0], hit, [r for r in related if r["datasetcode"] != codes[0]]


def echo_problems(rows: list[dict], code: str) -> list[str]:
    bad = sorted({str(r.get("datasetcode")) for r in rows if isinstance(r, dict)
                  and "datasetcode" in r and r.get("datasetcode") != code})
    return [f"rows echo datasetcode {bad}, expected {code!r}"] if bad else []


def record_key(rec: dict) -> str:
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def page_signature(records: list[dict]) -> str:
    return hashlib.sha256("\n".join(record_key(r) for r in records).encode("utf-8")).hexdigest()


def row_date(rec: dict) -> str | None:
    """The observation date exactly as sent (first 10 characters only when it is a YYYY-MM-DD prefix)."""
    v = rec.get("date")
    return v[:10] if isinstance(v, str) and DATE_RE.match(v[:10]) else None


def row_problems(records: list[dict], state: str) -> list[str]:
    out = []
    missing = sum(1 for r in records if any(f not in r for f in REQUIRED_ROW_FIELDS))
    if missing:
        out.append(f"{missing} row(s) lack one of {REQUIRED_ROW_FIELDS}")
    bad_date = sum(1 for r in records if "date" in r and row_date(r) is None)
    if bad_date:
        out.append(f"{bad_date} row(s) with an unparseable date")
    wrong_state = sorted({str(r.get("stateName")) for r in records
                          if r.get("stateName") is not None and _norm(r.get("stateName")) != _norm(state)})
    if wrong_state:
        out.append(f"rows for another state {wrong_state} (requested {state})")
    return out


def window_split_rows(records: list[dict], start: str, end: str) -> tuple[int, int, int]:
    """(in window, end+1 rows, other out-of-window rows). Rows are never edited."""
    from datetime import timedelta
    following = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    inside = plus1 = other = 0
    for r in records:
        d = row_date(r)
        if d is not None and start <= d <= end:
            inside += 1
        elif d == following:
            plus1 += 1
        else:
            other += 1
    return inside, plus1, other
