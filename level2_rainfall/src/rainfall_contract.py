"""India-WRIS rainfall source contract: request parameters, response classification, record identity.

The envelope classifier is a self-contained copy of the stable M2 groundwater contract
(``level1_groundwater/src/api_contract.py``, M2 Revision 7). It is copied, not imported, so the running
groundwater collector's code is never touched and a later groundwater change cannot alter rainfall
behaviour. Source basis for rainfall:

- ``POST /Dataset/RainFall`` (OpenAPI operation ``getRainF``): query parameters stateName, districtName,
  agencyName, startdate, enddate (YYYY-MM-DD), download (boolean, default false), page (>= 0) and
  size (1..1000). No authentication. Archived OpenAPI: data/raw/groundwater/m2_sample/responses/openapi.
- Envelope ``{statusCode, message, data}``; data rows are station observations (stationCode, stationName,
  latitude, longitude, agencyName, state, district, datatypeCode, description, dataValue, dataTime, unit, ...),
  confirmed read-only from archived legacy CWC rainfall pages (D:/AquaViz_Rainfall_7Years).
- The documented no-data envelope is statusCode 500, message "No data found for the given criteria.",
  ``data == []`` (identical to groundwater, confirmed in the same legacy pages).
- Master lists are keyed by ``datasetcode``. The rainfall code is resolved from the source catalogue
  ``POST /DataSet/DataSetList`` (rows: datasetcode, datasetdescription), never invented.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

OK = "OK"
EMPTY = "EMPTY"
API_ERROR = "API_ERROR"
TRANSIENT = "TRANSIENT"
PERMANENT = "PERMANENT"
AUTH = "AUTH"
SCHEMA_ERROR = "SCHEMA_ERROR"
UNKNOWN = "UNKNOWN"
REDIRECT = "REDIRECT"

TRANSIENT_HTTP = {408, 425, 429, 500, 502, 503, 504}
AUTH_HTTP = {401, 403}
APP_RATE_LIMIT = {429, 503}
NO_DATA_STATUS = 500
NO_DATA_MESSAGE = "no data found for the given criteria"
ENVELOPE_FIELDS = ("statusCode", "message", "data")
PAGINATION_INT_FIELDS = ("totalPages", "totalElements", "totalRecords", "total", "totalCount",
                         "number", "pageNumber", "currentPage", "page", "size", "numberOfElements", "count")
TOTAL_RECORD_FIELDS = ("totalElements", "totalRecords", "total", "totalCount")
RETRYABLE_SCHEMA_PREFIXES = ("invalid JSON", "invalid UTF-8")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Source fields seen in archived rainfall rows. Every field is kept verbatim whether listed or not.
RECORD_FIELDS = ("stationCode", "stationName", "stationType", "latitude", "longitude", "agencyName", "state",
                 "district", "majorBasin", "tributary", "dataAcquisitionMode", "stationStatus", "tehsil", "block",
                 "village", "datatypeCode", "description", "dataValue", "dataTime", "unit")
REQUIRED_RECORD_FIELDS = ("stationCode", "dataTime", "dataValue")


class ContractBlocked(RuntimeError):
    """A source contract element could not be established from source evidence: stop, do not guess."""


class _StrictJSONError(ValueError):
    pass


def _no_constants(name: str) -> Any:
    raise _StrictJSONError(f"non-standard JSON constant {name}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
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


def is_no_data_message(message: Any) -> bool:
    return isinstance(message, str) and message.strip().rstrip(".").casefold() == NO_DATA_MESSAGE


@dataclass(frozen=True)
class Classified:
    kind: str
    api_status_code: int | None = None
    api_message: str | None = None
    records: list | None = None
    detail: str | None = None
    body: Any = None


def classify(http_status: int | None, body: bytes | None, network_error: str | None = None) -> Classified:
    """Classify one attempt from the HTTP status and the exact body bytes (strict envelope contract)."""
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
    if is_no_data_message(msg):
        if sc == NO_DATA_STATUS and isinstance(data, list) and not data:
            return Classified(EMPTY, sc, msg, [], body=obj)
        return Classified(UNKNOWN, sc, msg, detail=f"no-data message with statusCode={sc}: not the documented envelope",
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
    """Query parameters for POST /Dataset/RainFall (dates inclusive, YYYY-MM-DD; page zero-based)."""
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


def select_dataset_code(rows: list[dict], match_terms: list[str], configured: str | None) -> tuple[str, dict]:
    """Pick the rainfall datasetcode from the source catalogue. Raises ContractBlocked unless unambiguous."""
    entries = [r for r in rows if isinstance(r, dict) and isinstance(r.get("datasetcode"), str) and r["datasetcode"]]
    if configured:
        hits = [r for r in entries if r["datasetcode"] == configured]
        if len(hits) != 1:
            raise ContractBlocked(f"configured dataset_code {configured!r} is not listed exactly once in the source "
                                  f"catalogue ({len(entries)} datasets)")
        return configured, hits[0]
    terms = {_norm(t) for t in match_terms}
    hits = [r for r in entries
            if any(_norm(r.get(f)) in terms for f in ("datasetdescription", "datasetname", "description"))]
    codes = sorted({r["datasetcode"] for r in hits})
    if len(codes) != 1:
        listing = "; ".join(f"{r.get('datasetcode')}={r.get('datasetdescription') or r.get('datasetname')}"
                            for r in entries)
        raise ContractBlocked(f"source catalogue gives {len(codes)} rainfall dataset codes {codes}; "
                              f"set source.dataset_code from this evidence: {listing[:2000]}")
    return codes[0], [r for r in hits if r["datasetcode"] == codes[0]][0]


def echo_problems(rows: list[dict], code: str) -> list[str]:
    """Master rows echo their datasetcode; a different echo means the code was not applied."""
    bad = sorted({str(r.get("datasetcode")) for r in rows if isinstance(r, dict)
                  and "datasetcode" in r and r.get("datasetcode") != code})
    return [f"rows echo datasetcode {bad}, expected {code!r}"] if bad else []


def record_key(rec: dict) -> str:
    """Exact identity of one source row: canonical JSON of every field (type-aware, order-independent)."""
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def page_signature(records: list[dict]) -> str:
    return hashlib.sha256("\n".join(record_key(r) for r in records).encode("utf-8")).hexdigest()


def record_problems(records: list[dict]) -> list[str]:
    """Rows lacking any required field are a schema change: reported, never repaired."""
    missing = sum(1 for r in records if any(f not in r for f in REQUIRED_RECORD_FIELDS))
    return [f"{missing} row(s) lack one of {REQUIRED_RECORD_FIELDS}"] if missing else []
