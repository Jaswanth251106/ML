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
         "reports/prospective_2026_manifest.json": ROOT / "reports/prospective_2026/manifest.json",
         # Level 6 v3 demo upgrade: the map and the frozen 2026 predictions (watch list), both hash-checked
         "reports/aquaviz_units_v3.geojson": ROOT / "reports/aquaviz_units_v3.geojson",
         "reports/aquaviz_state_outlines.geojson": ROOT / "reports/aquaviz_state_outlines.geojson",
         "reports/aquaviz_districts_tier_c.geojson": ROOT / "reports/aquaviz_districts_tier_c.geojson",
         "reports/predictions_2026.csv": ROOT / "reports/prospective_2026/predictions_2026.csv"}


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
# CONFIGURATION: where demo_bundle.zip is, either a Google Drive path (Drive is mounted for you) or an https URL.
# The Drive path depends on YOUR Drive folders: open the Files pane, right-click the zip, "Copy path", paste it here.
# Examples: /content/drive/MyDrive/AquaViz/demo_bundle.zip   or   /content/drive/MyDrive/MyDrive/AquaViz/demo_bundle.zip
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
print("pins ok" if not need else f"installed {need}")
if need:
    print("If versions were changed, click Runtime > Restart session, then Run all again.")"""),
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
        *visual_cells(),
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


def visual_cells() -> list[dict]:
    """Level 6 v3 demo upgrade: chart, map, watch list, each with a 'How to read this' cell. Reads bundle files only."""
    return [
        _md("## (d.1) Tier A, one-shot 2025 test (SEALED): macro-F1 and accuracy per method"),
        _code("""import csv
import matplotlib.pyplot as plt
rows = [r for r in csv.DictReader(open(B / "reports/final_model_metrics_v3.csv")) if r["tier"] == "A" and r["group"] == "sealed"]
names = [r["model"].replace("selected:", "") for r in rows]
f1 = [float(r["macro_f1"]) for r in rows]
acc = [float(r["accuracy"]) for r in rows]
x = range(len(rows))
fig, ax = plt.subplots(figsize=(9, 4))
b1 = ax.bar([i - 0.2 for i in x], f1, 0.4, label="macro-F1", color="#90a4ae")
b2 = ax.bar([i + 0.2 for i in x], acc, 0.4, label="accuracy", color="#cfd8dc")
for i, n in enumerate(names):
    if n == "persistence":                                  # the method v3 serves
        for b in (b1[i], b2[i]):
            b.set_color("#1565c0"); b.set_edgecolor("black"); b.set_linewidth(1.5)
ax.set_xticks(list(x), [n + ("\\n(served by v3)" if n == "persistence" else "") for n in names])
ax.set_ylim(0, 1); ax.set_ylabel("score"); ax.legend(loc="upper left")
ax.set_title(f"Tier A, 2025 SEALED one-shot test ({rows[0]['n']} units; not blind)")
for i, (a, b) in enumerate(zip(f1, acc)):
    ax.text(i - 0.2, a + 0.01, f"{a:.3f}", ha="center", fontsize=8); ax.text(i + 0.2, b + 0.01, f"{b:.3f}", ha="center", fontsize=8)
plt.tight_layout(); plt.show()
print("CHART", "; ".join(f"{n}: macro-F1 {a:.3f}, accuracy {b:.3f}" for n, a, b in zip(names, f1, acc)))"""),
        _md("""**How to read this.** Each pair of bars is one method scored once on the same 2025 Tier A units, which no
method was fitted on. Macro-F1 weighs the four classes equally, so it rewards getting the rare Critical and
Over-Exploited units right. Accuracy is dominated by the many Safe units. **Persistence** (blue: "the category stays
what was last published") beats the random forest `rf|none` on both. That is why v3 serves persistence. The
numbers are the same as in `FINAL_MODEL_REPORT.md`. The test was one-shot but not blind: sealed class counts were
seen in Level 2."""),
        _md("## (d.2) Map of India: certified units, and Tier C units by district"),
        _code("""import csv, json
fc = json.loads((B / "reports/aquaviz_units_v3.geojson").read_text())
assert hashlib.sha256((B / "reports/predictions_2026.csv").read_bytes()).hexdigest() == \\
    json.loads((B / "reports/prospective_2026_manifest.json").read_text())["predictions"]["sha256"], "not the frozen file"
pred = list(csv.DictReader(open(B / "reports/predictions_2026.csv")))
ranked = sorted((p for p in pred if p["tier"] == "A" and p["change_risk"]), key=lambda p: -float(p["change_risk"]))
WATCH = {p["unit_key"] or "RECORD:" + p["row_id"] for p in ranked[:20]}        # the watch list below, outlined in red
COLOURS = {"Safe": "#2e7d32", "Semi-Critical": "#f9a825", "Critical": "#ef6c00", "Over-Exploited": "#6a1b9a", None: "#bdbdbd"}
def colour(props):
    return COLOURS.get(props.get("predicted_category_2026"), COLOURS[None])
for f in fc["features"]:
    pr = f["properties"]
    pr["category"] = pr.get("predicted_category_2026") or "no prediction"
    pr["change risk"] = "" if pr.get("change_risk_2026") is None else f"{pr['change_risk_2026']:.3f}"
states = json.loads((B / "reports/aquaviz_state_outlines.geojson").read_text())
dist = json.loads((B / "reports/aquaviz_districts_tier_c.geojson").read_text())
left_out = sum(dist["units_unmatched"].values())
for f in dist["features"]:
    f["properties"]["colour"] = COLOURS.get(f["properties"]["category"], COLOURS[None])
summary = (f"{len(states['features'])} state outlines, {len(fc['features'])} units, {len(dist['features'])} districts "
           f"with {dist['units_shown']} Tier C units ({left_out} not placed), {len(WATCH)} watch-list units outlined in red")
LEGEND = [(c, k) for k, c in COLOURS.items() if k] + [(COLOURS[None], "no four-class category")]
try:
    import folium
except ImportError:
    folium = None
if folium:
    m = folium.Map(location=[22.5, 80.0], zoom_start=5, tiles=None)   # no basemap: nothing fetched, only our boundaries
    m.get_root().html.add_child(folium.Element("<style>.leaflet-container{background:#ffffff !important}</style>"))
    folium.GeoJson(states, name="States",                       # white = not assessed; drawn first, under everything
                   style_function=lambda f: {"fillColor": "#ffffff", "fillOpacity": 0.85, "color": "#9e9e9e", "weight": 1.2}
                   ).add_to(m)
    folium.GeoJson(dist, name="Tier C (by district)",
                   style_function=lambda f: {"fillColor": f["properties"]["colour"], "fillOpacity": 0.35,
                                             "color": "#424242", "weight": 1, "dashArray": "2 4"},
                   popup=folium.GeoJsonPopup(fields=["district", "state", "note", "units", "unit_list"],
                                             aliases=["District", "State", "Note", "Tier C units", "Units"],
                                             max_width=420)).add_to(m)
    folium.GeoJson(fc, name="AquaViz v3 units",
                   style_function=lambda f: {"fillColor": colour(f["properties"]), "fillOpacity": 0.75,
                                             "color": "red" if f["properties"]["unit_id"] in WATCH else "#616161",
                                             "weight": 3 if f["properties"]["unit_id"] in WATCH else 0.3},
                   popup=folium.GeoJsonPopup(fields=["unit_name", "state", "tier", "category", "change risk"],
                                             aliases=["Unit", "State", "Tier", "Category served 2026", "Change risk"])).add_to(m)
    folium.LayerControl().add_to(m)
    box = "display:inline-block;width:12px;height:12px;margin-right:6px;vertical-align:middle;"
    items = [f'<span style="{box}background:{c}"></span>{k}' for c, k in LEGEND] + [
        f'<span style="{box}border:2px solid red"></span>red outline = high 2026 change risk',
        f'<span style="{box}border:2px dotted #424242"></span>dotted = district-level (Tier C)',
        f'<span style="{box}background:#fff;border:1px solid #9e9e9e"></span>white = not assessed']
    m.get_root().html.add_child(folium.Element(
        '<div style="position:fixed;bottom:20px;left:20px;z-index:9999;background:#fff;color:#000;padding:8px 10px;'
        'border:1px solid #888;border-radius:4px;font:12px sans-serif;line-height:18px">' + "<br>".join(items) + "</div>"))
    print(f"MAP folium: {summary}")
    display(m)
else:                                                           # no folium: the same layers, static, with matplotlib
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from matplotlib.patches import Patch
    def draw(features, style):
        polys, styles = [], []
        for f in features:
            g = f["geometry"]
            for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
                polys.append(poly[0]); styles.append(style(f["properties"]))
        ax.add_collection(PolyCollection(polys, facecolors=[s[0] for s in styles], edgecolors=[s[1] for s in styles],
                                         linewidths=[s[2] for s in styles], linestyles=[s[3] for s in styles]))
    fig, ax = plt.subplots(figsize=(9, 10))
    draw(states["features"], lambda p: ("#ffffff", "#9e9e9e", 0.8, "solid"))
    draw(dist["features"], lambda p: (p["colour"] + "59", "#424242", 0.4, "dotted"))          # 59 = 35 % opacity
    draw(fc["features"], lambda p: (colour(p), "red" if p["unit_id"] in WATCH else "#616161",
                                    1.5 if p["unit_id"] in WATCH else 0.1, "solid"))
    draw(states["features"], lambda p: ("none", "#9e9e9e", 0.6, "solid"))
    ax.autoscale(); ax.set_aspect("equal")
    ax.legend(handles=[Patch(color=c, label=k) for c, k in LEGEND] +
              [Patch(facecolor="none", edgecolor="red", label="red outline = high 2026 change risk"),
               Patch(facecolor="none", edgecolor="#424242", linestyle=":", label="dotted = district-level (Tier C)"),
               Patch(facecolor="white", edgecolor="#9e9e9e", label="white = not assessed")], loc="lower right", fontsize=8)
    ax.set_title("AquaViz v3 (static map; install folium for the interactive one)")
    ax.set_axis_off(); plt.tight_layout(); plt.show()
    print(f"MAP matplotlib (static): {summary}")"""),
        _md("""**How to read this.** The grey lines are all 36 States and Union Territories. A solid shape is one official
assessment unit with a certified polygon (Tier A and Tier B), filled with the category v3 serves for 2026: the last
category published by 31 March 2025 (persistence). **Dotted, pale shapes** are whole districts standing in for Tier C
units, which have no certified unit map: the colour is the most common last official category of that district's
Tier C units (a tie goes to the more stressed one), so it can hide a stressed unit. Click a district for the full list.
Where certified units cover part of a district, click the uncovered part. **Red outlines** mark the 20 watch-list
units below. White = not assessed. The map summary above counts the Tier C units that could not be placed because
their published district name matches no official district; they are not drawn. State outlines are merged from the
official district boundaries. This is a screening view, not an official CGWB/GEC map."""),
        _md("## (d.3) Watch list: the 20 Tier A units with the highest 2026 change risk"),
        _code("""print(f"{'#':>2}  {'unit':<26} {'state':<16} {'category served 2026':<21} {'2025 assessment':<16} change risk")
for i, p in enumerate(ranked[:20], 1):
    print(f"{i:>2}  {p['unit_name'][:26]:<26} {p['state'][:16]:<16} {p['prior_published_category']:<21} "
          f"{p['last_category']:<16} {float(p['change_risk']):.3f}")
print(f"WATCH {len(ranked[:20])} units (of {len(ranked)} Tier A units with a change risk)")
print("Note: the change risk is uncalibrated: a screening hint for where to look first, not a probability.")"""),
        _md("""**How to read this.** The change risk is 1 − P(last published category). It comes from the `rf|none` model,
which lost to persistence on the 2025 test but ranks changes better than chance: change PR-AUC 0.376 vs 0.071 in
development and 0.173 vs 0.080 on 2025. It is **uncalibrated**: 0.78 does not mean a 78 % chance. Use it only to
order units for a closer look. "Category served 2026" is what v3 returns (published by 31 March 2025). "2025
assessment" was published after that cutoff, so v3 does not use it for 2026. Where the two differ, the unit has
already moved once."""),
    ]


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
    watch = re.search(r"WATCH (\d+) units", text)
    res = {"cells_with_errors": len(errs), "metric_rows_shown": len(shown), "metric_rows_not_in_report": missing,
           "golden": gold.group(0) if gold else None, "refusal_shown": "REFUSED:" in text,
           "contract_validated": "contract validated" in text,
           "chart_shown": "CHART " in text and any(o.get("output_type") == "display_data" for c in nb["cells"] for o in c.get("outputs", [])),
           "map_shown": next((l for l in text.splitlines() if l.startswith("MAP ")), None),
           "watch_list_rows": int(watch.group(1)) if watch else 0}
    ok = not errs and shown and not missing and gold and gold.group(1) == gold.group(2) and res["refusal_shown"] \
        and res["contract_validated"] and res["chart_shown"] and res["map_shown"] and res["watch_list_rows"] == 20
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
