# ADR-0016 — National Water Data Portal (NWDP) bulk files as a second official source

- **Status:** Proposed by the implementing agent (Claude Code), 2026-12-04. Subject to an independent
  review by a separate Claude Code session (ADR-0013) and the user's authorization. No milestone status
  was changed; `MILESTONES.md` and `config/project.json` were not edited.
- **Relates to:** ADR-0012/0014/0015 (India-WRIS collectors, unchanged), ADR-0013 (verification workflow).
- **New dependencies:** none. The standard library only (`urllib`, `ssl`, `sqlite3`, `csv`, `gzip`, `ctypes`).

## Context
The India-WRIS collectors fetch groundwater and rainfall data one small window at a time, behind an
authorization gate and a request-rate policy. On 2026-12-04 most of their four-state windows were still
pending (groundwater 10,027 PENDING of about 16,000; rainfall 2,057 PENDING of about 2,670).

The National Water Data Portal (`https://nwdp.nwic.gov.in`, NWIC, Ministry of Jal Shakti) publishes the same
agencies' station observations as whole CSV files:
- It is a CKAN 2.11 catalogue.
- Licence "Other (Open)", "Data Access Control: Public". No login, CAPTCHA or registration.
- HTTP Range and ETag are supported, and a publisher MD5 is stored in the catalogue (`hash`).

## Decision
1. **NWDP is a separate source with its own pipeline** (`level_nwdp_bulk/`). It has its own:
   - config: `config/nwdp_bulk.json`;
   - download checkpoint and lock: `data/checkpoints/nwdp_bulk.sqlite`;
   - processing checkpoint: `data/checkpoints/nwdp_processing.sqlite`;
   - raw store: `data/raw/nwdp/`;
   - outputs: `data/processed/nwdp/`, `data/audit/nwdp/`;
   - logs: `logs/nwdp_collection/`.

   It does not touch the India-WRIS gate, budgets, authorization counters, request-rate policy,
   checkpoints or processes. It reads India-WRIS raw archives read-only, and reads its checkpoints only
   through a SQLite backup snapshot.
2. **Destination is pinned:**
   - HTTPS on `nwdp.nwic.gov.in`, port 443, no credentials in the URL, redirects not followed.
   - The config loader refuses any other host list, and any concurrency other than 1 (one file at a
     time, 2 s between files, back-off on 429/5xx).
   - 401/403 is reported and never retried or bypassed.
3. **Raw files are evidence:**
   - Downloads stream into `_partial/` and resume with `Range` + `If-Range`.
   - Before acceptance, a file is checked for size, emptiness, HTML instead of data, and MD5 against the
     publisher hash. A mismatch triggers a second full transfer; if it yields identical bytes, the file is
     recorded as `PUBLISHER_MD5_MISMATCH_REPRODUCIBLE`.
   - Accepted files are stored content-addressed (`<sha256-16>__<name>`) with a `.meta.json` sidecar, and
     both are set read-only.
   - A new catalogue version creates a new download row; old raw files are never replaced.
4. **Normalization keeps source semantics:**
   - Values are kept as received: no sign flip (telemetric depths are negative, manual depths positive),
     and no unit conversion. Unknown units stay `UNKNOWN`.
   - Rows before 2020-01-01 are counted, not normalized.
   - Future-dated, unparseable, missing, negative-rainfall and conflicting rows are quarantined. Where one
     station and time carry different values, **all** of them are quarantined; no value is chosen.
   - IMD `Daily Normal` is stored only as `normal_value` and never as an observation. Monthly values are
     never expanded to daily.
   - District rainfall is never assigned to firkas or stations.
   - Station identity (agency, id/name, district, coordinates) is preserved as published. Labels that
     contradict the coordinates are reported, not corrected.
   - Mode and frequency are taken from the file's value header (then the resource name), because package
     metadata was seen to contradict the data. Each disagreement is recorded.
5. **Comparison with India-WRIS is evidence-based and non-binding:**
   - Stations are paired one-to-one only by coordinates (≤ 0.001°) and the same mode. Otherwise a pair needs
     the same name in the same LGD district and mode, and is marked uncertain.
   - Station-days are counted as both, only-NWDP or only-India-WRIS. Values are compared only at identical
     timestamps.
   - The per-district source selection is a recommendation for the operator. It never stops, narrows or
     reconfigures a collector.

## Consequences
- Four-state and nationwide coverage can be measured from NWDP files in hours instead of weeks of windowed
  API calls. Until the India-WRIS collections finish, "only NWDP" counts include windows that India-WRIS has
  simply not fetched yet.
- **Known conflict:** the group Y static test
  `test_j_only_the_transport_module_imports_a_network_library` expects only
  `level1_groundwater/src/transport.py` to import network modules.
  - It already fails before this change: `level2_rainfall`, `level3_evapotranspiration`, `level4_geography`
    and `level4_labels` modules, plus `.venv_geo` site-packages, are flagged.
  - `level_nwdp_bulk/download.py` adds one more entry.
  - The NWDP fetcher is outside the India-WRIS boundary by design (another host, no India-WRIS endpoint).
    The test's scope needs an owner decision; this session did not edit it.
- The level1 test suite guards the live `data/` tree and reports any change by a running process (including
  this pipeline) as corruption. It must be run when no collector or NWDP job is writing.
