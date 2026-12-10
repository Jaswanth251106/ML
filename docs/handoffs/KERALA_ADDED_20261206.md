# Kerala added to groundwater, rainfall and ET queues, 2026-12-06

Implementation session, REVIEW PENDING. Request: the operator's team asked for Kerala as another state.

- **Groundwater:** the existing ACTIVE authorization M3-D-NAT-17-KERALA (6,000 requests, 200 per batch, 2020-01-01..2026-10-31,
  2,378 windows over 29 request triples in the 2026-12-03 package) was appended to the end of the three-state and four-state
  queues. The running runner re-reads the queue after each authorization. No authorization record was edited.
- **Rainfall and ET:** "Kerala" was added to `states` in `rainfall_four_state_queue.json` and `et_four_state_queue.json`, and
  a `scope_extensions` entry records the operator request (original approval text unchanged). Running processes loaded their
  queue at start, so Kerala is picked up at the next start. Rainfall order: ..., Tamil Nadu, Kerala.
- **ET** cannot start while groundwater and rainfall are active (its predecessor gate); the existing 292,069 observations for the
  four states are not re-requested, only Kerala is new.
- Backups of the four queue files: `logs/groundwater_nationwide/*_before_kerala_*.json.log`.
- No collector was restarted or stopped; no request was sent for Kerala yet.

## Update 2026-12-06 19:50 IST: ET for Kerala started
- The ET registry (`et_source_registry.csv`) held only the four original states, because India-WRIS lists no ET dataset and
  districts are verified by probing `POST /Dataset/Evapo Transpiration`. Kerala had no rows, so the first ET run sent nothing.
- New: `level3_evapotranspiration/discover_state.py` probed Kerala's 15 candidate names (14 districts + "Trichur") once each
  (about 15 requests, shared 0.5 req/s pacer, ET approval and parallel gate checked). 14 returned ET data; "Trichur" is
  excluded. Rows were appended to the registry (backup `et_source_registry.before_kerala_*.csv.bak`); the existing 158 rows
  are unchanged. Own copy: `et_source_registry_kerala.csv`, report `data/audit/m5/et_source_discovery_report_kerala.json`.
- Changed: `et_discovery.run_discovery` (optional output paths; Kerala candidates from the nationwide LGD list and the
  India-WRIS groundwater registry, read-only, used only for states the four-state files do not cover) and
  `et_collector.discover` (a state added to the queue later gets units from the registry; other states untouched).
- Tests: `level3_evapotranspiration/tests/test_et_state_extension.py` (2) + existing ET tests: 28 pass.
- ET run 9 started 19:49 with `collect_et.py --parallel`. ET unit and actual-vs-reference meaning remain unverified.
