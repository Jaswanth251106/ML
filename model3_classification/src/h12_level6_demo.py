"""AquaViz Model 3 — Level 6: Google Colab demo bundle, notebook and output check.

    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level6_demo bundle    # demo_bundle/ + demo_bundle.zip
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level6_demo notebook  # notebooks/aquaviz_model3_demo.ipynb
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level6_demo check     # executed notebook vs reports

Nothing here trains or changes the model: model.joblib, metadata.json and MODEL_CARD.md are copied byte for byte
and their SHA-256 values are checked against metadata.json. Metric CSVs are derived from the committed Level 4
JSON files; plain accuracy is counted from the saved Level 4 prediction file (as in FINAL_MODEL_REPORT.md).
The bundle carries the nine small source files needed to unpickle the model and to run predict.py unchanged,
so notebook predictions use the same code as the API.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import shutil
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "models" / "model3_h12_v1"
BUNDLE = ROOT / "demo_bundle"
ZIP = ROOT / "demo_bundle.zip"
NOTEBOOK = ROOT / "notebooks" / "aquaviz_model3_demo.ipynb"
EXECUTED = ROOT / "notebooks" / "aquaviz_model3_demo.executed.ipynb"
REPORT = ROOT / "reports" / "FINAL_MODEL_REPORT.md"
SELECTION = ROOT / "reports" / "level4_selection.json"
TEST2025 = ROOT / "reports" / "level4_test2025.json"
PRED4 = ROOT / "data" / "processed" / "h12_level4" / "test2025_predictions_manual_ge2.csv"
LABELS = ROOT / "data" / "processed" / "groundwater_labels" / "step2_v2_20261210" / "step2_v2_label_candidates.csv"
FIG4 = ROOT / "reports" / "figures" / "level4"
DATASET = "MANUAL_GE2"
CLASSES = ["Safe", "Semi-Critical", "Critical", "Over-Exploited"]
METHODS = ["model", "persistence", "state_majority", "majority"]
MAX_SAMPLES = 30
IST = timezone(timedelta(hours=5, minutes=30))
FIXED_ZIP_TIME = (2026, 12, 11, 0, 0, 0)          # deterministic zip bytes
CODE_FILES = ["model3_classification/__init__.py", "model3_classification/src/__init__.py",
              "model3_classification/src/h12_level3.py", "model3_classification/src/h12_level4.py",
              "model3_classification/src/predict.py", "offline_preparation/__init__.py",
              "offline_preparation/modeling/__init__.py", "offline_preparation/modeling/gates.py",
              "offline_preparation/modeling/metrics.py", "offline_preparation/modeling/splits.py"]
FIGURES = {"confusion_model.png": "test2025_manual_ge2_model.png",
           "confusion_persistence.png": "test2025_manual_ge2_persistence.png",
           "confusion_state_majority.png": "test2025_manual_ge2_state_majority.png",
           "confusion_majority.png": "test2025_manual_ge2_majority.png",
           "feature_importance.png": "manual_ge2_importance.png"}
SAMPLE_ID_COLS = ["block_name", "district_name", "state", "block_lgd", "district_lgd_code", "target_year"]
FORBIDDEN_SAMPLE_TOKENS = {"id", "code", "lat", "latitude", "lon", "lng", "longitude", "coord", "coords",
                           "coordinates", "x", "y", "easting", "northing", "reading", "readings", "raw"}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _num(v):
    return "" if v is None else repr(float(v)) if isinstance(v, float) else v


# ----------------------------------------------------------------------------------------------- bundle
def metric_rows_level4_test() -> list[list]:
    t = json.loads(TEST2025.read_text(encoding="utf-8"))
    out = []
    for ds, d in t["datasets"].items():
        for m, s in d["scores"].items():
            scopes = [("overall", s["overall"])] + [(f"state:{st}", v) for st, v in s["per_state"].items()]
            for scope, vals in scopes:
                for k, v in vals.items():
                    out.append([ds, d["model"]["chosen"] if m == "model" else "", m, scope, k, _num(v)])
    return out


def metric_rows_level4_cv() -> list[list]:
    s = json.loads(SELECTION.read_text(encoding="utf-8"))
    out = []
    for ds, d in s["datasets"].items():
        out.append([ds, "persistence (= majority in 2022-2024)", _num(d["persistence_mean_outer_macro_f1"]), "", "",
                    "", "", ""])
        for c in d["candidates"]:
            out.append([ds, c["candidate"], _num(c["mean_outer_macro_f1"]), _num(c["std_outer_macro_f1"]),
                        _num(c["mean_outer_balanced_accuracy"]), c["pooled_critical_true_positives"], c["eligible"],
                        c["candidate"] == d["chosen"]])
    return out


def final_metric_rows() -> list[list]:
    t = json.loads(TEST2025.read_text(encoding="utf-8"))["datasets"][DATASET]
    with open(PRED4, encoding="utf-8", newline="") as f:
        pred = list(csv.DictReader(f))
    out = []
    for m in METHODS:
        o = t["scores"][m]["overall"]
        correct = sum(r[m] == r["official_category"] for r in pred)
        out.append([m, t["model"]["chosen"] if m == "model" else "", o["n"], _num(o["macro_f1"]),
                    _num(o["balanced_accuracy"]), _num(o["critical_recall"]), _num(o["over_exploited_recall"]),
                    *[_num(o.get(f"recall|{c}")) for c in CLASSES], *[_num(o.get(f"precision|{c}")) for c in CLASSES],
                    correct, len(pred), repr(correct / len(pred))])
    return out


def final_confusion_rows() -> list[list]:
    t = json.loads(TEST2025.read_text(encoding="utf-8"))["datasets"][DATASET]
    return [[m, CLASSES[i], *row] for m in METHODS for i, row in enumerate(t["scores"][m]["confusion"])]


def pick_samples(rows: list[dict]) -> list[dict]:
    """<= 30 rows covering every (state, class) group present, spread over candidate_id order. Deterministic."""
    groups: dict[tuple, list] = {}
    for r in sorted(rows, key=lambda r: r["candidate_id"]):
        groups.setdefault((r["state"], r["official_category"]), []).append(r)
    quota = {g: 4 for g in groups}
    biggest = max(groups, key=lambda g: len(groups[g]))
    quota[biggest] += MAX_SAMPLES - 4 * len(groups)
    out = []
    for g in sorted(groups):
        rs, k = groups[g], min(quota[g], len(groups[g]))
        out += [rs[round(i * (len(rs) - 1) / max(k - 1, 1))] for i in range(k)]
    seen, uniq = set(), []
    for r in out:
        if r["candidate_id"] not in seen:
            seen.add(r["candidate_id"])
            uniq.append(r)
    return uniq[:MAX_SAMPLES]


def sample_rows(meta: dict) -> tuple[list[str], list[list], dict]:
    table = ROOT / meta["dataset"]["file"]
    if sha(table) != meta["dataset"]["sha256"]:
        raise RuntimeError(f"{table.name}: SHA-256 differs from metadata.json")
    with gzip.open(table, "rt", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    names = {}
    with open(LABELS, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            names[r["source_record_id"]] = (r["unit_name"], r["district"])
    picked = pick_samples(rows)
    feats = meta["feature_names"]
    header = [*SAMPLE_ID_COLS, *feats, "true_label"]
    # station identifiers / coordinates / raw readings must not appear (LGD admin codes are allowed)
    bad = [h for h in header if h not in ("block_lgd", "district_lgd_code")
           and (set(h.lower().split("_")) & FORBIDDEN_SAMPLE_TOKENS or "station" in h.lower()
                and not h.endswith("_n_stations"))]
    if bad:
        raise RuntimeError(f"forbidden sample columns: {bad}")
    out = []
    for r in picked:
        bn, dn = names.get(r["source_record_id"], ("", ""))
        if not bn:
            raise RuntimeError(f"no block name for {r['source_record_id']}")
        out.append([bn, dn, r["state"], r["block_lgd"], r["district_lgd_code"], r["target_year"],
                    *[r[k] for k in feats], r["official_category"]])
    info = {"rows": len(out), "from_rows": len(rows), "rule": "up to 4 rows per (state, official category) group, "
            f"the rest from the largest group, spread evenly over candidate_id order; max {MAX_SAMPLES}",
            "groups": {f"{s} / {c}": sum(1 for r in picked if (r['state'], r['official_category']) == (s, c))
                       for s, c in sorted({(r['state'], r['official_category']) for r in picked})},
            "note": "All sample rows are TRAINING rows of the deployed model (2022-2025), so predictions on them "
                    "are in-sample and say nothing about accuracy."}
    return header, out, info


def cmd_bundle(log=print) -> dict:
    import numpy
    import pandas
    import scipy
    import sklearn
    meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    if sha(MODEL_DIR / meta["model_file"]) != meta["model_sha256"]:
        raise RuntimeError("model.joblib SHA-256 differs from metadata.json: refusing to bundle a changed model")
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)
    BUNDLE.mkdir()
    for n in (meta["model_file"], "metadata.json", "MODEL_CARD.md"):
        shutil.copyfile(MODEL_DIR / n, BUNDLE / n)
    rep = BUNDLE / "reports"
    _write_csv(rep / "level4_test2025_metrics.csv", ["dataset", "candidate", "method", "scope", "metric", "value"],
               metric_rows_level4_test())
    _write_csv(rep / "level4_cv_metrics.csv", ["dataset", "candidate", "mean_outer_macro_f1", "std_outer_macro_f1",
                                               "mean_outer_balanced_accuracy", "pooled_critical_true_positives",
                                               "eligible", "chosen"], metric_rows_level4_cv())
    _write_csv(rep / "final_model_metrics.csv",
               ["method", "candidate", "n", "macro_f1", "balanced_accuracy", "critical_recall",
                "over_exploited_recall", *[f"recall_{c}" for c in CLASSES], *[f"precision_{c}" for c in CLASSES],
                "correct", "rows", "plain_accuracy"], final_metric_rows())
    _write_csv(rep / "final_model_confusion.csv", ["method", "official", *[f"pred_{c}" for c in CLASSES]],
               final_confusion_rows())
    for dst, src in FIGURES.items():
        (BUNDLE / "figures").mkdir(exist_ok=True)
        shutil.copyfile(FIG4 / src, BUNDLE / "figures" / dst)
    header, rows, sinfo = sample_rows(meta)
    _write_csv(BUNDLE / "sample_rows.csv", header, rows)
    for rel in CODE_FILES:
        d = BUNDLE / "code" / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, d)
    files = sorted(p for p in BUNDLE.rglob("*") if p.is_file())
    manifest = {
        "schema": "aquaviz.model3.demo_bundle", "model_version": meta["model_version"],
        "generated": datetime.now(IST).isoformat(timespec="seconds"),
        "model_sha256": meta["model_sha256"],
        "environment": {"python": sys.version.split()[0], "scikit_learn": sklearn.__version__,
                        "numpy": numpy.__version__, "pandas": pandas.__version__, "scipy": scipy.__version__},
        "sources": {"reports/level4_test2025.json": sha(TEST2025), "reports/level4_selection.json": sha(SELECTION),
                    "data/processed/h12_level4/test2025_predictions_manual_ge2.csv": sha(PRED4),
                    meta["dataset"]["file"]: meta["dataset"]["sha256"],
                    "data/processed/groundwater_labels/step2_v2_20261210/step2_v2_label_candidates.csv": sha(LABELS),
                    **{f"reports/figures/level4/{s}": sha(FIG4 / s) for s in FIGURES.values()},
                    **{rel: sha(ROOT / rel) for rel in CODE_FILES}},
        "sample_rows": sinfo,
        "excluded": "no raw readings, no station identifiers or coordinates, no checkpoint files",
        "disclaimer": meta["disclaimer"],
        "files": {p.relative_to(BUNDLE).as_posix(): {"sha256": sha(p), "bytes": p.stat().st_size} for p in files},
    }
    (BUNDLE / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    write_zip()
    log(f"bundle: {len(files) + 1} files; {ZIP.name} {ZIP.stat().st_size:,} bytes sha256 {sha(ZIP)}")
    return manifest


def write_zip() -> None:
    files = sorted(p for p in BUNDLE.rglob("*") if p.is_file())
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            zi = zipfile.ZipInfo("demo_bundle/" + p.relative_to(BUNDLE).as_posix(), FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, p.read_bytes(), compresslevel=9)


# ----------------------------------------------------------------------------------------------- notebook
def _md(s):
    return {"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")}


def _code(s):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")}


def cmd_notebook() -> Path:
    import nbformat
    meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    man = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    env = meta["environment"]
    pins = {"scikit-learn": env["scikit_learn"], "numpy": env["numpy"], "scipy": env["scipy"],
            "joblib": env["joblib"], "pandas": man["environment"]["pandas"]}
    cells = [
        _md("""
# AquaViz Model 3 — groundwater category screening demo (`classification-h12-v1`)

**Task.** For a BLOCK assessment unit in Madhya Pradesh, Odisha or Rajasthan, estimate the official groundwater
category that the next CGWB/GEC Dynamic Ground Water Resources assessment will give it for 31 March of year *T*,
using only groundwater-level and rainfall data from **1 April T-2 to 31 March T-1** (the H12 horizon: the
prediction is made 12 months ahead).

**The four GEC categories** (GEC-2015 methodology; based on the stage of groundwater extraction = annual extraction
as a percentage of the annual extractable resource):

| Category | Meaning |
|---|---|
| **Safe** | extraction well below annual replenishable resource (stage ≤ 70 %) |
| **Semi-Critical** | stage > 70 % and ≤ 90 % |
| **Critical** | stage > 90 % and ≤ 100 % |
| **Over-Exploited** | more groundwater extracted than is replenished (stage > 100 %) |

The model never sees the stage of extraction (that would be leakage). It sees 16 environmental features only.

> **Not an official assessment.** This is a screening estimate. On the 2025 test, simply repeating the last
> published official category was more accurate than the model (see the results table below).

Run the cells in order (**Runtime → Run all**). Edit only the configuration cell below.
"""),
        _code("""
# ===================== CONFIGURATION (the only cell you need to edit) =====================
import os
# Where demo_bundle.zip is. One of:
#   - a Google Drive path (the notebook mounts Drive for you), e.g. "/content/drive/MyDrive/AquaViz/demo_bundle.zip"
#   - an https URL to the zip (for example the raw GitHub link of demo_bundle.zip, if the repository is public)
#   - a local path (used when this notebook is executed outside Colab)
BUNDLE_SOURCE = os.environ.get("AQUAVIZ_DEMO_BUNDLE", "/content/drive/MyDrive/AquaViz/demo_bundle.zip")
# Folder the bundle is unpacked into
WORK_DIR = os.environ.get("AQUAVIZ_DEMO_WORKDIR", "/content/aquaviz_demo")
# Which sample block to explain in section (g): a row number of sample_rows.csv (0-29)
SAMPLE_INDEX = 0
"""),
        _md("## (b) Install the exact library versions the model was built with"),
        _code(f"""
# Versions from metadata.json (scikit-learn, NumPy, SciPy, joblib) and the bundle manifest (pandas).
PINS = {json.dumps(pins)}
import importlib.metadata as _im, subprocess, sys

def _installed(pkg):
    try:
        return _im.version(pkg)
    except _im.PackageNotFoundError:
        return None

_need = [f"{{p}}=={{v}}" for p, v in PINS.items() if _installed(p) != v]
if _need:
    print("Installing:", " ".join(_need))
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *_need])
    print("Installed. In Colab: Runtime -> Restart session, then Run all again (NumPy/scikit-learn cannot be reloaded in a running kernel).")
    raise SystemExit("Restart the runtime, then run all cells again.")
print("All pinned versions already installed:", PINS)
"""),
        _md("## (c) Load `demo_bundle.zip`"),
        _code("""
import hashlib, json, shutil, urllib.request, zipfile
from pathlib import Path

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

work = Path(WORK_DIR)
work.mkdir(parents=True, exist_ok=True)
if BUNDLE_SOURCE.startswith(("http://", "https://")):
    zpath = work / "demo_bundle.zip"
    print("Downloading", BUNDLE_SOURCE)
    urllib.request.urlretrieve(BUNDLE_SOURCE, zpath)
else:
    if BUNDLE_SOURCE.startswith("/content/drive") and not Path("/content/drive/MyDrive").exists():
        from google.colab import drive
        drive.mount("/content/drive")
    zpath = Path(BUNDLE_SOURCE)
    if not zpath.is_file():
        raise FileNotFoundError(f"demo_bundle.zip not found at {zpath}. Fix BUNDLE_SOURCE in the configuration cell.")
if (work / "demo_bundle").exists():
    shutil.rmtree(work / "demo_bundle")
with zipfile.ZipFile(zpath) as z:
    z.extractall(work)
B = work / "demo_bundle"
manifest = json.loads((B / "manifest.json").read_text(encoding="utf-8"))
bad = [n for n, f in manifest["files"].items() if sha256(B / n) != f["sha256"]]
if bad:
    raise RuntimeError(f"STOP: {len(bad)} bundle files differ from manifest.json: {bad}")
print(f"Bundle OK: {len(manifest['files'])} files match manifest.json (zip SHA-256 {sha256(zpath)})")
"""),
        _md("## (d) Verify the model file against `metadata.json`"),
        _code("""
meta = json.loads((B / "metadata.json").read_text(encoding="utf-8"))
got = sha256(B / meta["model_file"])
if got != meta["model_sha256"]:
    raise RuntimeError("STOP: model.joblib SHA-256 does not match metadata.json.\\n"
                       f"  expected {meta['model_sha256']}\\n  found    {got}\\n"
                       "The model file is corrupted or not the published classification-h12-v1. Do not use it.")
print("Model verified:", meta["model_version"], "SHA-256", got)
import sklearn, numpy, scipy, joblib, pandas
env = {"scikit_learn": sklearn.__version__, "numpy": numpy.__version__, "scipy": scipy.__version__, "joblib": joblib.__version__}
diff = {k: (v, meta["environment"][k]) for k, v in env.items() if v != meta["environment"][k]}
print("Library versions match metadata.json" if not diff else f"WARNING: versions differ from metadata.json: {diff}")

# predict.py from the repository, unchanged (same code as the API); the bundle's code/ folder also lets
# joblib unpickle the model's ordinal wrapper class.
import sys
sys.path.insert(0, str(B / "code"))
from model3_classification.src import predict
clf = predict.Classifier(B)          # checks the SHA-256 again and the class order
print("Classifier loaded:", clf.version, "| classes:", clf.classes, "| features:", len(clf.features))
"""),
        _md("""
## (e) Results: model vs baselines (one-shot 2025 test, Level 4)

Read from `reports/final_model_metrics.csv` in the bundle (derived from `reports/level4_test2025.json`).
These are the scores of this configuration fitted **without** 2025 (181 rows) and tested once on 64 rows in 2025.
The published file was then refitted on all 367 rows, so it has no untouched test set.

- **majority**: always the most common category; **state_majority**: the most common category of the block's state;
  **persistence**: the last published official category.
"""),
        _code("""
import pandas as pd
m = pd.read_csv(B / "reports" / "final_model_metrics.csv")
show = m[["method", "macro_f1", "balanced_accuracy", "critical_recall", "over_exploited_recall", "correct", "rows", "plain_accuracy"]]
display(show.style.format({"macro_f1": "{:.4f}", "balanced_accuracy": "{:.4f}", "critical_recall": "{:.2f}",
                           "over_exploited_recall": "{:.2f}", "plain_accuracy": "{:.3f}"}).hide(axis="index"))
for r in m.itertuples():
    print(f"METRIC|{r.method}|macro_f1={r.macro_f1:.4f}|balanced_accuracy={r.balanced_accuracy:.4f}|"
          f"critical_recall={r.critical_recall:.2f}|accuracy={r.correct}/{r.rows}={r.plain_accuracy:.3f}")
cv = pd.read_csv(B / "reports" / "level4_cv_metrics.csv")
print("\\nDevelopment (2022-2024, nested CV) - chosen candidate per dataset:")
display(cv[cv["chosen"] == True][["dataset", "candidate", "mean_outer_macro_f1", "mean_outer_balanced_accuracy", "pooled_critical_true_positives"]].style.hide(axis="index"))
"""),
        _md("## (f) Confusion matrices and feature importance (Level 4 figures)"),
        _code("""
from IPython.display import Image, display
for name in ["confusion_model.png", "confusion_persistence.png", "confusion_state_majority.png", "feature_importance.png"]:
    print(name)
    display(Image(filename=str(B / "figures" / name)))
conf = pd.read_csv(B / "reports" / "final_model_confusion.csv")
print("Model confusion matrix (rows = official, columns = predicted):")
display(conf[conf["method"] == "model"].drop(columns="method").style.hide(axis="index"))
"""),
        _md("""
## (g) Predict a sample block

`sample_rows.csv` holds 30 BLOCK-years from the final dataset. **They are training rows of the published model, so
these predictions are in-sample** — they show how the model is used, not how accurate it is.
Change `SAMPLE_INDEX` in the configuration cell, or use the dropdown (Colab).
"""),
        _code("""
samples = pd.read_csv(B / "sample_rows.csv", dtype={"block_lgd": str, "district_lgd_code": str})

def request_for(row):
    feats = {}
    for k in clf.features:
        v = row[k]
        feats[k] = None if pd.isna(v) else (int(v) if k in clf.meta["count_features"] else float(v))
    return {"geography": {"state": row["state"], "block_lgd": row["block_lgd"], "district_lgd_code": row["district_lgd_code"],
                          "block_name": row["block_name"], "district_name": row["district_name"]},
            "target_year": int(row["target_year"]), "features": feats}

def show_prediction(i):
    row = samples.iloc[i]
    out = clf.classify(request_for(row))
    print(f"{row['block_name']} ({row['district_name']}, {row['state']}), target year {row['target_year']}")
    print(f"  status: {out['status']}   prediction: {out['prediction']}   official category: {row['true_label']}")
    for c, p in (out["probabilities"] or {}).items():
        print(f"  P({c:<14}) = {p:.4f}  " + "#" * int(round(40 * p)))
    for w in out["data_quality"]["warnings"]:
        print("  warning:", w)
    return out

out = show_prediction(SAMPLE_INDEX)
try:                                   # dropdown in Colab / Jupyter (ipywidgets); the variable above works everywhere
    import ipywidgets as w
    w.interact(show_prediction, i=w.Dropdown(options=[(f"{k}: {r.block_name} ({r.state}, {r.target_year})", k)
                                                     for k, r in samples.iterrows()], value=SAMPLE_INDEX, description="Block"))
except ImportError:
    print("(ipywidgets not installed: change SAMPLE_INDEX instead)")

print("\\nAll 30 samples (in-sample):")
rows = []
for k, r in samples.iterrows():
    o = clf.classify(request_for(r))
    rows.append({"#": k, "block": r["block_name"], "state": r["state"], "year": r["target_year"], "official": r["true_label"],
                 "prediction": o["prediction"], **{f"P({c})": o["probabilities"][c] for c in clf.classes}})
    print(f"PRED|{r['state']}|{r['block_lgd']}|{r['target_year']}|{o['prediction']}|" +
          "|".join(f"{o['probabilities'][c]:.6f}" for c in clf.classes))
display(pd.DataFrame(rows).style.format({f"P({c})": "{:.3f}" for c in clf.classes}).hide(axis="index"))
"""),
        _md("""
## (h) Not enough data → `ABSTAIN_INSUFFICIENT_DATA`

The model needs at least one groundwater group (Manual or Telemetric) with its seasonal depth features, and rainfall.
Here the groundwater depths of a sample row are removed, as if no station had readings.
"""),
        _code("""
req = request_for(samples.iloc[SAMPLE_INDEX])
for k in req["features"]:
    if k.startswith("gwl_") and not k.endswith("_n_stations"):
        req["features"][k] = None
abstain = clf.classify(req)
print(json.dumps(abstain, indent=1))
assert abstain["status"] == "ABSTAIN_INSUFFICIENT_DATA" and abstain["prediction"] is None
"""),
        _md("""
## (i) Limitations

- **Persistence is better.** Repeating the last published official category beat the model on the 2025 test
  (table in section e). Show the model beside the published category, never instead of it.
- **Few Critical examples.** Critical and Semi-Critical recall are low; development CV found very few Critical rows.
- **State confounding.** All Critical and Over-Exploited training rows are in Rajasthan; Madhya Pradesh and Odisha have
  only Safe and Semi-Critical rows. The features partly identify the state, and the most important feature is the
  number of Manual monitoring stations (monitoring density, not hydrology).
- **Pilot only.** Three states, BLOCK units on 2017 boundaries (vintage equivalence unverified). Other states return
  `ABSTAIN_OUT_OF_SCOPE`. No nationwide claim.
- **No untouched test set** for the published file (it includes the 2025 rows). A fair test needs the next official
  assessment.
- **Upstream data still under review** (Step 4 feature table pending independent verification).
- **Not an official CGWB/GEC assessment.** Full details: `MODEL_CARD.md` in the bundle.
"""),
    ]
    nb = nbformat.v4.new_notebook()
    nb.cells = [nbformat.v4.new_markdown_cell(c["source"]) if c["cell_type"] == "markdown"
                else nbformat.v4.new_code_cell(c["source"]) for c in cells]
    for i, c in enumerate(nb.cells):                    # stable ids, so regenerating gives identical bytes
        c["id"] = f"cell-{i:02d}"
    nb.metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                   "language_info": {"name": "python"}, "colab": {"provenance": []}}
    nbformat.validate(nb)
    NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(nb, str(NOTEBOOK))
    return NOTEBOOK


# ----------------------------------------------------------------------------------------------- check
def notebook_text(path: Path) -> str:
    nb = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for c in nb["cells"]:
        for o in c.get("outputs", []):
            if o.get("output_type") == "stream":
                out.append("".join(o["text"]))
            elif o.get("output_type") == "error":
                raise RuntimeError(f"executed notebook has an error: {o.get('ename')}: {o.get('evalue')}")
    return "".join(out)


def report_values() -> dict:
    """MANUAL_GE2 2025 values printed in FINAL_MODEL_REPORT.md (3-decimal tables, plain accuracy line)."""
    text = REPORT.read_text(encoding="utf-8")
    sec = text.split("### MANUAL_GE2", 1)[1].split("Source:", 1)[0]
    vals = {}
    for m in METHODS:
        row = re.search(rf"^\| {m} \| ([0-9.]+) \| ([0-9.]+) \| ([0-9.]+) \|", sec, re.M)
        acc = re.search(rf"(?<![\w]){m} (\d+)/(\d+) = (\d+\.\d+)", sec)
        if not row or not acc:
            raise RuntimeError(f"FINAL_MODEL_REPORT.md: no MANUAL_GE2 row for {m}")
        vals[m] = {"macro_f1": row.group(1), "balanced_accuracy": row.group(2), "critical_recall": row.group(3),
                   "accuracy": f"{acc.group(1)}/{acc.group(2)}={acc.group(3)}"}
    return vals


def cmd_check(path: Path = EXECUTED, log=print) -> dict:
    text = notebook_text(path)
    want = report_values()
    problems, checked = [], 0
    for m, v in want.items():
        line = re.search(rf"^METRIC\|{m}\|macro_f1=([0-9.]+)\|balanced_accuracy=([0-9.]+)\|critical_recall=([0-9.]+)\|"
                         rf"accuracy=(\S+)$", text, re.M)
        if not line:
            problems.append(f"no METRIC line for {m}")
            continue
        got = {"macro_f1": f"{float(line.group(1)):.3f}", "balanced_accuracy": f"{float(line.group(2)):.3f}",
               "critical_recall": f"{float(line.group(3)):.2f}", "accuracy": line.group(4)}
        for k in v:
            checked += 1
            if got[k] != v[k]:
                problems.append(f"{m} {k}: notebook {got[k]} vs report {v[k]}")
    # predictions: same as predict.py in the repository (the API's code) on the same requests
    sys.path.insert(0, str(ROOT))
    from model3_classification.src import predict as P
    clf = P.Classifier(MODEL_DIR)
    with open(BUNDLE / "sample_rows.csv", encoding="utf-8", newline="") as f:
        samples = list(csv.DictReader(f))
    preds = re.findall(r"^PRED\|(.+)$", text, re.M)
    if len(preds) != len(samples):
        problems.append(f"{len(preds)} PRED lines for {len(samples)} samples")
    for s, line in zip(samples, preds):
        req = {"geography": {"state": s["state"], "block_lgd": s["block_lgd"], "district_lgd_code": s["district_lgd_code"]},
               "target_year": int(s["target_year"]),
               "features": {k: (None if s[k] == "" else int(float(s[k])) if k in clf.meta["count_features"]
                                else float(s[k])) for k in clf.features}}
        o = clf.classify(req)
        expect = "|".join([s["state"], s["block_lgd"], s["target_year"], o["prediction"],
                           *[f"{o['probabilities'][c]:.6f}" for c in clf.classes]])
        if line.strip() != expect:
            problems.append(f"prediction differs: notebook {line.strip()} vs repo {expect}")
    if "ABSTAIN_INSUFFICIENT_DATA" not in text:
        problems.append("abstain output not shown")
    res = {"metric_values_checked": checked, "predictions_checked": len(preds), "problems": problems}
    log(json.dumps(res, indent=1))
    if problems:
        raise SystemExit(1)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("bundle", "notebook", "check"))
    ap.add_argument("--executed", type=Path, default=EXECUTED)
    a = ap.parse_args(argv)
    if a.command == "bundle":
        cmd_bundle()
    elif a.command == "notebook":
        print(cmd_notebook())
    else:
        cmd_check(a.executed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
