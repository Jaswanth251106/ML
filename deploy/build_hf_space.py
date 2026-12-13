"""Copy the API, the v3 package and the contract into deploy/hf_space/ (a Hugging Face Docker Space).

    .venv\\Scripts\\python.exe -B -m deploy.build_hf_space

README.md and .gitattributes in the Space folder are written by hand; everything listed here is a byte copy.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deploy" / "hf_space"
PACKAGE = "models/model3_allindia_v3/"
FILES = ("Dockerfile", "requirements-api.txt",
         "model3_classification/__init__.py",
         "model3_classification/api/__init__.py", "model3_classification/api/app.py",
         "model3_classification/api/atlas.py",
         "model3_classification/src/__init__.py", "model3_classification/src/predict.py",
         "docs/contracts/aquaviz_model_response_v1.json",
         "reports/aquaviz_units_v3.geojson", "reports/aquaviz_districts_tier_c.geojson",
         "reports/aquaviz_unit_index_v3.json",
         *(PACKAGE + f for f in ("MODEL_CARD.md", "TIER_A_model.joblib", "golden_requests.json", "metadata.json",
                                 "units.csv")))


def main() -> int:
    for f in FILES:
        (OUT / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / f, OUT / f)
    print(len(FILES), "files copied to", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
