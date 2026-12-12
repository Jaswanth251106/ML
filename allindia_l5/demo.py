"""ALL-INDIA Level 5, item 6: Colab demo v3 — demo_bundle/ + demo_bundle.zip, the notebook, and its check.

    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.demo bundle     # demo_bundle/ (rebuilt) + demo_bundle.zip
    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.demo notebook   # notebooks/aquaviz_model3_demo.ipynb
    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.demo check      # execute it; its numbers must equal FINAL_MODEL_REPORT.md

The bundle holds the v3 package (copied byte for byte, SHA-checked), predict.py, the response contract and the
derived metric table. No raw or processed environmental data: the only per-unit content is the unit list with its
official published categories and the 40 golden requests (derived features of 40 units).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "models/model3_allindia_v3"
BUNDLE, ZIP = ROOT / "demo_bundle", ROOT / "demo_bundle.zip"
NB = ROOT / "notebooks/aquaviz_model3_demo.ipynb"
EXECUTED = ROOT / "notebooks/aquaviz_model3_demo.executed.ipynb"
FINAL = ROOT / "reports/FINAL_MODEL_REPORT.md"
METRICS = ROOT / "reports/final_model_metrics_v3.csv"
FIXED_ZIP_TIME = (2026, 12, 12, 0, 0, 0)
FILES = {"model/TIER_A_model.joblib": PKG / "TIER_A_model.joblib", "model/metadata.json": PKG / "metadata.json",
         "model/MODEL_CARD.md": PKG / "MODEL_CARD.md", "model/units.csv": PKG / "units.csv",
         "model/golden_requests.json": PKG / "golden_requests.json",
         "code/model3_classification/__init__.py": ROOT / "model3_classification/__init__.py",
         "code/model3_classification/src/__init__.py": ROOT / "model3_classification/src/__init__.py",
         "code/model3_classification/src/predict.py": ROOT / "model3_classification/src/predict.py",
         "contract/aquaviz_model_response_v1.json": ROOT / "docs/contracts/aquaviz_model_response_v1.json",
         "reports/final_model_metrics_v3.csv": METRICS,
         "reports/prospective_2026_manifest.json": ROOT / "reports/prospective_2026/manifest.json"}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cmd_bundle() -> dict:
    meta = json.loads((PKG / "metadata.json").read_text(encoding="utf-8"))
    for f, h in (("TIER_A_model.joblib", meta["tiers"]["A"]["model_sha256"]), ("units.csv", meta["units_sha256"])):
        if sha(PKG / f) != h:
            raise RuntimeError(f"{f} differs from metadata.json")
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)                     # generated output (untracked); the zip history is in git
    for rel, src in FILES.items():
        (BUNDLE / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, BUNDLE / rel)
    man = {"bundle": "aquaviz_model3_demo_v3", "model_version": meta["model_version"],
           "files": {rel: sha(BUNDLE / rel) for rel in FILES},
           "disclaimer": meta["disclaimer"], "raw_data": "none"}
    (BUNDLE / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(BUNDLE.rglob("*")):
            if p.is_file():
                zi = zipfile.ZipInfo("demo_bundle/" + p.relative_to(BUNDLE).as_posix(), FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(zi, p.read_bytes())
    print(f"{ZIP.name}: {ZIP.stat().st_size:,} bytes, sha256 {sha(ZIP)}")
    return man


def _md(s):
    return {"cell_type": "markdown", "metadata": {}, "source": s.strip("\n").splitlines(keepends=True)}


def _code(s):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": s.strip("\n").splitlines(keepends=True)}


def cmd_notebook() -> Path:
    meta = json.loads((PKG / "metadata.json").read_text(encoding="utf-8"))
    pins = [l.strip() for l in (ROOT / "requirements-api.txt").read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#") and not l.startswith(("fastapi", "uvicorn"))]
    cells = [
        _md(f"""# AquaViz Model 3 — ALL-INDIA v3 demo (`{meta['model_version']}`)

> **Not an official assessment.** {meta['disclaimer']}

**Every tier returns the last published official category (persistence).** Tier A adds the change-risk score of
the Level 4 `rf|none` model, which lost to persistence on the one-shot 2025 test (not blind); Tier B: persistence,
no gridded model beat it; Tier C: official history only, no evaluated model. This package choice was made after the
2025 result (post hoc). The numbers below come from `reports/final_model_metrics_v3.csv` in the bundle, the same
file `FINAL_MODEL_REPORT.md` is generated from."""),
        _md("## (a) Configuration"),
        _code("""import os
# CONFIGURATION: where demo_bundle.zip is: a Google Drive path (Drive is mounted for you) or an https URL to the zip.
BUNDLE_SOURCE = os.environ.get("AQUAVIZ_DEMO_BUNDLE", "/content/drive/MyDrive/AquaViz/demo_bundle.zip")"""),
        _md("## (b) Install the pinned libraries (the model was trained with exactly these)"),
        _code(f"""import importlib.metadata as md, subprocess, sys
PINS = {pins!r}
""" + """
def _v(name):
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return None
need = [p for p in PINS if _v(p.split("==")[0]) != p.split("==")[1]]
if need:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *need])
print("pins ok" if not need else f"installed {need}")"""),
        _md("## (c) Load and verify `demo_bundle.zip`"),
        _code("""import hashlib, json, shutil, urllib.request, zipfile
from pathlib import Path
work = Path("/content" if Path("/content").exists() else ".").resolve() / "aquaviz_demo"
work.mkdir(exist_ok=True)
zpath = work / "demo_bundle.zip"
if BUNDLE_SOURCE.startswith("http"):
    urllib.request.urlretrieve(BUNDLE_SOURCE, zpath)
else:
    if BUNDLE_SOURCE.startswith("/content/drive") and not Path("/content/drive").exists():
        from google.colab import drive
        drive.mount("/content/drive")
    shutil.copyfile(BUNDLE_SOURCE, zpath)
with zipfile.ZipFile(zpath) as z:
    z.extractall(work)
B = work / "demo_bundle"
man = json.loads((B / "manifest.json").read_text())
bad = [rel for rel, h in man["files"].items() if hashlib.sha256((B / rel).read_bytes()).hexdigest() != h]
assert not bad, f"SHA-256 mismatch: {bad}"
print("bundle", man["model_version"], "files verified:", len(man["files"]))"""),
        _md("## (d) Results (from `reports/final_model_metrics_v3.csv`)"),
        _code("""import csv
for r in csv.DictReader(open(B / "reports/final_model_metrics_v3.csv")):
    print("METRIC| " + " | ".join(r.values()) + " |")"""),
        _md("## (e) Load the v3 classifier: served category = persistence; change risk reproduces the frozen 2026 file"),
        _code("""import sys
sys.path.insert(0, str(B / "code"))
from model3_classification.src import predict as P
clf = P.ClassifierV3(B / "model")
gold = json.loads((B / "model/golden_requests.json").read_text())
ok = 0
FOUR = clf.classes
for g in gold:
    r = clf.classify(g["request"])
    fp = g["frozen"]["prior_published_category"]
    if fp not in FOUR:                       # no four-class prior (or Saline): the package abstains
        ok += r["status"] == ("ABSTAIN_SALINE_PRIOR" if fp == "Saline" else "ABSTAIN_NO_PUBLISHED_PRIOR")
        continue
    p = r["prediction"]["details"]["change_risk_model_probabilities"]
    ok += (r["prediction"]["value"] == fp and abs(r["prediction"]["change_risk"] - float(g["frozen"]["change_risk"])) < 1e-4
           and all(abs(p[c] - float(g["frozen"]["p_" + c])) < 1e-4 for c in FOUR))
print(f"GOLDEN {ok}/{len(gold)} reproduce predictions_2026.csv (persistence + change risk)")"""),
        _md("## (f) One response per tier, in the shared contract"),
        _code("""import csv
units = list(csv.DictReader(open(B / "model/units.csv")))
schema = json.loads((B / "contract/aquaviz_model_response_v1.json").read_text())
try:
    import jsonschema
except ImportError:
    jsonschema = None
def has_prior(x):
    return P.prior_at([tuple(h) for h in json.loads(x["history"])] if x["prior_eligible"] == "True" else [], 2026)["category"] in clf.classes
for tier in "ABC":
    u = next(x for x in units if x["tier"] == tier and (tier == "C" or has_prior(x)))
    req = {"unit": {"unit_id": u["unit_id"], "state": u["state"]}, "target_year": 2026,
           "features": {k: None for k in clf.inputs} if tier == "A" else None}
    r = clf.classify(req)
    if jsonschema:
        jsonschema.validate(r, schema)
    print(f"TIER {tier}: {u['unit_name']} ({u['state']}) -> status {r['status']}, method {r['model']['method']}, "
          f"prediction {(r['prediction'] or {}).get('value')}, change risk {(r['prediction'] or {}).get('change_risk')}")
    print("   ", r["warnings"][0])
print("contract validated" if jsonschema else "jsonschema not installed: contract not validated")"""),
        _md("## (g) A refused request (target-year category as input)"),
        _code("""try:
    clf.classify({"unit": {"unit_id": units[0]["unit_id"], "state": units[0]["state"]}, "target_year": 2026,
                  "features": {"official_category": "Safe"}})
except P.InputError as e:
    print("REFUSED:", e.errors[0][:120])"""),
    ]
    nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                       "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
    NB.write_text(json.dumps(nb, indent=1), encoding="utf-8")
    return NB


def cmd_check() -> dict:
    env = dict(os.environ, AQUAVIZ_DEMO_BUNDLE=str(ZIP))
    try:
        subprocess.run([sys.executable, "-m", "nbconvert", "--to", "notebook", "--execute", "--output",
                        EXECUTED.name, str(NB)], cwd=ROOT, env=env, check=True, capture_output=True)
    finally:
        shutil.rmtree(NB.parent / "aquaviz_demo", ignore_errors=True)   # the kernel unpacks the bundle there (scratch)
    nb = json.loads(EXECUTED.read_text(encoding="utf-8"))
    text = "".join("".join(o.get("text", "")) for c in nb["cells"] for o in c.get("outputs", []))
    errs = [o for c in nb["cells"] for o in c.get("outputs", []) if o.get("output_type") == "error"]
    shown = sorted(l[len("METRIC| "):].strip() for l in text.splitlines() if l.startswith("METRIC| "))
    report = FINAL.read_text(encoding="utf-8")
    missing = [l for l in shown if "| " + l not in report]
    gold = re.search(r"GOLDEN (\d+)/(\d+)", text)
    res = {"cells_with_errors": len(errs), "metric_rows_shown": len(shown), "metric_rows_not_in_report": missing,
           "golden": gold.group(0) if gold else None, "refusal_shown": "REFUSED:" in text,
           "contract_validated": "contract validated" in text}
    ok = not errs and shown and not missing and gold and gold.group(1) == gold.group(2) and res["refusal_shown"] \
        and res["contract_validated"]
    print(json.dumps(res, indent=1))
    if not ok:
        raise SystemExit("notebook check FAILED")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("bundle", "notebook", "check"))
    a = ap.parse_args(argv)
    {"bundle": cmd_bundle, "notebook": cmd_notebook, "check": cmd_check}[a.command]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
