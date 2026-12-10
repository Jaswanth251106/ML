"""India-WRIS groundwater API contract: request parameters and response classification.

Response classification follows the legacy pilot collector's ``classify_response``
(``E:\\classification model\\level1_groundwater\\src\\api_client.py``; component C01 in the M1 audit),
extended to work on raw bytes, to separate permanent from transient HTTP errors and to recognise
the empty-result envelope only by its exact source message.

M2 correction (Codex review): ``classify`` is the single response contract. Collection, ledger
recovery, ``verify`` and export all call it on the archived bytes, so a body cannot be accepted
by one and rejected by another. The contract is strict:

- the body must be valid UTF-8 (no replacement characters) and valid JSON (no NaN/Infinity, no
  duplicate keys);
- the envelope must be exactly ``{statusCode, message, data}``, plus optional, typed pagination
  metadata. Any other top-level field means the source changed: UNKNOWN, never accepted;
- ``statusCode`` must be an integer and ``message`` a string;
- the documented no-data envelope is statusCode 500, the exact message "No data found for the
  given criteria." and ``data == []``. Every other empty shape (``data: {}``, ``data: null``,
  statusCode 200 with ``[]``) is UNKNOWN and needs review;
- an application-level 429 or 503 inside an HTTP 200 is a rate limit (TRANSIENT), never data and
  never empty.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

# Classifications of one HTTP attempt
OK = "OK"                      # statusCode 200 with a non-empty data list
EMPTY = "EMPTY"                # the source's documented "no data" envelope (exact form only)
API_ERROR = "API_ERROR"        # application error envelope (statusCode != 200, not "no data")
TRANSIENT = "TRANSIENT"        # 408/429/5xx/network, or application-level 429/503: retry with backoff
PERMANENT = "PERMANENT"        # 400/404/405/...: do not retry
AUTH = "AUTH"                  # 401/403: stop, needs a person
SCHEMA_ERROR = "SCHEMA_ERROR"  # HTTP 200 but body is not valid UTF-8 JSON in the expected types
UNKNOWN = "UNKNOWN"            # well-formed JSON whose meaning is not documented: operator review
REDIRECT = "REDIRECT"          # HTTP 3xx: never followed (deny by default), operator review

TRANSIENT_HTTP = {408, 425, 429, 500, 502, 503, 504}
AUTH_HTTP = {401, 403}
APP_RATE_LIMIT = {429, 503}    # application statusCode inside an HTTP 200 body
NO_DATA_STATUS = 500
NO_DATA_MESSAGE = "no data found for the given criteria"
NO_DATA_MESSAGES = (NO_DATA_MESSAGE,)
ENVELOPE_FIELDS = ("statusCode", "message", "data")
# Optional pagination metadata the contract tolerates (none is sent by the live API). Integer-valued.
PAGINATION_INT_FIELDS = ("totalPages", "totalElements", "totalRecords", "total", "totalCount",
                         "number", "pageNumber", "currentPage", "page", "size", "numberOfElements", "count")
TOTAL_RECORD_FIELDS = ("totalElements", "totalRecords", "total", "totalCount")
PAGE_INDEX_FIELDS = ("number", "pageNumber", "currentPage", "page")
RETRYABLE_SCHEMA_PREFIXES = ("invalid JSON", "invalid UTF-8")   # a corrupted transfer may succeed on retry
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RECORD_FIELDS_EXPECTED = ("stationCode", "dataTime", "dataValue")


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
    """Strict UTF-8 + strict JSON. Raises ValueError with a message starting 'invalid UTF-8' / 'invalid JSON'."""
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


def data_params(state: str, district: str, agency: str, startdate: str, enddate: str,
                page: int, size: int, download: bool = False) -> dict[str, str]:
    """Query parameters for POST /Dataset/Ground Water Level (dates inclusive, YYYY-MM-DD)."""
    for label, v in (("startdate", startdate), ("enddate", enddate)):
        if not DATE_RE.match(v):
            raise ValueError(f"{label} must be YYYY-MM-DD, got {v!r}")
        date.fromisoformat(v)
    if enddate < startdate:
        raise ValueError(f"enddate {enddate} before startdate {startdate}")
    if page < 0:
        raise ValueError("page must be >= 0 (zero-based)")
    if not 1 <= size <= 1000:
        raise ValueError("size must be within 1..1000 (documented maximum)")
    for label, v in (("stateName", state), ("districtName", district), ("agencyName", agency)):
        if not v or v != v.strip():
            raise ValueError(f"{label} must be non-empty and have no surrounding whitespace: {v!r}")
    return {"stateName": state, "districtName": district, "agencyName": agency,
            "startdate": startdate, "enddate": enddate,
            "download": "true" if download else "false", "page": str(page), "size": str(size)}


def classify_openapi(http_status: int | None, body: bytes | None, network_error: str | None = None) -> Classified:
    """The OpenAPI document is not a data envelope: OK when it is JSON with an ``openapi`` version and ``paths``."""
    if network_error is not None or http_status is None or http_status != 200:
        return classify(http_status, body, network_error)
    try:
        obj = decode_strict(body)
    except ValueError as exc:
        return Classified(SCHEMA_ERROR, detail=str(exc))
    if isinstance(obj, dict) and obj.get("openapi") and isinstance(obj.get("paths"), dict):
        return Classified(OK, detail=f"OpenAPI {obj['openapi']} with {len(obj['paths'])} paths", body=obj)
    return Classified(SCHEMA_ERROR, detail="not an OpenAPI document")


def classify(http_status: int | None, body: bytes | None, network_error: str | None = None) -> Classified:
    """Classify one attempt from the HTTP status and the exact body bytes."""
    if network_error is not None or http_status is None:
        return Classified(TRANSIENT, detail=network_error or "no HTTP status")
    preview = (body or b"")[:200].decode("utf-8", errors="replace")   # for the error detail only
    if 300 <= http_status < 400:
        return Classified(REDIRECT, detail=f"HTTP {http_status} redirect not followed (deny by default)")
    if http_status in AUTH_HTTP:
        return Classified(AUTH, detail=f"HTTP {http_status}: {preview}")
    if http_status in TRANSIENT_HTTP:
        # India-WRIS also answers malformed dates with HTTP 500; that is permanent, not transient.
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
        return Classified(SCHEMA_ERROR, detail=f"expected a JSON object, got {type(obj).__name__}", body=obj)
    missing = [k for k in ENVELOPE_FIELDS if k not in obj]
    if missing:
        return Classified(SCHEMA_ERROR, detail=f"envelope field(s) missing: {missing}", body=obj)
    sc, msg, data = obj["statusCode"], obj["message"], obj["data"]
    if not isinstance(sc, int) or isinstance(sc, bool):
        return Classified(SCHEMA_ERROR, detail=f"statusCode is {type(sc).__name__}, not an integer", body=obj)
    if not isinstance(msg, str):
        return Classified(SCHEMA_ERROR, sc, detail=f"message is {type(msg).__name__}, not a string", body=obj)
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
        bad = [i for i, r in enumerate(data) if not isinstance(r, dict)]
        if bad:
            return Classified(SCHEMA_ERROR, sc, msg, detail=f"{len(bad)} records are not objects", body=obj)
        if not data:
            # undocumented: success status with nothing in it is neither data nor the no-data envelope
            return Classified(UNKNOWN, sc, msg, [], detail="statusCode 200 with an empty data list (undocumented)",
                              body=obj)
        return Classified(OK, sc, msg, data, body=obj)
    if sc in APP_RATE_LIMIT:
        return Classified(TRANSIENT, sc, msg, detail=f"application statusCode {sc} (rate limit / unavailable): "
                                                     f"{msg[:200]}", body=obj)
    if is_no_data_message(msg):
        if sc == NO_DATA_STATUS and isinstance(data, list) and not data:
            return Classified(EMPTY, sc, msg, [], body=obj)
        return Classified(UNKNOWN, sc, msg, detail=f"no-data message with statusCode={sc} and data "
                                                   f"{type(data).__name__} {data!r:.40}: not the documented envelope",
                          body=obj)
    return Classified(API_ERROR, sc, msg, detail=f"API statusCode={sc}: {msg[:200]}", body=obj)


def is_retryable(cls: Classified) -> bool:
    return cls.kind == TRANSIENT or (cls.kind == SCHEMA_ERROR and (cls.detail or "").startswith(RETRYABLE_SCHEMA_PREFIXES))


def total_metadata(body: Any) -> dict[str, int]:
    """Pagination metadata the source sent, if any (the archived live contract shows none)."""
    out = {}
    if isinstance(body, dict):
        for key in PAGINATION_INT_FIELDS:
            v = body.get(key)
            if isinstance(v, int) and not isinstance(v, bool):
                out[key] = v
    return out


def master_payload_states(dataset_code: str) -> dict:
    return {"datasetcode": dataset_code}


def master_payload_districts(dataset_code: str, statecode: str) -> dict:
    return {"statecode": str(statecode), "datasetcode": dataset_code}


def master_payload_agencies(dataset_code: str, district_id: str) -> dict:
    return {"district_id": str(district_id), "datasetcode": dataset_code, "localriverid": 0, "tributaryid": 0}
