# API v3.1.0 — frontend endpoints and Hugging Face Space (REVIEW PENDING)

Operator-approved, 2026-12-13. No retraining; model, package files and frozen 2026 predictions unchanged.

## Changes
- `model3_classification/api/`: CORS (`AQUAVIZ_CORS_ORIGINS`), gzip, `GET /units`, `/units/{unit_id}`, `/map`,
  `/codes` (`atlas.py`). Change risk is served only from the frozen 2026 values.
- `allindia_l5/unit_index.py` -> `reports/aquaviz_unit_index_v3.json` (centroids, Tier C district link);
  `export_outlines.py` split into functions, output byte-identical.
- `deploy/build_hf_space.py`, `deploy/hf_space/`; root `Dockerfile`/`.dockerignore` include the three map files.
- `docs/API_GUIDE_FOR_FRONTEND.md`; tests in `model3_classification/tests/test_api_frontend.py`.
- `tools/verify_m0.py`: allows the package copy under `deploy/hf_space/models/`, only byte-identical files
  (test added). The verification session should review this change to the foundation check.
- No new dependencies.

## Checks
- All test suites pass (level7d under `.venv_ml`); `gec_labels/tests` holds no tests; `verify_m0` PASS.
- New tests: 7 pass. uvicorn started from `deploy/hf_space` on port 7860 and every endpoint answered.
- Docker image NOT built (no Docker on this machine).

## Open
- `models/model3_allindia_v3/units.csv` is hash-checked against its CRLF bytes but stored LF in this repository,
  so a fresh Linux/`autocrlf=false` checkout fails to load v3. `deploy/hf_space` stores the exact bytes
  (`-text`); the repository itself is not fixed (package files left unchanged).
- 18 Tier C units have no coordinates (district unmatched).
