# Legacy inspection notes (preliminary, 2026-12-02)

> **Superseded by the M1 audit** (`docs/milestone_reports/M1_existing_assets_audit.md` and
> `data/audit/m1/`). Where they differ, the M1 audit wins; for example, `E:\classification model`
> was found in the Recycle Bin, and the D: data folders were found during M1.
>
> **Original status: preliminary input to M1.** These notes come from a read-only
> look at the legacy folders before M0. They are not a reuse decision. Anything about the
> India-WRIS API below is what archived legacy files show. It has **not** been verified
> against the live service; that is M2 work. References to `src/aquaviz` and
> `config/level1_groundwater.json` describe an early scaffold that M0 replaced. Per-stage code
> now lives in `level1_groundwater/`, `level2_rainfall/` and the other stage folders.

Both source folders are read-only. Nothing below is imported from them at runtime. Useful
code will be copied and adapted, with its origin noted in a comment.

Note: `E:\classification model` does not exist. The earlier collector is in
`E:\MODEL\AquaViz_ML`.

## E:\MODEL\AquaViz_ML: Tamil Nadu groundwater collector (Nov 30, 2026)

| File | Lines | Reuse |
|---|---|---|
| `scripts/collect_tamil_nadu_groundwater.py` | 840 | **High.** curl.exe transport with per-curl-exit retry table and Retry-After handling; sha256 archive of every body + headers; JSONL request log; SQLite page checkpoint keyed by (job, page); repeated-page signature check; Decimal-preserving record serialization; atomic export publish with Windows lock retries; `msvcrt` single-instance lock. |
| `scripts/probe_tamil_nadu_groundwater.py` | 166 | Medium. OpenAPI fetch + `$ref` expansion to confirm the query contract. |
| `scripts/tamil_nadu_groundwater_roster.py` | 53 | Low (TN only). District spelling aliases are useful seed data. |
| `scripts/test_tamil_nadu_collection.py` | 201 | **High.** Offline tests: interrupted-resume, repeated page, corrupt archive, 500 envelopes, Retry-After, locked-file publish, conflicting variants. |
| `archive/.../openapi-*.body` | | Archived OpenAPI spec. **Proposed** reference fixture; not copied (no files copied as of M0). |
| `archive/.../collection/*.body` (1438) | | Real response pages. **Proposed** source of test fixtures for M2; none copied into this workspace yet. |

What that run established about the API:

- `POST /Dataset/Ground Water Level` with query-string parameters; JSON envelope
  `{statusCode, message, data:[...]}`.
- An empty result is **HTTP 200 with `{"statusCode":500,"message":"No data found for the given criteria.","data":[]}`**. It means "no rows", not a server error.
- Row fields: `stationCode stationName stationType latitude longitude agencyName state district
  tehsil block village majorBasin tributary dataAcquisitionMode stationStatus datatypeCode
  description dataValue dataTime unit wellType wellDepth wellAquiferType`.
- `dataAcquisitionMode` is `Manual` or `Telemetric` in the same response, so mode cannot be
  filtered at query time. It is split at export.
- Telemetric pairs are dense: Cuddalore/CGWB reached page 8 at size 1000 in one 90-day window.
- Agencies seen in TN: `CGWB`, `Tamil Nadu SW GW`.
- No master endpoint for states, districts or agencies exists in the OpenAPI spec.
  `/gwl_stations` was probed and is unverified.

Weaknesses to fix rather than copy:

1. TN-only, hardcoded district list and aliases. Nationwide needs data-driven discovery.
2. The audit re-reads every archived page on each run, which will not scale to about 50k nationwide windows. Export must be incremental.
3. The run stopped on a DNS outage (curl 6) at Cuddalore page 8 and recorded 0 of 21,156 windows complete. Long outages need a pause-and-resume path, not a hard stop.
4. A stale failure row (Chennai/CGWB 2018-Q1 page 1) points at a body that is the valid
   empty envelope. Failure rows must be cleared or re-validated on resume.
5. It backfilled to 1900. We start at 2020-01-01.

## E:\Aqua

| Path | Reuse |
|---|---|
| `ET/collect_et.py` (862) + `ET/test_collect_et.py` | **High for Level 3.** Same API family. Its `Client` class (interval pacing, official-origin check, sharded `responses/ab/<uuid>.json` archive) is the cleaner transport design and is the base for `common/http.py`. ET agency = `NRSC VIC MODEL`. |
| `data/raw/india_wris/evapotranspiration/` (54 MB, 3856 files) | TN ET from an earlier run. Reference and cross-check only; not re-used as nationwide data. |
| `Ground Water/*.csv` (NWDP bulk, TN SW GW only: manual quarterly 1991-2020, telemetry 6-hourly 1991-2025) | Cross-check for TN SW GW. Carries **LGD state and district codes**. Sign conventions are **source-specific and unverified**. The first sample rows of these TN SW GW telemetry CSVs show negative values, and the two CGWB manual rows in the legacy India-WRIS sample were positive. That is not a general rule: the earlier `E:\Aqua` audit also records positive telemetry readings. Conventions must be determined per source, agency and mode from verified data in M2. Raw signs are preserved, and any normalization happens only in processing, documented. |
| `Rainfall/*.csv` (NWDP bulk, TN) | Cross-check for Level 2. |
| `level1/config.json` | Class taxonomy and SoE thresholds (Safe ≤70, Semi-Critical ≤90, Critical ≤100, OE >100), and leakage/temporal-cutoff policy. Reused for Model 3. |
| `firka/`, `level2`–`level4*`, `models/` | TN firka-level labels (GEC 2025) and pilot models. Relevant to Model 3, not Level 1. |
| `TAMILNADU/*.shp` | TN boundaries. Model 3 / spatial joins later. |

## Environment

Python 3.13.14; pandas 3.1.1, requests 2.33.1 available; pyarrow and pytest are **not**
installed. Level 1 uses the stdlib only (sqlite3, json, subprocess with
`C:\Windows\System32\curl.exe`), and tests use `unittest`. E: has 119 GB free.
