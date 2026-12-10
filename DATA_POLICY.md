# Data Policy — AquaViz Model 3

## 1. Immutability of raw data
- Everything under `data/raw/` is written once, exactly as received from the source, and never
  edited afterwards.
- Raw API responses are stored before parsing. A correction is a new derived file in
  `data/processed/`, never an edit of a raw file.
- No agent deletes raw data. If a raw file is believed to be corrupt, it is quarantined
  (moved within `data/raw/` and recorded in the audit), not deleted.

## 2. Source provenance
Every raw file has this provenance in its log or manifest:
- Source name.
- Exact request: URL and all **non-secret** parameters (see redaction below).
- Retrieval time in UTC.
- HTTP status.
- SHA-256 checksum of the stored file.

**Credential redaction.** Before a request is written to any log, manifest, checkpoint or
archive, every credential-bearing value is replaced with `[REDACTED]`, keeping the parameter
or header name. This covers API keys, tokens, passwords, session cookies, `Authorization`
headers, and signed-URL signatures. Raw response headers are stored only after `Set-Cookie`
and other credential headers have been redacted the same way. The redacted request must still
identify exactly which data was asked for.

For GEC labels, record:
- Publication title.
- Issuing authority.
- Assessment year.
- URL or file checksum.
- Page or table reference.

## 3. Units and timestamps
- Store values and units exactly as the source provides them. Unit conversion happens only in
  processing, and is documented.
- Sign conventions (for example, depth below ground as positive or negative) are recorded for
  each source and agency, and normalised only in processing.
- Store timestamps as the source gives them, and record the assumed time zone (IST unless the
  source says otherwise). Derived tables also carry an explicit UTC or IST field.
- Do not round numeric values on ingestion. Preserve the decimal text when the source provides
  it.

## 4. Station identity preservation
- Keep the source station code, name, agency, coordinates and administrative fields as
  received.
- Never merge stations across agencies or acquisition modes without an explicit documented
  rule.
- **Manual and telemetry groundwater readings are kept in separate datasets.**

## 5. Duplicate records
- Exact duplicates (byte-identical records) are dropped at export and counted in the audit.
- Records that share an identity key (agency, station, timestamp, data type, mode) but differ
  in content are kept and logged as conflicts. They are not silently resolved.

## 6. Checkpoint integrity
- Long-running collection uses a checkpoint in `data/checkpoints/`. A unit of work is marked
  done only after its raw response is safely stored and verified by checksum.
- Only one process writes to a checkpoint at a time, enforced with a lock file.
- Resuming must not re-download completed work or skip unfinished work.
- Checkpoints are never edited by hand.

## 7. Missing data
- Missing values stay missing. No interpolation or imputation in raw data.
- Any imputation in processed data is documented and flagged per value.
- Coverage that has not been measured is reported as UNKNOWN. An empty response is recorded
  as "no data returned for this query", not as "no data exists".

## 8. Privacy and credentials
- No credentials, API keys or tokens in code, config, logs or Git. Use environment variables
  or an untracked `.env` file (ignored by `.gitignore`).
- No personal information in config or data outputs.
- Nothing is pushed to a remote repository without explicit user authorisation.

## 9. Dataset auditing principles
Every collection milestone produces an audit in `data/audit/` reporting:
- Coverage by state, district, agency and mode.
- **Year-wise completeness:** for every year from 2020 onward, and for each state, district,
  agency and mode, the observation count and active station count. Years with zero
  observations and partial years (data in only some months) are listed explicitly, so a
  missing year cannot hide inside a plausible overall date range.
- Earliest and latest observation.
- Windows requested, completed and failed.
- Duplicates and conflicts.
- Missing fields.
- Out-of-range values (coordinates, readings).
- Checksum verification results.

Audits report what was measured and do not extrapolate. An audit is reproducible from the raw
files and the checkpoint alone.
