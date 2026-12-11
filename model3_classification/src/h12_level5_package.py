"""AquaViz Model 3 — Level 5: final model, packaging and generated reports.

    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level5_package train    # model + metadata
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level5_package card     # MODEL_CARD.md
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level5_package report   # final report + slides

Model choice: unchanged from Level 4 (``reports/level4_selection.json``). The operator chose the MANUAL_GE2
dataset's selection, ``hist_gradient_boosting|none|ordinal``, on 2026-12-11. The hyperparameters are the ones
Level 4 tuned on the 2025 fit rows (``reports/level4_test2025.json``); nothing is re-tuned.

2025 rows: Level 4 scored them once (marker ``logs/level4/test_scored.json``). This module reads them only
after checking that the scoring is finished and committed. It refits on them for the deployed model, and reads
them to check that the Level 4 configuration reproduces the saved Level 4 predictions. It computes no new
2025 score; the only 2025 metrics in its outputs are copied from the Level 4 files.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import platform
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from model3_classification.src import h12_level3 as L3
from model3_classification.src import h12_level4 as L4
from model3_classification.src import predict as P
from offline_preparation.features import leakage

ROOT = L3.ROOT
DATASET = "MANUAL_GE2"
MODEL_VERSION = "classification-h12-v1"
MODEL_DIR = P.MODEL_DIR_V1          # Level 7E: the default package moved to v2
MODEL_FILE = "model.joblib"
CLASSES = list(L3.CLASSES)
IST = timezone(timedelta(hours=5, minutes=30))
SELECTION = ROOT / "reports" / "level4_selection.json"
TEST2025 = ROOT / "reports" / "level4_test2025.json"
RESULTS4 = ROOT / "reports" / "level4_results.md"
PRED4 = L4.OUTDATA / f"test2025_predictions_{DATASET.lower()}.csv"
OUTDATA = ROOT / "data" / "processed" / "h12_level5"
GOLDEN = OUTDATA / "golden_requests.json"
CHECK_N = 10
COUNT_FEATURES = ("gwl_manual_n_stations", "gwl_telemetric_n_stations", "rf_n_stations")
LABEL_BASIS = ("Trained on official CGWB/GEC Dynamic Ground Water Resources assessment categories (BLOCK units; "
               "label snapshot step2_v2_20261210, publication-gated). The prediction is a model estimate of the "
               "category for 31 March of target_year, not the official category.")
MINIMUM_INPUT = {
    "description": "Same gate the MANUAL_GE2 training rows passed (offline_followup/step4_h12_dataset.py "
                   "_feature_row): >= 1 groundwater group with >= 1 station and its four seasonal depth "
                   "features, and >= 1 rainfall station with mean daily rainfall and wet-day fraction.",
    "gwl_groups": [{"name": "Manual", "count": "gwl_manual_n_stations",
                    "required": ["gwl_manual_pre_monsoon_depth_m", "gwl_manual_post_monsoon_depth_m",
                                 "gwl_manual_fluctuation_m", "gwl_manual_window_median_depth_m"]},
                   {"name": "Telemetric", "count": "gwl_telemetric_n_stations",
                    "required": ["gwl_telemetric_pre_monsoon_depth_m", "gwl_telemetric_post_monsoon_depth_m",
                                 "gwl_telemetric_fluctuation_m", "gwl_telemetric_window_median_depth_m"]}],
    "rainfall": {"count": "rf_n_stations", "required": ["rf_mean_daily_mm", "rf_wet_day_fraction"]},
}
# ADR-0017 §1.7 forbidden predictor prefixes, plus the label/baseline columns of the dataset
FORBIDDEN_PREFIXES = ("official_", "stage", "extraction", "resource", "recharge", "category", "label", "future_",
                      "baseline_", "fit_eligible", "earliest_verified")


def now_ist() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def sha(p: Path) -> str:
    return L3.sha256_file(p)


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def forbidden(names) -> list[str]:
    return [n for n in names if n.lower().startswith(FORBIDDEN_PREFIXES)]


# ----------------------------------------------------------------------------------------------- data
def consumed_test_problems() -> list[str]:
    """2025 may be read here only after Level 4's one scoring is finished AND committed."""
    probs = []
    try:
        m = json.loads(L4.MARKER.read_text(encoding="utf-8"))
        if m.get("status") != "DONE":
            probs.append(f"{L4.MARKER.name} status is {m.get('status')!r}, not DONE")
    except (OSError, ValueError) as e:
        probs.append(f"Level 4 marker unreadable: {e}")
    rel = TEST2025.relative_to(ROOT).as_posix()
    if not git("ls-files", rel):
        probs.append(f"{rel} is not committed")
    elif git("diff", "--name-only", "HEAD", "--", rel):
        probs.append(f"{rel} differs from HEAD")
    return probs


def load_all_rows(name: str = DATASET) -> tuple[list[dict], list[str], dict]:
    """Every row (2022-2025) of one dataset, after the approval and consumed-test checks."""
    probs = consumed_test_problems()
    if probs:
        raise PermissionError("2025 rows refused: " + "; ".join(probs))
    man = json.loads((L3.BUILD / name / "manifest.json").read_text(encoding="utf-8"))
    table = L3.BUILD / name / man["file"]
    L3.check_approval(L3.APPROVAL, name, table)
    preds = list(man["design_predictors"])
    keep = list(L3.KEEP_COLS) + ["label_publication_date", "earliest_verified_availability"] + preds
    with gzip.open(table, "rt", encoding="utf-8", newline="") as f:
        rows = [{c: r[c] for c in keep} for r in csv.DictReader(f)]
    return rows, preds, {"manifest": man, "table": table}


def eligible(rows: list[dict], as_of: str) -> list[dict]:
    """ADR-0017 §1.7: a label may be used for fitting once published. Every row's label must be one of the
    four official categories and available (earliest_verified_availability) on or before `as_of`."""
    return [r for r in rows if r[L3.TARGET] in CLASSES and r["earliest_verified_availability"]
            and r["earliest_verified_availability"] <= as_of]


def level4_settings() -> tuple[str, dict]:
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))["datasets"][DATASET]["chosen"]
    t = json.loads(TEST2025.read_text(encoding="utf-8"))["datasets"][DATASET]["model"]
    if t["chosen"] != sel or sel == "NO_MODEL_SELECTED":
        raise RuntimeError(f"Level 4 selection {sel!r} and test model {t['chosen']!r} disagree")
    return sel, dict(t["best_params"])


def make_estimator(chosen: str, params: dict):
    fam, strat, fr = chosen.split("|")
    est, _grid = L4.build(fam, strat, fr)
    return est.set_params(**params)


def request_for(r: dict, preds: list[str]) -> dict:
    def val(k):
        v = r[k]
        if v == "":
            return None
        return int(float(v)) if k in COUNT_FEATURES else float(v)
    return {"geography": {"state": r["state"], "block_lgd": r["block_lgd"],
                          "district_lgd_code": r[L3.GROUP]},
            "target_year": int(r["target_year"]), "features": {k: val(k) for k in preds}}


def pick(rows: list[dict], n: int) -> list[dict]:
    """n rows spread evenly over the rows sorted by candidate_id (deterministic, no randomness)."""
    s = sorted(rows, key=lambda r: r["candidate_id"])
    return [s[round(i * (len(s) - 1) / (n - 1))] for i in range(n)]


# ----------------------------------------------------------------------------------------------- train
def cmd_train(log=print) -> dict:
    import joblib
    import numpy as np
    import scipy
    import sklearn

    chosen, params = level4_settings()
    rows, preds, info = load_all_rows()
    if forbidden(preds):
        raise RuntimeError(f"forbidden predictor names: {forbidden(preds)}")
    leakage.assert_no_leakage(preds, [], date(L3.SEALED_YEAR, 3, 31))   # forbidden-name guard (ADR-0017)

    # 1. Level 4 configuration reproduces the saved Level 4 2025 predictions (integrity check, not a score)
    fit = [r for r in rows if int(r["target_year"]) < L3.SEALED_YEAR and r[L4.FIT_FLAG] == "True"]
    test = {r["candidate_id"]: r for r in rows if int(r["target_year"]) == L3.SEALED_YEAR}
    ref = make_estimator(chosen, params).fit(L3.matrix(fit, preds), np.array([r[L3.TARGET] for r in fit]))
    with open(PRED4, encoding="utf-8", newline="") as f:
        saved = list(csv.DictReader(f))
    got = ref.predict(L3.matrix([test[s["candidate_id"]] for s in saved], preds))
    same = sum(str(g) == s["model"] for g, s in zip(got, saved))
    log(f"Level 4 reproduction: {same}/{len(saved)} saved 2025 predictions equal")
    if same != len(saved):
        raise RuntimeError("Level 4 configuration does not reproduce the saved Level 4 predictions")

    # 2. Final model on every eligible row 2022-2025
    trained_at = now_ist()
    train = eligible(rows, trained_at[:10])
    X, y = L3.matrix(train, preds), np.array([r[L3.TARGET] for r in train])
    gate_fail = [r["candidate_id"] for r in train
                 if P.insufficient({k: (None if r[k] == "" else float(r[k])) for k in preds}, MINIMUM_INPUT)]
    if gate_fail:
        raise RuntimeError(f"{len(gate_fail)} training rows fail the minimum-input gate: {gate_fail[:5]}")
    model = make_estimator(chosen, params).fit(X, y)
    if [str(c) for c in model.classes_] != CLASSES:
        raise RuntimeError(f"unexpected class order {model.classes_}")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_DIR / MODEL_FILE, compress=3)

    t4 = json.loads(TEST2025.read_text(encoding="utf-8"))["datasets"][DATASET]
    copied = {m: {"overall": t4["scores"][m]["overall"], "confusion": t4["scores"][m]["confusion"],
                  "per_state": t4["scores"][m]["per_state"]} for m in ("model", *L3.BASELINES)}
    check_results_md(copied)
    by_state = Counter(r["state"] for r in train)
    meta = {
        "model_version": MODEL_VERSION,
        "model_file": MODEL_FILE,
        "model_sha256": sha(MODEL_DIR / MODEL_FILE),
        "model_bytes": (MODEL_DIR / MODEL_FILE).stat().st_size,
        "estimator": {"level4_candidate": chosen, "hyperparameters": params,
                      "hyperparameter_source": "reports/level4_test2025.json (tuned in Level 4 on the 2025 fit "
                                               "rows; not re-tuned)",
                      "description": "Ordinal (Frank & Hall cumulative binary) HistGradientBoostingClassifier, "
                                     "no class weights, no resampling; missing values handled natively.",
                      "code": "model3_classification/src/h12_level4.py (OrdinalClassifier, build)",
                      "code_sha256": sha(ROOT / "model3_classification" / "src" / "h12_level4.py")},
        "feature_names": preds,
        "count_features": list(COUNT_FEATURES),
        "class_order": CLASSES,
        "feature_ranges": {k: [float(np.nanmin(X[:, i])), float(np.nanmax(X[:, i]))]
                           for i, k in enumerate(preds) if not np.all(np.isnan(X[:, i]))},
        "minimum_input": MINIMUM_INPUT,
        "dataset": {"name": DATASET, "release": info["manifest"]["release"],
                    "file": info["table"].relative_to(ROOT).as_posix(), "sha256": sha(info["table"]),
                    "manifest_sha256": sha(L3.BUILD / DATASET / "manifest.json"),
                    "design": info["manifest"]["design"],
                    "status": info["manifest"]["status"]},
        "label_source": {"authority": "Official CGWB/GEC Dynamic Ground Water Resources assessments",
                         "snapshot": "step2_v2_20261210 (offline_followup/step2_v2_publication.py)",
                         "column": L3.TARGET, "unit": "BLOCK", "polygons": "Bharat Maps BLOCK 2017 "
                         "(applied to 2022-2025 labels; vintage equivalence unverified)"},
        "label_basis": LABEL_BASIS,
        "cutoff_rule": {"contract": "ADR-0017 H12", "target_reference_date": "31 March T",
                        "prediction_cutoff": "C(T) = 31 March T-1",
                        "feature_window": "1 April T-2 .. 31 March T-1",
                        "fit_rule": "a label is used for fitting only once published "
                                    "(earliest_verified_availability <= training date)"},
        "scope": {"states": list(L3.STATES), "unit": "BLOCK", "horizon": "H12"},
        "training": {"timestamp": trained_at, "rows": len(train), "rows_total_in_dataset": len(rows),
                     "eligibility": "official category present and earliest_verified_availability <= "
                                    f"{trained_at[:10]}; rows excluded: {len(rows) - len(train)}",
                     "target_years": sorted({int(r["target_year"]) for r in train}),
                     "rows_by_year": dict(sorted(Counter(r["target_year"] for r in train).items())),
                     "rows_by_state": dict(sorted(by_state.items())),
                     "class_counts": {c: int((y == c).sum()) for c in CLASSES},
                     "rows_by_state_year": {st: dict(sorted(Counter(r["target_year"] for r in train
                                                                    if r["state"] == st).items()))
                                            for st in sorted(by_state)},
                     "classes_by_state": {st: {c: sum(1 for r in train if r["state"] == st and r[L3.TARGET] == c)
                                               for c in CLASSES} for st in sorted(by_state)},
                     "distinct_blocks": len({r["block_lgd"] for r in train}),
                     "distinct_districts": len({r[L3.GROUP] for r in train}),
                     "note": "Includes the 2025 rows that Level 4 used as its one-shot test, so this model "
                             "has no untouched test set. The Level 4 metrics below describe the same "
                             "configuration fitted without 2025, not this file."},
        "environment": {"python": platform.python_version(), "scikit_learn": sklearn.__version__,
                        "numpy": np.__version__, "scipy": scipy.__version__, "joblib": joblib.__version__,
                        "platform": platform.platform()},
        "level4_test_metrics": {
            "source": ["reports/level4_test2025.json", "reports/level4_results.md"],
            "source_sha256": {"reports/level4_test2025.json": sha(TEST2025),
                              "reports/level4_results.md": sha(RESULTS4)},
            "what": "One-shot 2025 test of the same configuration fitted on 2022-2023 rows whose labels were "
                    "available by 2024-03-31 (181 rows); scored once on 64 rows in Level 4.",
            "fit_rows": t4["fit_rows"], "test_rows": t4["test_rows"], "test_classes": t4["test_classes"],
            "test_by_state": t4["test_by_state"], "scores": copied},
        "level4_reproduction": {"rows": len(saved), "equal": same, "file": PRED4.relative_to(ROOT).as_posix(),
                                "sha256": sha(PRED4)},
        "forbidden_feature_check": {"prefixes": list(FORBIDDEN_PREFIXES), "violations": forbidden(preds)},
        "disclaimer": P.NOT_OFFICIAL,
        "git_head_at_training": git("rev-parse", "HEAD"),
    }
    (MODEL_DIR / "metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    # 3. Golden requests (git-ignored data): 10 Level 4 test rows with their Level 4 predictions, and
    #    10 training rows with the v1 model's output, for the regression tests.
    l4rows = pick([test[s["candidate_id"]] for s in saved], CHECK_N)
    l4pred = {s["candidate_id"]: s["model"] for s in saved}
    clf = P.Classifier(MODEL_DIR)
    v1rows = pick(train, CHECK_N)
    golden = {"generated": trained_at, "model_sha256": meta["model_sha256"],
              "level4": [{"candidate_id": r["candidate_id"], "request": request_for(r, preds),
                          "level4_prediction": l4pred[r["candidate_id"]]} for r in l4rows],
              "v1": [{"candidate_id": r["candidate_id"], "request": request_for(r, preds),
                      "response": clf.classify(request_for(r, preds))} for r in v1rows]}
    OUTDATA.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_text(json.dumps(golden, indent=1), encoding="utf-8")
    log(f"trained on {len(train)} rows; model {meta['model_bytes']} bytes sha256 {meta['model_sha256'][:12]}")
    return meta


def check_results_md(copied: dict) -> None:
    """The copied JSON metrics must equal the MANUAL_GE2 2025 table printed in level4_results.md."""
    text = RESULTS4.read_text(encoding="utf-8")
    sec = text.split("### MANUAL_GE2", 1)[1].split("### ", 1)[0] if "### MANUAL_GE2" in text else ""
    for m, v in copied.items():
        row = f"| {m} | {v['overall']['macro_f1']:.3f} | {v['overall']['balanced_accuracy']:.3f} |"
        if row not in sec:
            raise RuntimeError(f"level4_results.md MANUAL_GE2 2025 table has no row {row!r}")


# ----------------------------------------------------------------------------------------------- texts
def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def accuracy_from_predictions(path: Path, col: str) -> tuple[int, int]:
    with open(path, encoding="utf-8", newline="") as f:
        r = list(csv.DictReader(f))
    return sum(x[col] == x[L3.TARGET] for x in r), len(r)


def metrics_table(scores: dict, methods=("model", "persistence", "state_majority", "majority")) -> list[str]:
    out = ["| Method | Macro-F1 | Balanced acc. | Critical recall | Over-Exploited recall | "
           "Recall S / SC / C / OE |", "|---|---|---|---|---|---|"]
    for m in methods:
        o = scores[m]["overall"]
        rec = " / ".join(_f(o.get(f"recall|{c}"), 2) for c in CLASSES)
        out.append(f"| {m} | {_f(o['macro_f1'])} | {_f(o['balanced_accuracy'])} | {_f(o['critical_recall'], 2)} "
                   f"| {_f(o['over_exploited_recall'], 2)} | {rec} |")
    return out


def cmd_card() -> Path:
    meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    t, s4 = meta["training"], meta["level4_test_metrics"]
    sc = s4["scores"]
    states = sorted(set(sc["model"]["per_state"]))
    ex = check_explain_numbers()
    lines = [
        f"# Model card — AquaViz Model 3, `{meta['model_version']}`",
        "",
        "> **Not an official assessment.** " + meta["disclaimer"] + " Official categories come only from the "
        "CGWB/GEC Dynamic Ground Water Resources assessments.",
        "",
        "_Generated by `model3_classification/src/h12_level5_package.py card` from `metadata.json`. Do not edit "
        "by hand._",
        "",
        "## Purpose",
        "- Screen BLOCK assessment units for groundwater stress one assessment ahead (H12): estimate the official "
        "four-class GEC category (Safe, Semi-Critical, Critical, Over-Exploited) for 31 March of the target year "
        "T, from groundwater-level and rainfall data observed from 1 April T-2 to 31 March T-1.",
        "- Intended use: research and the AquaViz pilot dashboard, beside the last published official category. "
        "Not for regulation, permits or any decision that needs the official category.",
        "",
        "## Scope",
        f"- **States (pilot):** {', '.join(meta['scope']['states'])}. Any other state returns "
        "`ABSTAIN_OUT_OF_SCOPE`.",
        "- **Units:** BLOCK assessment units, on Bharat Maps BLOCK 2017 polygons. Using 2017 boundaries for "
        "2022–2025 labels is unverified (ADR-0017 §3).",
        f"- **Horizon:** H12. {meta['cutoff_rule']['prediction_cutoff']}; features "
        f"{meta['cutoff_rule']['feature_window']}.",
        f"- **Inputs:** the {len(meta['feature_names'])} features of dataset `{meta['dataset']['name']}` "
        f"(feature dictionary v1): {', '.join(f'`{k}`' for k in meta['feature_names'])}.",
        f"- **Minimum input:** {meta['minimum_input']['description']} Otherwise `ABSTAIN_INSUFFICIENT_DATA`.",
        "",
        "## Model",
        f"- Level 4 candidate `{meta['estimator']['level4_candidate']}`: {meta['estimator']['description']}",
        f"- Hyperparameters (from Level 4, not re-tuned): `{json.dumps(meta['estimator']['hyperparameters'])}`.",
        f"- Trained {t['timestamp']} on **{t['rows']} BLOCK-years** "
        f"({', '.join(f'{k}: {v}' for k, v in t['rows_by_year'].items())}), {t['distinct_blocks']} blocks in "
        f"{t['distinct_districts']} districts. Classes: "
        f"{', '.join(f'{c} {n}' for c, n in t['class_counts'].items())}.",
        f"- Labels: {meta['label_source']['authority']}, snapshot {meta['label_source']['snapshot']}.",
        f"- Dataset `{meta['dataset']['file']}` (SHA-256 `{meta['dataset']['sha256']}`), status "
        f"`{meta['dataset']['status']}`.",
        f"- Model file `{meta['model_file']}`, {meta['model_bytes']:,} bytes, SHA-256 `{meta['model_sha256']}`; "
        f"Python {meta['environment']['python']}, scikit-learn {meta['environment']['scikit_learn']}, NumPy "
        f"{meta['environment']['numpy']}.",
        "",
        "## Evaluation (Level 4 one-shot 2025 test)",
        f"- {s4['what']}",
        f"- **This file was then refitted on all {t['rows']} rows, including those 64 test rows. It has no "
        "untouched test set; the numbers below describe the Level 4 fit of the same configuration.**",
        f"- Test rows {s4['test_rows']}: " + ", ".join(f"{c} {n}" for c, n in s4["test_classes"].items()) +
        "; " + ", ".join(f"{k} {v}" for k, v in s4["test_by_state"].items()) + ".",
        "",
        *metrics_table(sc),
        "",
        "Persistence = the last published official category (publication-gated). Source: "
        "`reports/level4_test2025.json` (printed in `reports/level4_results.md`).",
        "",
        "Per state (macro-F1 / balanced accuracy):",
        "",
        "| Method | " + " | ".join(states) + " |",
        "|---|" + "---|" * len(states),
        *[f"| {m} | " + " | ".join(f"{_f(sc[m]['per_state'][st]['macro_f1'])} / "
                                   f"{_f(sc[m]['per_state'][st]['balanced_accuracy'])}" for st in states) + " |"
          for m in ("model", "persistence", "state_majority", "majority")],
        "",
        "## Limitations",
        f"- **Persistence is much better.** On 2025, repeating the last published category scored macro-F1 "
        f"{_f(sc['persistence']['overall']['macro_f1'])} against the model's "
        f"{_f(sc['model']['overall']['macro_f1'])}. Show the model beside the published category, never instead "
        "of it.",
        f"- **Critical is weak.** The model found {hits(sc['model'], 'Critical')} of "
        f"{s4['test_classes'].get('Critical', 0)} Critical test blocks (recall "
        f"{_f(sc['model']['overall']['critical_recall'], 2)}), and Semi-Critical recall was "
        f"{_f(sc['model']['overall']['recall|Semi-Critical'], 2)}. In Level 4 development CV it caught "
        f"{dev_hits()} of {dev_critical()} Critical rows.",
        "- **Per class:** the training data hold " + ", ".join(f"{c} {n}" for c, n in t["class_counts"].items())
        + " rows. Critical and Semi-Critical estimates rest on few examples.",
        "- **Per state:** " + "; ".join(
            f"{st} — {t['rows_by_state'][st]} rows (" + ", ".join(f"{c} {n}" for c, n in
                                                                   t['classes_by_state'][st].items() if n) + ")"
            for st in sorted(t["rows_by_state"])) + ". " + "; ".join(
            f"{c} rows occur only in {', '.join(sts)}" for c, sts in
            ((c, [st for st in sorted(t["classes_by_state"]) if t["classes_by_state"][st][c]]) for c in CLASSES)
            if len(sts) < len(t["classes_by_state"])) + ". States without training rows in some year: " + (
            "; ".join(f"{st} (none in {', '.join(map(str, ys))})" for st, ys in
                      ((st, [y for y in t["target_years"] if not t["rows_by_state_year"][st].get(str(y))])
                       for st in sorted(t["rows_by_state_year"])) if ys) or "none") +
        ". The API warns when a class was never seen in the requested state.",
        "- **State confounding.** In Level 4, the features alone predicted the state with balanced accuracy "
        f"{ex['state_from_features_balanced_accuracy']:.3f} on this dataset, the model agreed with the "
        f"state-majority rule on {100 * ex['agreement_with_state_majority_oof']:.1f} % of development rows, and its "
        "most important feature was the Manual station count (`gwl_manual_n_stations`) — monitoring density, "
        "not hydrology. Much of what it learned is \"which state is this\".",
        "- **Coverage.** Only BLOCK-years with Manual groundwater stations (≥ 2 same-cycle readings) or "
        "Telemetric stations, plus ≥ 1 rainfall station at ≥ 90 % observed days, were in training "
        f"({t['rows']} of the 2,614 label/geography-eligible candidate BLOCK-years, ADR-0017 §1.3).",
        "- **Not verified upstream.** The Step 4 feature table is "
        f"`{meta['dataset']['status']}`; ADR-0017's rainfall threshold is provisional.",
        "- **No nationwide claim.** Nothing here supports use outside the three pilot states.",
        "",
        "## Output",
        "`model3_classification/src/predict.py` returns `status` (`OK`, `ABSTAIN_INSUFFICIENT_DATA`, "
        "`ABSTAIN_OUT_OF_SCOPE`), `geography`, `prediction`, `probabilities` (four classes), `label_basis`, "
        "`data_period`, `data_quality` {`coverage`, `warnings`}, `model_version` and a disclaimer. The API is "
        "`model3_classification/api/app.py` (`POST /classify`, `GET /health`).",
        "",
    ]
    path = MODEL_DIR / "MODEL_CARD.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def cmd_report() -> tuple[Path, Path]:
    meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))
    t4 = json.loads(TEST2025.read_text(encoding="utf-8"))
    hashes = {p: sha(ROOT / p) for p in ("reports/level4_selection.json", "reports/level4_test2025.json",
                                         "models/model3_h12_v1/metadata.json")}
    out = ["# AquaViz Model 3 — final model report (Level 5)", "",
           "> Not an official assessment. " + meta["disclaimer"], "",
           "_Generated by `model3_classification/src/h12_level5_package.py report`. Every number in the tables is "
           "read from the files named under each table; none is typed by hand._", "",
           "## 1. What is packaged",
           f"- `models/model3_h12_v1/` — `{meta['model_version']}`: `{meta['estimator']['level4_candidate']}` on "
           f"dataset `{meta['dataset']['name']}`, trained {meta['training']['timestamp']} on "
           f"{meta['training']['rows']} BLOCK-years (2022–2025, {', '.join(meta['scope']['states'])}).",
           "- Model choice: unchanged from Level 4. Level 4 selected one model per dataset (GWL_ONLY: none; "
           "PRIMARY: `" + sel["datasets"]["PRIMARY"]["chosen"] + "`; MANUAL_GE2: `"
           + sel["datasets"]["MANUAL_GE2"]["chosen"] + "`). The operator chose MANUAL_GE2 for packaging on "
           "2026-12-11, after the 2025 results were known — a post-hoc choice between datasets.",
           f"- Level 4 configuration reproduced: {meta['level4_reproduction']['equal']} of "
           f"{meta['level4_reproduction']['rows']} saved 2025 predictions are identical when refitted.", "",
           "## 2. Development (Level 4 nested CV, 2022–2024, district-grouped, 5 outer folds)", "",
           "| Dataset | Chosen | Mean outer macro-F1 | Mean outer balanced acc. | Pooled Critical hits | "
           "Persistence (= majority) macro-F1 |", "|---|---|---|---|---|---|"]
    for name, d in sel["datasets"].items():
        c = next((x for x in d["candidates"] if x["candidate"] == d["chosen"]), None)
        out.append(f"| {name} | `{d['chosen'].replace('|', chr(92) + '|')}` | {_f(c and c['mean_outer_macro_f1'], 4)} | "
                   f"{_f(c and c['mean_outer_balanced_accuracy'], 4)} | "
                   f"{c['pooled_critical_true_positives'] if c else '—'} | "
                   f"{_f(d['persistence_mean_outer_macro_f1'], 4)} |")
    out += ["", "Source: `reports/level4_selection.json`.", "",
            "## 3. One-shot 2025 test (Level 4; scored once)", ""]
    for name, d in t4["datasets"].items():
        methods = [m for m in ("model", "persistence", "state_majority", "majority") if m in d["scores"]]
        out += [f"### {name} — fit {d['fit_rows']} rows, test {d['test_rows']} rows "
                f"(model: `{d['model']['chosen']}`)", "", *metrics_table(d["scores"], methods), ""]
        p = L4.OUTDATA / f"test2025_predictions_{name.lower()}.csv"
        if p.is_file():
            acc = {m: accuracy_from_predictions(p, m) for m in methods}
            out += ["Plain accuracy (computed from the saved Level 4 predictions; misleading with these class "
                    "imbalances): " + "; ".join(f"{m} {a}/{n} = {a / n:.3f}" for m, (a, n) in acc.items()) + ".", ""]
    out += ["Source: `reports/level4_test2025.json`; plain accuracy from "
            "`data/processed/h12_level4/test2025_predictions_*.csv`.", ""]
    l3csv = ROOT / "reports" / "level3_metrics.csv"
    if l3csv.is_file():
        with open(l3csv, encoding="utf-8", newline="") as f:
            mrows = [r for r in csv.DictReader(f) if r["scope"] == "overall"]
        val = {(r["dataset"], r["model"], r["metric"]): (float(r["mean"]) if r["mean"] else None) for r in mrows}
        out += ["## 4. Level 3 (development CV 2022–2024, mean of 5 district-grouped folds)", "",
                "| Dataset | Method | Macro-F1 | Balanced acc. | Critical recall |", "|---|---|---|---|---|"]
        for ds in L3.DATASETS:
            for m in (*L3.BASELINES, *L3.MODELS):
                if (ds, m, "macro_f1") in val:
                    out.append(f"| {ds} | {m} | {_f(val[(ds, m, 'macro_f1')], 4)} | "
                               f"{_f(val[(ds, m, 'balanced_accuracy')], 4)} | "
                               f"{_f(val.get((ds, m, 'critical_recall')), 3)} |")
        out += ["", "Source: `reports/level3_metrics.csv`.", ""]
    out += ["## 5. Conclusion",
            "- The packaged model beats the majority and state-majority baselines on its 2025 test (macro-F1 "
            f"{_f(meta['level4_test_metrics']['scores']['model']['overall']['macro_f1'])} vs "
            f"{_f(meta['level4_test_metrics']['scores']['state_majority']['overall']['macro_f1'])}) but is far "
            "below persistence "
            f"({_f(meta['level4_test_metrics']['scores']['persistence']['overall']['macro_f1'])}).",
            "- In development it did not beat state-majority, and its features partly encode the state.",
            "- It is a pilot screening aid to display beside the last official category, with its warnings. "
            "It is not evidence of skill beyond persistence and not an official assessment.",
            "- The deployed file includes the 2025 rows, so it has no untouched test set. A fair next evaluation "
            "needs the next official assessment (target year 2026 or later).", "",
            "## Sources (SHA-256)", "", *[f"- `{p}` `{h}`" for p, h in hashes.items()], ""]
    rep = ROOT / "reports" / "FINAL_MODEL_REPORT.md"
    rep.write_text("\n".join(out), encoding="utf-8")

    sc = meta["level4_test_metrics"]["scores"]
    ex = check_explain_numbers()
    acc = {m: accuracy_from_predictions(PRED4, m) for m in ("model", "persistence", "state_majority", "majority")}
    m3 = next(x for x in sel["datasets"][DATASET]["candidates"] if x["candidate"] == sel["datasets"][DATASET]["chosen"])
    T = "reports/level4_test2025.json"
    M = "models/model3_h12_v1/metadata.json"
    S = "reports/level4_selection.json"
    A = PRED4.relative_to(ROOT).as_posix()
    rows = [
        ("Pilot states", ", ".join(meta["scope"]["states"]), M, "scope.states"),
        ("Training BLOCK-years (deployed model)", meta["training"]["rows"], M, "training.rows"),
        ("Distinct blocks / districts", f"{meta['training']['distinct_blocks']} / "
                                        f"{meta['training']['distinct_districts']}", M, "training.distinct_*"),
        ("Training classes S / SC / C / OE", " / ".join(str(meta["training"]["class_counts"][c]) for c in CLASSES),
         M, "training.class_counts"),
        ("Input features", len(meta["feature_names"]), M, "feature_names"),
        ("Dev CV macro-F1 (chosen model, mean of 5 outer folds)", _f(m3["mean_outer_macro_f1"], 4), S,
         "datasets.MANUAL_GE2.candidates[chosen].mean_outer_macro_f1"),
        ("Dev CV pooled Critical hits", f"{m3['pooled_critical_true_positives']} of {dev_critical()}", S,
         "...pooled_critical_true_positives; Critical dev rows counted from the 2022-2024 MANUAL_GE2 table"),
        ("2025 test rows", meta["level4_test_metrics"]["test_rows"], T, "datasets.MANUAL_GE2.test_rows"),
        *[(f"2025 macro-F1 — {m}", _f(sc[m]["overall"]["macro_f1"], 4), T,
           f"datasets.MANUAL_GE2.scores.{m}.overall.macro_f1")
          for m in ("model", "persistence", "state_majority", "majority")],
        *[(f"2025 balanced accuracy — {m}", _f(sc[m]["overall"]["balanced_accuracy"], 4), T,
           f"datasets.MANUAL_GE2.scores.{m}.overall.balanced_accuracy") for m in ("model", "persistence")],
        ("2025 Critical recall — model", _f(sc["model"]["overall"]["critical_recall"], 2)
         + f" ({hits(sc['model'], 'Critical')} of {sum(sc['model']['confusion'][2])})", T,
         "...scores.model.overall.critical_recall"),
        ("2025 Critical recall — persistence", _f(sc["persistence"]["overall"]["critical_recall"], 2)
         + f" ({hits(sc['persistence'], 'Critical')} of {sum(sc['persistence']['confusion'][2])})",
         T, "...scores.persistence.overall.critical_recall"),
        *[(f"2025 plain accuracy — {m}", f"{a}/{n} = {a / n:.3f}", A, f"column '{m}' vs official_category")
          for m, (a, n) in acc.items()],
        ("State predictable from features (balanced acc.)", f"{ex['state_from_features_balanced_accuracy']:.3f}",
         "logs/level4/explain.json", "MANUAL_GE2.state_proxy.state_from_features_balanced_accuracy"),
        ("Model agreement with state-majority (dev)", f"{100 * ex['agreement_with_state_majority_oof']:.1f} %",
         "logs/level4/explain.json", "MANUAL_GE2.state_proxy.agreement_with_state_majority_oof"),
        ("Model file size", f"{meta['model_bytes']:,} bytes", M, "model_bytes"),
    ]
    sl = ["# Numbers for the SIH slides — AquaViz Model 3", "",
          "_Generated by `h12_level5_package.py report`. Each number is read from the source file at generation "
          "time; copy them exactly, do not round up._", "",
          "Say on the slide: **screening estimate, not an official assessment; persistence (last published "
          "category) is more accurate.**", "",
          "| Slide number | Value | Source file | Field |", "|---|---|---|---|",
          *[f"| {a} | {b} | `{c}` | `{d}` |" for a, b, c, d in rows], ""]
    sl_path = ROOT / "reports" / "sih_slide_numbers.md"
    sl_path.write_text("\n".join(sl), encoding="utf-8")
    return rep, sl_path


def check_explain_numbers() -> dict:
    """State-proxy numbers for MANUAL_GE2 from logs/level4/explain.json; they must equal those the model card
    quotes from the Level 4 conclusion (0.745 and 82.2 %)."""
    e = json.loads((L4.LOGS / "explain.json").read_text(encoding="utf-8"))[DATASET]["state_proxy"]
    if (f"{e['state_from_features_balanced_accuracy']:.3f}", f"{100 * e['agreement_with_state_majority_oof']:.1f}") \
            != ("0.745", "82.2"):
        raise RuntimeError(f"explain.json state proxy differs from the numbers quoted in the model card: {e}")
    return e


def hits(score: dict, cls: str) -> int:
    i = CLASSES.index(cls)
    return int(score["confusion"][i][i])


def dev_hits() -> int:
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))["datasets"][DATASET]
    return int(next(c for c in sel["candidates"] if c["candidate"] == sel["chosen"])["pooled_critical_true_positives"])


def dev_critical() -> int:
    """Official Critical rows in the MANUAL_GE2 development data (2022-2024; Level 3 loader, 2025 skipped)."""
    rows, _ = L3.load_dataset(DATASET)
    return sum(1 for r in rows if r[L3.TARGET] == "Critical")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("train", "card", "report"))
    a = ap.parse_args(argv)
    if a.command == "train":
        cmd_train()
    elif a.command == "card":
        print(cmd_card())
    else:
        print(*cmd_report())
    return 0


if __name__ == "__main__":
    sys.exit(main())
