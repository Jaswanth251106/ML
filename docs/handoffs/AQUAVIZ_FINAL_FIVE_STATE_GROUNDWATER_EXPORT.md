# Report B — Final Five-State Groundwater Export

**Date:** 2026-12-09 (IST)  
**Output Directory:** [reconciled_five_state_v1_20261209_v1](file:///e:/classification/data/processed/groundwater/reconciled_five_state_v1_20261209_v1/export_manifest.json)

## 1. Format, Size, and Coverage
- **Format:** Gzipped CSV (`partitions/<state>/<state>_<year>.csv.gz`, `35` partition files + `2` quarantine files + `export_manifest.json`).
- **Total size:** `177,377,094` bytes (`169.16 MiB`).
- **Row count:** `28,207,703` accepted observations (`sum(partition_files[].rows) == 28,207,703`).
- **Temporal coverage:** `2020-01-01T00:00:00` through `2026-10-31T23:30:00` (`unit = "m"` for 100% of accepted rows).
- **Schema:** `state, district_source, district_canonical, agency, station_code, station_name, latitude, longitude, data_time, data_value, unit, datatype_code, description, acquisition_mode, source_dataset, source_checkpoint, source_window_id, verification_status, reconciliation_status, quality_flags`.

## 2. Source Lineage & Checkpoint Integrity
- `MAIN` (`data/checkpoints/groundwater.sqlite`): `sha256` before & after = `c9089b7b78f5326dc2af22eb16b9d86000d70f7604222c5323c23e7935eb6091` (unmodified)
- `R01` (`data/checkpoints/groundwater_revisit_R01.sqlite`): `sha256` before & after = `12c3c71c05e8b3e3d5f1fdd0956c10f6003165fd7a6b81e96d17d0eb52251a24` (unmodified)
- `R02` (`data/checkpoints/groundwater_revisit_R02.sqlite`): `sha256` before & after = `fb4e6ca5c236cdd4a0cfca821113bb5cf26851580afdbc6aa88abd9ac5e95302` (unmodified)

## 3. Scientific Limitations
- Only `VERIFIED_COMPLETE` windows from `MAIN`, `R01`, and `R02` are included; unresolved windows (`123` Odisha, `85` contradictory empty, `CHURU`, `Ramanathapuram`) remain excluded.
- Measurement sign convention (`dataValue` negative below ground) is preserved verbatim without normalization.
