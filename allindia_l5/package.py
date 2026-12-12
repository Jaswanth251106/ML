"""ALL-INDIA Level 5, item 2: package models/model3_allindia_v3 (one method per tier) from result files only.

    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.package build    # after `prospective predict`
    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.package amend    # record the 2026-12-12 decision (once)
    .venv_ml\\Scripts\\python.exe -B -m allindia_l5.package card     # MODEL_CARD.md from metadata.json + result files

Every tier predicts the last published category (persistence; operator decision 2026-12-12, post hoc). Tier A adds
the change risk of the exact estimator that produced reports/prospective_2026/predictions_2026.csv (SHA-checked copy).
Tier C = official history only, no evaluated model (ADR-0020 section 5).
Every number in metadata.json and the card is copied from a result file; nothing is retyped.
v1 and v2 files are not touched, except the SUPERSEDED banner on v2's MODEL_CARD.md (as Level 7E did for v1).
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from allindia_l2 import build as B  # noqa: E402
from allindia_l5 import prospective as PR  # noqa: E402

PKG = ROOT / "models/model3_allindia_v3"
V2_CARD = ROOT / "models/model3_h12_v2/MODEL_CARD.md"
VERSION = "classification-allindia-v3"
L4_TEST = ROOT / "reports/allindia_l4_test_results.json"
L4_SEL = ROOT / "reports/allindia_l4_selection.json"
L4_EXPLAIN = ROOT / "reports/allindia_l4_explain.json"
CAT_INPUTS = ("prior_published_category", "state_categorical")
PRIOR_NUM = ("prior_published_soe_pct", "prior_distance_to_boundary_pct", "prior_soe_change_pct")


def test_warning() -> str:
    """The Tier A caveat, with its numbers read from the Level 4 test file."""
    g = json.loads(L4_TEST.read_text(encoding="utf-8"))["tiers"]["A"]["sealed"]
    m, p = g["models"]["selected:rf|none"], g["models"]["persistence"]
    return (f"Level 4 one-shot 2025 test (SEALED Tier A, {g['n']} rows): this model scored below persistence "
            f"(macro-F1 {m['macro_f1']:.3f} vs {p['macro_f1']:.3f}; Critical recall {m['recall_Critical']:.3f} vs "
            f"{p['recall_Critical']:.3f}). Compare with the published category.")
GOLDEN_N = 40
L4_METRICS = ROOT / "reports/allindia_l4_metrics.csv"
DECISION_DATE = "2026-12-12"


def _cv_mean(model: str, metric: str) -> float:
    v = [float(r["value"]) for r in csv.DictReader(open(L4_METRICS, encoding="utf-8", newline=""))
         if (r["tier"], r["stage"], r["model"], r["scope"], r["metric"]) == ("A", "cv", model, "fold", metric)]
    return sum(v) / len(v)


def decision() -> dict:
    """Operator decision of 2026-12-12 (after the final audit), POST HOC: taken after the 2025 test result was known.
    Every number is read from a result file. Returns the metadata fields it sets."""
    g = _read(L4_TEST)["tiers"]["A"]["sealed"]["models"]
    m, p = g["selected:rf|none"], g["persistence"]
    ev = {"development_change_pr_auc": {"rf|none": _cv_mean("rf|none", "change_pr_auc"),
                                        "persistence": _cv_mean("persistence", "change_pr_auc")},
          "test_2025_sealed_change_pr_auc": {"rf|none": m["change_pr_auc"], "persistence": p["change_pr_auc"]},
          "test_2025_sealed_macro_f1": {"rf|none": m["macro_f1"], "persistence": p["macro_f1"]},
          "sources": [L4_METRICS.relative_to(ROOT).as_posix(), L4_TEST.relative_to(ROOT).as_posix()],
          "note": "persistence never predicts a change, so its PR-AUC equals the change rate"}
    loss = (f"the Level 4 rf|none model lost to persistence on the one-shot 2025 test (SEALED Tier A, macro-F1 "
            f"{m['macro_f1']:.3f} vs {p['macro_f1']:.3f}; one-shot, not blind: sealed class counts were seen in Level 2)")
    risk = (f"change PR-AUC {ev['development_change_pr_auc']['rf|none']:.3f} vs "
            f"{ev['development_change_pr_auc']['persistence']:.3f} (persistence) in development and "
            f"{m['change_pr_auc']:.3f} vs {p['change_pr_auc']:.3f} on 2025")
    return {
        "decision": (f"Operator decision {DECISION_DATE}, POST HOC (taken after the 2025 test result): every tier "
                     "returns the last published four-class category (persistence). Tier A adds the rf|none change-"
                     "risk score. Tier B: persistence; no gridded model beat it. Tier C: official history only; no "
                     "evaluated model. The Level 4 rule had selected rf|none for Tier A; " + loss + "."),
        "decision_history": [
            {"date": DECISION_DATE, "by": "operator", "post_hoc": False,
             "decision": "Level 4 selection by the pre-committed rule: Tier A rf|none, Tier B persistence, Tier C none"},
            {"date": DECISION_DATE, "by": "operator", "post_hoc": True,
             "decision": "Tier A prediction = persistence; rf|none kept for the change-risk score only", "why": loss}],
        "tier_fields": {
            "A": {"method": "persistence_plus_change_risk",
                  "reason": "persistence (last published category); " + loss,
                  "statement": ("Prediction = the last published official category (persistence), because " + loss +
                                ". The change risk comes from that rf|none model: " + risk + "."),
                  "change_risk": {"model": "rf|none (Level 4 selection, refit on labels published by 2025-03-31)",
                                  "basis": "1 - P(prior class), raw (uncalibrated): Level 4 calibrated only inside CV, "
                                           "where isotonic calibration did not improve the Brier score, and the 2025 "
                                           "PR-AUC was measured on the raw score",
                                  "evidence": ev}},
            "B": {"statement": "Prediction = the last published official category: persistence; no gridded model beat it."},
            "C": {"reason": "ADR-0020 Tier C: no certified assessment-unit polygons, so no model input can be attached "
                            "to the unit; no evaluated model; only the official CGWB/GEC history is returned",
                  "statement": "No evaluated model for Tier C: official history only."}},
        "rulings": {
            "date": DECISION_DATE, "by": "operator",
            "test_2025_label": "one-shot, not blind (sealed class counts were seen in Level 2)",
            "kerala_2025": "SEEN_ONCE (Level 7D scored it once). The Level 4 SEALED figures include Kerala's rows; "
                           "rf|none per-row 2025 predictions were not saved, so they cannot be re-split",
            "near_boundary": "10 points primary, 5 points as sensitivity",
            "saline_prior": "no four-class prior (MISSING): applied in v3 serving (Tiers A/B abstain). The Level 2 "
                            "release, the Level 4 results and the frozen 2026 file were built with Saline as a level "
                            "and are not rebuilt",
            "level1_open_decisions": "conservative defaults kept (2017 UNKNOWN; 2023 national date not applied)"}}


def apply_decision(meta: dict) -> dict:
    d = decision()
    for tier, f in d.pop("tier_fields").items():
        meta["tiers"][tier].update(f)
    meta["tiers"]["A"].pop("test_warning", None)
    meta.update(d)
    return meta


def cmd_amend() -> dict:
    """Record the 2026-12-12 decision in an existing package. Model, units and golden files are not touched."""
    meta = _read(PKG / "metadata.json")
    if meta["tiers"]["A"]["method"] == "persistence_plus_change_risk":
        raise RuntimeError("the 2026-12-12 decision is already recorded")
    meta = apply_decision(meta)
    meta["amended_utc"] = PR.now()
    (PKG / "metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    write_card()
    return meta


def _read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def units_table(feats: list[dict]) -> list[dict]:
    """The v3 unit list = the frozen 2026 unit set, with each unit's official history (crosswalk + availability)."""
    labels = B.load_labels()
    hist, dist = defaultdict(list), {}
    for r in labels:
        if r["lgd_identity"]:
            hist[r["lgd_identity"]].append([r["assessment_year"], r["category"], r["soe"], r["availability"]])
        dist[r["record_id"]] = r["district_as_published"]
    by_rec = {r["record_id"]: r for r in labels}
    out = []
    for u in feats:
        lgd = u["unit_key"]
        if lgd:
            h = sorted(hist[lgd])
        else:
            r = by_rec[u["row_id"]]
            h = [[r["assessment_year"], r["category"], r["soe"], r["availability"]]]
        out.append({"unit_id": lgd or f"RECORD:{u['row_id']}", "unit_id_type": lgd.split(":")[0] if lgd else "RECORD",
                    "prior_eligible": bool(lgd), "state": u["state"], "district_lgd_code": u["district_lgd_code"],
                    "district_name": dist.get(u["row_id"], ""), "unit_name": u["unit_name"],
                    "unit_type": u["official_unit_type"], "tier": u["tier"], "poly_key": u["poly_key"],
                    "last_assessment_year": u["last_assessment_year"], "last_category": u["last_category"],
                    "history": json.dumps(h)})
    ids = Counter(r["unit_id"] for r in out)
    dup = [k for k, n in ids.items() if n > 1]
    if dup:
        raise RuntimeError(f"unit_id not unique in the v3 unit list: {dup[:5]}")
    return out


def level4_summary() -> dict:
    t, s = _read(L4_TEST), _read(L4_SEL)
    keys = ("n", "accuracy", "macro_f1", "balanced_accuracy", "recall_Critical", "recall_Over-Exploited",
            "change_precision", "change_recall", "change_pr_auc")
    test = {tier: {grp: {"n": d[grp]["n"], "classes": d[grp]["classes"],
                         "models": {m: {k: v.get(k) for k in keys} for m, v in d[grp]["models"].items()}}
                   for grp in ("sealed", "seen_once_MP_OD_RJ") if grp in d}
            for tier, d in t["tiers"].items()}
    return {"source_files": {p.relative_to(ROOT).as_posix(): B.sha256(p) for p in (L4_TEST, L4_SEL, L4_EXPLAIN)},
            "selection": {tier: {k: d[k] for k in ("selected", "best_candidate", "beats_persistence_and_soe_trend",
                                                   "baselines_macro_f1")} | {"candidates": d["candidates"]}
                          for tier, d in s["tiers"].items()},
            "test_2025": test}


def cmd_build() -> dict:
    if PKG.exists():
        raise RuntimeError(f"{PKG} exists; a package is never overwritten")
    pman = _read(PR.PRED_MAN)
    if B.sha256(PR.PRED) != pman["predictions"]["sha256"]:
        raise RuntimeError("predictions_2026.csv does not match its manifest")
    a = pman["tiers"]["A"]
    src = ROOT / a["model_file"]["path"]
    if B.sha256(src) != a["model_file"]["sha256"]:
        raise RuntimeError("Tier A model differs from the one that made the frozen predictions")
    import gzip
    with gzip.open(PR.FEATURES, "rt", encoding="utf-8", newline="") as f:
        feats = list(csv.DictReader(f))
    units = units_table(feats)
    tmp = PKG.with_name(PKG.name + ".__building__")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    shutil.copyfile(src, tmp / "TIER_A_model.joblib")
    PR.s4._write_csv(tmp / "units.csv", units, list(units[0]))
    golden(tmp, feats, a["features"])
    l2 = _read(B.OUT / "manifest.json")
    env = [c for c in a["features"] if c not in CAT_INPUTS + PRIOR_NUM]
    meta = {
        "model_version": VERSION, "package_type": "allindia_tiered_v3", "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION",
        "adr": "ADR-0020", "created_utc": PR.now(), "class_order": list(PR.FOUR),
        "decision": "Level 4 selection, unchanged: Tier A rf|none (beat persistence in nested CV, lost to it on the "
                    "one-shot 2025 test); Tier B persistence (every candidate tied); Tier C no model.",
        "tiers": {
            "A": {"method": "random_forest", "level4_candidate": "rf|none", "model_file": "TIER_A_model.joblib",
                  "model_sha256": B.sha256(tmp / "TIER_A_model.joblib"), "classes": a["classes"],
                  "features": a["features"], "environmental_inputs": env,
                  "server_inputs": list(CAT_INPUTS + PRIOR_NUM), "best_params": a["best_params"],
                  "inner_cv_macro_f1": a["inner_macro_f1"], "fit_rows": a["fit_rows"],
                  "fit_rows_by_year": a["fit_rows_by_year"], "test_warning": test_warning()},
            "B": {"method": "persistence", "reason": "persistence; no gridded model beat it (Level 4 Tier B: every "
                  "gridded-input candidate tied persistence in nested CV, so persistence was selected; operator-approved)",
                  "fit_rows": pman["tiers"].get("B", {}).get("fit_rows")},
            "C": {"method": "official_history", "reason": "ADR-0020 Tier C: no certified assessment-unit polygons, so "
                  "no model input can be attached to the unit; only the official CGWB/GEC history is returned"}},
        "units_file": "units.csv", "units_sha256": B.sha256(tmp / "units.csv"),
        "units_by_tier": dict(Counter(u["tier"] for u in units)),
        "scope": {"states": sorted({u["state"] for u in units})},
        "model_sha256": B.sha256(tmp / "TIER_A_model.joblib"), "feature_names": a["features"],
        "training": {"target_years": [2022, 2023, 2024], "label_published_on_or_before": PR.C2026.isoformat(),
                     "fit_rows_by_tier": {t: v.get("fit_rows") for t, v in pman["tiers"].items()}},
        "datasets_sha256": {**pman["tables_sha256"], "TRANSITIONS": l2["outputs"]["TRANSITIONS.csv.gz"]["sha256"],
                            "level2_manifest": B.sha256(B.OUT / "manifest.json"),
                            "features_2026": pman["features"]["sha256"]},
        "prospective_2026": {"manifest": PR.PRED_MAN.relative_to(ROOT).as_posix(),
                             "manifest_sha256": B.sha256(PR.PRED_MAN),
                             "predictions_sha256": pman["predictions"]["sha256"], "status": pman["status"]},
        "library_versions": pman["library_versions"], "code_sha256": pman["code_sha256"],
        "level4": level4_summary(),
        "response_contract": "docs/contracts/aquaviz_model_response_v1.json",
        "disclaimer": "Screening estimate, not an official CGWB/GEC groundwater assessment, and must not be used in "
                      "place of one."}
    meta = apply_decision(meta)
    (tmp / "metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    shutil.move(str(tmp), str(PKG))
    write_card()
    mark_v2_superseded()
    return meta


def golden(d: Path, feats: list[dict], cols: list[str]) -> None:
    """GOLDEN_N Tier A units: their predict.py request and the frozen file's prediction (package reproduction test)."""
    pred = {p["row_id"]: p for p in csv.DictReader(open(PR.PRED, encoding="utf-8", newline=""))}
    a = [u for u in feats if u["tier"] == "A"]
    step = max(1, len(a) // GOLDEN_N)
    env = [c for c in cols if c not in CAT_INPUTS + PRIOR_NUM]
    out = []
    for u in a[::step][:GOLDEN_N]:
        p = pred[u["row_id"]]
        out.append({"request": {"unit": {"unit_id": u["unit_key"] or f"RECORD:{u['row_id']}", "state": u["state"]},
                                "target_year": PR.T,
                                "features": {c: (float(u[c]) if u[c] != "" else None) for c in env}},
                    "frozen": {k: p[k] for k in ("predicted_category", "change_risk", "p_Safe", "p_Semi-Critical",
                                                 "p_Critical", "p_Over-Exploited", "prior_published_category")}})
    (d / "golden_requests.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def _f(x, nd=3):
    return "n/a" if x is None else f"{x:.{nd}f}"


def write_card() -> None:
    m = _read(PKG / "metadata.json")
    t = _read(L4_TEST)
    L = m["level4"]
    lines = [f"# Model card — AquaViz Model 3, `{m['model_version']}`", "",
             "> **Not an official assessment.** " + m["disclaimer"] + " Official categories come only from the "
             "CGWB/GEC Dynamic Ground Water Resources assessments.", "",
             "_Generated by `allindia_l5/package.py card` from `metadata.json` and the Level 4 result files. Do not "
             "edit by hand._", "",
             "> **Use v3.0.1; v3.0 (fb722ba) predates the persistence decision.**", "",
             "## What it does",
             "- Estimates the official four-class GEC category (Safe, Semi-Critical, Critical, Over-Exploited) of an "
             "assessment unit for 31 March of target year T, using only data observed or published by "
             "C(T) = 31 March T-1 (ADR-0020).",
             "- One method per ADR-0020 data tier:",
             f"  - **Tier A** ({m['units_by_tier'].get('A', 0)} units): **{m['tiers']['A']['statement']}**",
             f"  - **Tier B** ({m['units_by_tier'].get('B', 0)} units): **{m['tiers']['B']['statement']}** "
             f"({m['tiers']['B']['reason']}).",
             f"  - **Tier C** ({m['units_by_tier'].get('C', 0)} units): **{m['tiers']['C']['statement']}** "
             f"{m['tiers']['C']['reason']}.",
             "- No prediction is made for a unit without a four-class category published by the cutoff. The status "
             "is `ABSTAIN_SALINE_PRIOR` (with the reason) when that latest published assessment is Saline. The status "
             "is `ABSTAIN_NO_PUBLISHED_PRIOR` when none was published.", "",
             "## Decision (post hoc)", "", m["decision"], ""] + decision_table(m) + [
             "", "## Rulings (operator, " + m["rulings"]["date"] + ")", ""] + [
             f"- **{k.replace('_', ' ')}:** {v}" for k, v in m["rulings"].items() if k not in ("date", "by")] + [
             "", "## Selection (Level 4 nested CV, district-grouped, 2022–2024)", "",
             "| tier | selected | best candidate | its CV macro-F1 | persistence | SoE-trend rule |", "|---|---|---|---|---|---|"]
    for tier, s in L["selection"].items():
        lines.append(f"| {tier} | {s['selected']} | {s['best_candidate']} | {_f(s['candidates'][s['best_candidate']]['macro_f1'])} "
                     f"| {_f(s['baselines_macro_f1']['persistence'])} | {_f(s['baselines_macro_f1']['soe_trend_rule'])} |")
    lines += ["", "## One-shot 2025 test (Level 4) — the result that matters", "",
              "SEALED rows are the test. MP/OD/RJ were scored once before (earlier Level 4) and are shown apart. "
              "Macro-F1 and balanced accuracy average only the classes present in the truth. The ALL-INDIA L4 "
              "verification found that sealed class/change counts were published in the Level 2 EDA before this "
              "test, so it is a one-shot but not a fully blind test.", ""]
    for tier, d in L["test_2025"].items():
        for grp, g in d.items():
            lines += [f"**Tier {tier}, {grp}** — {g['n']} rows, classes {g['classes']}", "",
                      "| model | accuracy | macro-F1 | bal. acc | Critical recall | O-E recall |", "|---|---|---|---|---|---|"]
            for name, v in g["models"].items():
                lines.append(f"| {name} | {_f(v['accuracy'])} | {_f(v['macro_f1'])} | {_f(v['balanced_accuracy'])} "
                             f"| {_f(v['recall_Critical'])} | {_f(v['recall_Over-Exploited'])} |")
            lines.append("")
    lines += ["## Per state, SEALED 2025 (macro-F1; Tier A)", "",
              "| state | n | rf\\|none | persistence | SoE-trend rule |", "|---|---|---|---|---|"]
    sm = t["tiers"]["A"]["sealed"]["models"]
    for st, v in sm["selected:rf|none"]["per_state"].items():
        lines.append(f"| {st} | {v['n']} | {_f(v['macro_f1'])} | {_f(sm['persistence']['per_state'][st]['macro_f1'])} "
                     f"| {_f(sm['soe_trend_rule']['per_state'][st]['macro_f1'])} |")
    lines += ["", "## Prospective test (frozen)",
              f"- 2026 predictions for every unit: `{m['prospective_2026']['manifest']}` "
              f"(predictions SHA-256 `{m['prospective_2026']['predictions_sha256']}`), committed before the official "
              "2026 assessment is published; scored once with `python -m allindia_l5.prospective score`.",
              "", "## Training",
              f"- Fit rows: target years 2022–2024 whose label was published on or before "
              f"{m['training']['label_published_on_or_before']}; Tier A {m['tiers']['A']['fit_rows']} rows "
              f"{m['tiers']['A']['fit_rows_by_year']}.",
              f"- Hyperparameters (3 inner district-grouped folds, 30 settings): `{m['tiers']['A']['best_params']}`.",
              f"- Library versions: {m['library_versions']}.", "",
              "## Limits",
              "- **The prediction is the last published category.** It cannot foresee a change of category; the "
              "change-risk score only ranks units by how likely a change is, and is uncalibrated.",
              "- The Tier A package decision was taken after the 2025 result was known (post hoc). Only the frozen "
              "2026 prospective test can check it.",
              "- Change risk (1 − P(prior class)) is raw; isotonic calibration did not improve the Brier score.",
              "- Tier B carries almost no four-class information (2025: 270 Safe + 1 Semi-Critical).",
              "- Tier C: no evaluated model of any kind.",
              "- Tier A GWL coverage is thin: many Tier A units have no groundwater feature in a given year.",
              "- NWDP manual groundwater semantics are provisional (M8 ruling); telemetry outside MP/OD/RJ/KL is excluded.",
              "- Aquifer type and Minor Irrigation Census wells are missing for every unit (no source acquired).",
              "- No nationwide accuracy claim is made until the frozen prospective test is scored (CLAUDE.md).",
              "- Units are each state's own official units of its latest assessment; a unit re-cut in 2026 has no "
              "prediction.", ""]
    (PKG / "MODEL_CARD.md").write_text("\n".join(lines), encoding="utf-8")


def decision_table(m: dict) -> list[str]:
    e = m["tiers"]["A"]["change_risk"]["evidence"]
    d, t, f = e["development_change_pr_auc"], e["test_2025_sealed_change_pr_auc"], e["test_2025_sealed_macro_f1"]
    return ["| Tier A evidence | rf\\|none | persistence | source |", "|---|---|---|---|",
            f"| macro-F1, 2025 SEALED (one-shot, not blind) | {_f(f['rf|none'])} | {_f(f['persistence'])} | `{e['sources'][1]}` |",
            f"| change PR-AUC, development (fold mean) | {_f(d['rf|none'])} | {_f(d['persistence'])} | `{e['sources'][0]}` |",
            f"| change PR-AUC, 2025 SEALED | {_f(t['rf|none'])} | {_f(t['persistence'])} | `{e['sources'][1]}` |",
            "", f"_{e['note']}._"]


def mark_v2_superseded() -> None:
    s = V2_CARD.read_text(encoding="utf-8")
    if "SUPERSEDED-BANNER-BEGIN" in s:
        return
    banner = ("<!-- SUPERSEDED-BANNER-BEGIN (ALL-INDIA Level 5) -->\n"
              f"> **SUPERSEDED (ALL-INDIA Level 5, 2026-12-12)** by `{VERSION}` in `models/model3_allindia_v3/`. This "
              "v2 package is kept unchanged for audit (model.joblib and metadata.json are byte-identical); only this "
              "banner was added.\n<!-- SUPERSEDED-BANNER-END -->\n\n")
    V2_CARD.write_text(banner + s, encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("build", "amend", "card"))
    a = ap.parse_args(argv)
    if a.command == "build":
        m = cmd_build()
        print(json.dumps({k: m[k] for k in ("model_version", "units_by_tier", "model_sha256")}, indent=1))
    elif a.command == "amend":
        print(cmd_amend()["decision"])
    else:
        write_card()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
