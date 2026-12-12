"""ALL-INDIA Level 5, item 7: FINAL_MODEL_REPORT.md, sih_slide_numbers.md, sih_demo_script.md and
reports/final_model_metrics_v3.csv — from result files only (every number is read, none is typed).

    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.report
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports"
SRC = {"selection": R / "allindia_l4_selection.json", "test": R / "allindia_l4_test_results.json",
       "explain": R / "allindia_l4_explain.json", "package": ROOT / "models/model3_allindia_v3/metadata.json",
       "prospective": R / "prospective_2026/manifest.json", "predictions": R / "prospective_2026/predictions_2026.csv",
       "geojson": R / "aquaviz_units_v3.manifest.json", "v2": ROOT / "models/model3_h12_v2/metadata.json",
       "v1_test": R / "level4_test2025.json"}
METRICS = R / "final_model_metrics_v3.csv"
FINAL, SLIDES, SCRIPT = R / "FINAL_MODEL_REPORT.md", R / "sih_slide_numbers.md", R / "sih_demo_script.md"
COLS = ("tier", "group", "model", "n", "accuracy", "macro_f1", "balanced_accuracy", "recall_Critical",
        "recall_Over-Exploited")
IST = timezone(timedelta(hours=5, minutes=30))


def _j(k):
    return json.loads(SRC[k].read_text(encoding="utf-8"))


def fmt(v) -> str:
    """One formatting rule for the CSV, the report tables and the notebook (so they compare as text)."""
    return "n/a" if v is None or v != v else (str(v) if isinstance(v, int) else f"{v:.3f}")


def metric_rows() -> list[dict]:
    t = _j("test")
    out = []
    for tier, d in t["tiers"].items():
        for grp in ("sealed", "seen_once_MP_OD_RJ"):
            for m, v in d.get(grp, {}).get("models", {}).items():
                out.append({"tier": tier, "group": grp, "model": m, **{k: fmt(v.get(k)) for k in COLS[3:]}})
    return out


def table(rows: list[dict]) -> list[str]:
    return ["| " + " | ".join(COLS) + " |", "|" + "---|" * len(COLS)] + \
        ["| " + " | ".join(r[c] for c in COLS) + " |" for r in rows]


def change_risk_table(pkg: dict) -> list[str]:
    e = pkg["tiers"]["A"]["change_risk"]["evidence"]
    d, t, f = e["development_change_pr_auc"], e["test_2025_sealed_change_pr_auc"], e["test_2025_sealed_macro_f1"]
    return ["| Tier A evidence | rf\\|none | persistence | source |", "|---|---:|---:|---|",
            f"| macro-F1, 2025 SEALED (one-shot, not blind) | {fmt(f['rf|none'])} | {fmt(f['persistence'])} | `{e['sources'][1]}` |",
            f"| change PR-AUC, development (fold mean) | {fmt(d['rf|none'])} | {fmt(d['persistence'])} | `{e['sources'][0]}` |",
            f"| change PR-AUC, 2025 SEALED | {fmt(t['rf|none'])} | {fmt(t['persistence'])} | `{e['sources'][1]}` |",
            "", f"_{e['note']}. Change risk: {pkg['tiers']['A']['change_risk']['basis']}._"]


def near_counts() -> str:
    """Near-boundary counts per tier-year at 10 points (primary) and 5 points (sensitivity), from the Level 2 tables."""
    import gzip
    from allindia_l2 import rules
    out = []
    for t in ("A", "B", "C"):
        c10, c5 = Counter(), Counter()
        with gzip.open(ROOT / f"data/processed/allindia/level2_20261212/TIER_{t}.csv.gz", "rt", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                v = float(r["prior_published_soe_pct"]) if r["prior_published_soe_pct"] else None
                c10[r["target_year"]] += rules.near_boundary(v, 10.0)
                c5[r["target_year"]] += rules.near_boundary(v, 5.0)
        out += [f"{t} {y}: {c10[y]} (10 pt) / {c5[y]} (5 pt)" for y in sorted(c10) if c10[y] or c5[y]]
    return "; ".join(out) + ". No development row has a prior SoE, so near-boundary metrics exist only for 2025"


def sources_line() -> str:
    return ", ".join(f"`{p.relative_to(ROOT).as_posix()}` ({hashlib.sha256(p.read_bytes()).hexdigest()[:12]})"
                     for p in SRC.values() if p.exists())


def main() -> int:
    sel, test, exp, pkg, pro, geo = _j("selection"), _j("test"), _j("explain"), _j("package"), _j("prospective"), _j("geojson")
    rows = metric_rows()
    with open(METRICS, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    pred = list(csv.DictReader(open(SRC["predictions"], encoding="utf-8", newline="")))
    by = {(r["tier"], r["group"], r["model"]): r for r in rows}
    a_m, a_p = by[("A", "sealed", "selected:rf|none")], by[("A", "sealed", "persistence")]
    sa = sel["tiers"]["A"]
    gen = datetime.now(IST).isoformat(timespec="seconds")
    pc = Counter((p["tier"], p["predicted_category"] or "(none)") for p in pred)
    four = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
    served = Counter((p["tier"], p["prior_published_category"] if p["tier"] != "C" and p["prior_published_category"] in four
                      else "(none)") for p in pred)
    md = [f"# AquaViz Model 3 — final model report (ALL-INDIA v3)", "",
          f"_Generated by `allindia_l5/report.py` on {gen} from result files only: {sources_line()}._", "",
          "> Not an official CGWB/GEC assessment. Every model number stands next to persistence (the last published "
          "official category) on the same rows.", "",
          "## 1. Outcome", "",
          f"- **Package `{pkg['model_version']}`** (`models/model3_allindia_v3/`). **Every tier returns the last "
          "published official category (persistence).** Tier A adds the `rf|none` change-risk score; Tier B: "
          "persistence, no gridded model beat it; Tier C: official history only, no evaluated model. Units: "
          f"{pkg['units_by_tier']}.",
          "- **This package choice is post hoc:** " + pkg["decision"],
          f"- **On the one-shot 2025 test, persistence beat the model** in Tier A: macro-F1 {a_p['macro_f1']} vs "
          f"{a_m['macro_f1']}, Critical recall {a_p['recall_Critical']} vs {a_m['recall_Critical']} "
          f"(SEALED, {a_m['n']} rows).",
          f"- The model had won the pre-registered nested CV ({fmt(sa['candidates']['rf|none']['macro_f1'])} vs "
          f"persistence {fmt(sa['baselines_macro_f1']['persistence'])}); the ALL-INDIA L4 handoff traces the reversal "
          "to a fit set with few published priors.",
          f"- **Frozen prospective test:** 2026 predictions for {len(pred)} units, committed before the official 2026 "
          f"assessment (`reports/prospective_2026/`, predictions SHA-256 `{pro['predictions']['sha256'][:16]}…`).",
          "- `classification-h12-v2` and `classification-h12-v1` are SUPERSEDED and kept unchanged for audit.",
          "- **No nationwide accuracy claim** is made until the prospective test is scored.", "",
          "## 2. Why persistence, and what the change risk adds (Tier A)", ""] + change_risk_table(pkg) + [
          "", "### Operator rulings (" + pkg["rulings"]["date"] + ")", ""] + \
          [f"- **{k.replace('_', ' ')}:** {v}" for k, v in pkg["rulings"].items() if k not in ("date", "by")] + [
          f"- Kerala 2025 per state (SEALED block, macro-F1): rf\\|none "
          f"{fmt(test['tiers']['A']['sealed']['models']['selected:rf|none']['per_state'].get('Kerala', {}).get('macro_f1'))}, "
          f"persistence {fmt(test['tiers']['A']['sealed']['models']['persistence']['per_state'].get('Kerala', {}).get('macro_f1'))} "
          f"(n = {test['tiers']['A']['sealed']['models']['persistence']['per_state'].get('Kerala', {}).get('n')}).",
          f"- Near-boundary rows (prior SoE within the margin): {near_counts()}.", "",
          "## 2b. Selection (nested CV, district-grouped, 2022–2024)", "",
          "| tier | selected | candidate | CV macro-F1 | persistence | SoE-trend rule |", "|---|---|---|---|---|---|"]
    for tier, s in sel["tiers"].items():
        for c, v in s["candidates"].items():
            md.append(f"| {tier} | {'**' + c + '**' if c == s['selected'] else ''} | {c} | {fmt(v['macro_f1'])} | "
                      f"{fmt(s['baselines_macro_f1']['persistence'])} | {fmt(s['baselines_macro_f1']['soe_trend_rule'])} |")
    md += ["", "## 3. One-shot 2025 test (Level 4)", "",
           "SEALED = the test. `seen_once_MP_OD_RJ` was scored before (earlier Level 4) and is not a held-out test. "
           "Macro-F1 and balanced accuracy average the classes present in the truth. The ALL-INDIA L4 verification "
           "found that sealed class/change counts had been published in the Level 2 EDA before this test: one-shot, "
           "not fully blind. Kerala's 2025 rows had been scored once in Level 7D.", ""] + table(rows) + \
          ["", "## 4. Explainability (development rows, Tier A)", "",
           "| input | permutation importance (macro-F1) |", "|---|---|"] + \
          [f"| {k} | {fmt(v)} |" for k, v in list(exp["A"]["permutation_importance"].items())[:8]] + \
          ["", f"State-prediction check: balanced accuracy {fmt(exp['A']['state_prediction']['balanced_accuracy'])} "
               f"({exp['A']['state_prediction']['states']} states, chance {fmt(exp['A']['state_prediction']['chance'])}).", "",
           "## 5. Prospective 2026 (frozen, not yet scored)", "",
           f"- Cutoff C(2026) = {pro['prediction_cutoff']}; fit rows per tier: "
           f"{ {t: v.get('fit_rows') for t, v in pro['tiers'].items()} }.",
           "- Served 2026 category (persistence) by tier: " + ", ".join(f"{t}/{c}: {n}" for (t, c), n in sorted(served.items())) + ".",
           "- Frozen rf\\|none 2026 category (Tier A, scored as frozen): " + ", ".join(f"{c}: {n}" for (t, c), n in sorted(pc.items()) if t == "A") + ".",
           f"- Map: `reports/aquaviz_units_v3.geojson` ({geo['features']} drawn units, "
           f"{geo['units_without_certified_polygon']} without a certified polygon).", "",
           "## 6. Limits", "",
           "- The served category is the last published one: it cannot foresee a change. The change risk only ranks units.",
           "- The Tier A package decision was taken after the 2025 result (post hoc); only the 2026 prospective test checks it.",
           "- Change risk is uncalibrated. Tier A groundwater coverage is thin; NWDP manual semantics are provisional.",
           "- Aquifer and Minor Irrigation Census inputs are missing. Tier B is almost all Safe; Tier C has no model.",
           "- Level 2 verification findings are settled by the operator rulings in section 2 (records, not rebuilds).", ""]
    FINAL.write_text("\n".join(md), encoding="utf-8")

    pm = by[("A", "seen_once_MP_OD_RJ", "persistence")]
    sm = by[("A", "seen_once_MP_OD_RJ", "selected:rf|none")]
    sl = ["# Numbers for the SIH slides — AquaViz Model 3 (ALL-INDIA v3)", "",
          f"_Generated by `allindia_l5/report.py` on {gen}; every value is read from the file named. Copy exactly._", "",
          "Say on the slide: **screening aid, not an official assessment. It returns the last published category "
          "(persistence), because persistence beat our model on the one-shot 2025 test (not blind); the model adds a "
          "change-risk score.**", "",
          "| Slide number | Model accuracy | Model macro-F1 | Persistence accuracy | Persistence macro-F1 | Source |",
          "|---|---:|---:|---:|---:|---|",
          f"| Tier A nested CV 2022–2024 (mean outer macro-F1) | | {fmt(sa['candidates']['rf|none']['macro_f1'])} | | "
          f"{fmt(sa['baselines_macro_f1']['persistence'])} | `reports/allindia_l4_selection.json` |",
          f"| Tier A 2025 SEALED one-shot ({a_m['n']} rows) | {a_m['accuracy']} | {a_m['macro_f1']} | {a_p['accuracy']} | "
          f"{a_p['macro_f1']} | `reports/allindia_l4_test_results.json` |",
          f"| Tier A 2025 MP/OD/RJ, seen once ({sm['n']} rows) | {sm['accuracy']} | {sm['macro_f1']} | {pm['accuracy']} | "
          f"{pm['macro_f1']} | `reports/allindia_l4_test_results.json` |", ""] + change_risk_table(pkg) + ["",
          "| Other slide number | Value | Source |", "|---|---|---|",
          f"| Units by tier | {pkg['units_by_tier']} | `models/model3_allindia_v3/metadata.json` |",
          f"| States/UTs covered | {len(pkg['scope']['states'])} | `models/model3_allindia_v3/metadata.json` |",
          f"| Tier A Critical recall 2025 (model / persistence) | {a_m['recall_Critical']} / {a_p['recall_Critical']} | "
          "`reports/allindia_l4_test_results.json` |",
          f"| 2026 predictions frozen | {len(pred)} units | `reports/prospective_2026/manifest.json` |",
          f"| Map units drawn | {geo['features']} | `reports/aquaviz_units_v3.manifest.json` |", ""]
    SLIDES.write_text("\n".join(sl), encoding="utf-8")

    ex = {t: next((p for p in pred if p["tier"] == t), None) for t in "ABC"}
    sc = ["# SIH demo script — AquaViz Model 3 (ALL-INDIA v3)", "",
          f"_Generated by `allindia_l5/report.py` on {gen}. Numbers come from `reports/sih_slide_numbers.md`; read them "
          "from there, do not improvise._", "",
          "## 1. Opening (30 s)",
          "- \"AquaViz screens groundwater stress for every official assessment unit in India, one assessment ahead. "
          "It is a screening aid, not an official CGWB assessment.\"", "",
          "## 2. Honest result (60 s)",
          f"- Show the slide table. \"Our model won cross-validation, {fmt(sa['candidates']['rf|none']['macro_f1'])} against "
          f"{fmt(sa['baselines_macro_f1']['persistence'])}. On the one-shot 2025 test the last published category was "
          f"better: {a_p['macro_f1']} against {a_m['macro_f1']}. So the app returns the published category, and the "
          "model only adds a change-risk score that ranks units better than chance.\"", "",
          "## 3. Live demo (2 min)",
          "1. Open the Colab notebook `notebooks/aquaviz_model3_demo.ipynb`, run all cells (loads `demo_bundle.zip`, "
          "checks every SHA-256).",
          "2. Show the golden check: the packaged model reproduces the frozen 2026 predictions.",
          "3. Show one response per tier, all in the shared contract `docs/contracts/aquaviz_model_response_v1.json`:"]
    for t, p in ex.items():
        if p:
            sc.append(f"   - Tier {t}: {p['unit_name']} ({p['state']}) — method `{p['model']}`.")
    sc += ["4. Open `reports/aquaviz_units_v3.geojson` in geojson.io or QGIS: colour by `tier`, then by "
           "`predicted_category_2026`.", "",
           "## 4. Prospective test (30 s)",
           f"- \"We froze {len(pred)} predictions for 2026 and committed them before CGWB publishes the 2026 assessment. "
           "We will score them once, on publication.\"", "",
           "## 5. Questions to expect",
           "- *Why not use the model's category?* Because it lost to persistence on the test; we report that. We "
           "decided this after seeing the 2025 result, so the 2026 prospective test is the real check.",
           "- *Is this official?* No. Official categories come only from CGWB/GEC assessments.", ""]
    SCRIPT.write_text("\n".join(sc), encoding="utf-8")
    print(f"wrote {FINAL.name}, {SLIDES.name}, {SCRIPT.name}, {METRICS.name} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
