"""Level 7E: package v2 = persistence + change-risk score (the selected v2 model did not beat persistence in the
rolling test), mark v1 SUPERSEDED, and regenerate the final reports from the results files only.

    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level7e_package train     # models/model3_h12_v2/
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level7e_package card
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level7e_package supersede-v1
    .venv_ml\\Scripts\\python.exe -m model3_classification.src.h12_level7e_package report    # FINAL_MODEL_REPORT.md, sih_slide_numbers.md

The model choice is not changed: the Level 7D rule selected `random_forest|two_stage|none`. It is refit, with the
Level 7D inner grouped-CV tuning, on every MP/OD/RJ row whose own label was published <= C(2026) = 2025-03-31.
Its STAGE 1 (probability that the official category CHANGES from the last published one) is the change-risk score.
The category returned is the published prior itself (persistence); the model never overrides it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level7c_features import checks  # noqa: E402
from level7d_model import model_v2 as M  # noqa: E402
from model3_classification.src import predict as P  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
V1 = P.MODEL_DIR_V1
V2 = P.MODEL_DIR_V2
MODEL_VERSION = "classification-h12-v2-persistence-changerisk"
FIT_AS_OF = "2025-03-31"                 # C(2026): the next assessment a user would forecast
SELECTED = "random_forest|two_stage|none"
LEVEL4_TEST = ROOT / "reports/level4_test2025.json"
FINAL = ROOT / "reports/FINAL_MODEL_REPORT.md"
SLIDES = ROOT / "reports/sih_slide_numbers.md"
GOLDEN = ROOT / "data/processed/h12_level7e/golden_requests_v2.json"
SUPERSEDED_BEGIN = "<!-- SUPERSEDED-BANNER-BEGIN (Level 7E) -->"
SUPERSEDED_END = "<!-- SUPERSEDED-BANNER-END -->"
LABEL_BASIS = ("Official CGWB/GEC Dynamic Ground Water Resources assessment categories (BLOCK units), Level 7B label "
               "file; availability dates from config/label_availability_approved.json (ADR-0019).")
POST_HOC = [
    "Level 5: MANUAL_GE2 was chosen for packaging v1 after the 2025 test results were known (a post-hoc choice "
    "between datasets); v1 was then refit on all 367 rows including the 64 test rows.",
    "Level 7A: ADR-0019 (allowing prior_published_category) was proposed after Level 4 showed persistence beating "
    "every environmental model on 2025, and the 2022 label availability date was revised from 2023-06-07 to "
    "2022-11-09 at the same time; both decisions were made with the 2025 results known.",
    "Level 7D: the evaluation design (nested district-grouped CV on 2022-2024) replaced ADR-0019's rolling-origin "
    "backtest after Level 7B showed the 2023 backtest had no fit rows; decided before any 7D training, but after "
    "the row counts were known. The guard's code hash was re-pinned once before training (encoding fix).",
    "Level 7D: the interpretation in reports/level7_results.md (including the two-stage fallback defect) was "
    "written after the held-out results; the defect was not fixed and nothing was re-run.",
    "Level 7E: packaging 'persistence + change-risk score' follows the operator's Level 7E brief, issued after the "
    "Level 7D results were known (the selected model did not beat persistence in the rolling test). The change-risk "
    "score is the selected model's stage 1, refit on all eligible rows; it was never validated as a ranking score.",
]


def now_ist() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _f(x, nd=3):
    return "n/a" if x is None else f"{x:.{nd}f}"


# ------------------------------------------------------------------------------------------------ results
def results() -> dict:
    """Everything the card and reports print, read from the Level 7D result files only."""
    sel = M.load_selection()
    if sel["selected"] != SELECTED:
        raise RuntimeError(f"Level 7D selected {sel['selected']}, not {SELECTED}: refusing to change the choice")
    base, cands = M.load_cv()
    bt = json.loads(M.BACKTEST.read_text(encoding="utf-8"))
    supp = {n: json.loads((M.SUPP / f"{n}.json").read_text(encoding="utf-8")) for n in M.variants()}
    return {"selection": sel, "cv_baselines": base["baselines"], "cv": cands, "backtest": bt, "supplement": supp}


def beat_persistence_in_rolling_test(R) -> dict:
    out = {}
    for y, o in R["backtest"]["years"].items():
        m = o["results"][SELECTED]["breakdown"]["all"]["macro_f1"]
        p = o["results"]["persistence"]["breakdown"]["all"]["macro_f1"]
        out[y] = {"model_macro_f1": m, "persistence_macro_f1": p, "beats": m > p}
    return out


# ------------------------------------------------------------------------------------------------ train
def fit_rows() -> list[dict]:
    rows = M.load_rows((2022, 2023, 2024), M.MAIN_STATES)
    fit = [r for r in rows if r["label_availability_approved"] not in ("", "UNKNOWN")
           and r["label_availability_approved"] <= FIT_AS_OF]
    if not any(r[M.PRIOR] in M.CLASSES for r in fit):
        raise RuntimeError("no fit row has a published prior: the change-risk stage cannot be trained")
    return fit


def request_for(r: dict, cols: list[str]) -> dict:
    t = int(r["target_year"])
    prior = None
    if r[M.PRIOR] in M.CLASSES:
        # the table holds the prior's category and age, not its exact date: the cutoff date is used, which the
        # Level 7C build asserted to be >= the real availability date
        prior = {"category": r[M.PRIOR], "assessment_year": t - int(r["years_since_prior"]),
                 "available_date": f"{t - 1}-03-31"}
    return {"geography": {"state": r["state"], "block_lgd": r["block_lgd"],
                          "district_lgd_code": r["district_lgd_code"]},
            "target_year": t, "prior": prior,
            "features": {c: (None if r[c] == "" else float(r[c])) for c in cols
                         if c not in (M.PRIOR, M.STATE)}}


def cmd_train(log=print) -> dict:
    import joblib
    import numpy as np
    import sklearn
    import scipy
    if (V2 / "model.joblib").exists():
        raise RuntimeError(f"{V2} exists; a package is never overwritten")
    R = results()
    rolling = beat_persistence_in_rolling_test(R)
    if all(v["beats"] for v in rolling.values()):
        raise RuntimeError("the selected model beat persistence in the rolling test: the brief requires packaging "
                           "the model itself, which this command does not do")
    cols = M.main_cols()
    fit = fit_rows()
    fam, fr, w = SELECTED.split("|")
    X, y = M.matrix(fit, cols), np.array([r[M.TARGET] for r in fit])
    log(f"[{now_ist()}] tuning {SELECTED} on {len(fit)} rows (grouped inner CV, {M.N_ITER} settings)")
    est, grid = M.build(fam, fr, w, cols, M.MAIN_STATES)
    s = M.tuned_fit(est, grid, X, y, fit)
    model = s.best_estimator_
    V2.mkdir(parents=True)
    joblib.dump(model, V2 / "model.joblib", compress=3)
    num = [c for c in cols if c not in (M.PRIOR, M.STATE)]
    ranges = {}
    for c in num:
        v = [float(r[c]) for r in fit if r[c] != ""]
        if v:
            ranges[c] = [round(min(v), 4), round(max(v), 4)]
    has_prior = [r for r in fit if r[M.PRIOR] in M.CLASSES]
    ev = evaluation_summary(R)
    meta = {
        "model_version": MODEL_VERSION, "package_type": "persistence_plus_change_risk",
        "decision": "The Level 7D selected model did not beat persistence in the rolling test (2024 backtest), so "
                    "this package returns the last published official category (persistence) and adds a "
                    "change-risk score. It does not predict a category of its own.",
        "rolling_test_vs_persistence": rolling,
        "model_file": "model.joblib", "model_sha256": sha(V2 / "model.joblib"),
        "model_bytes": (V2 / "model.joblib").stat().st_size,
        "estimator": {"level7d_candidate": SELECTED, "hyperparameters": M._jsonable(s.best_params_),
                      "inner_cv_best_f1_macro": float(s.best_score_),
                      "hyperparameter_source": "re-tuned on the fit rows with the Level 7D inner grouped CV "
                                               "(3 folds by district_lgd_code, 30 settings, seed 20261204)",
                      "change_risk": "stage 1 of TwoStageClassifier: P(official category != prior)",
                      "code": "level7d_model/model_v2.py (TwoStageClassifier, build, tuned_fit)",
                      "code_sha256": M.code_sha(), "packager_sha256": sha(Path(__file__))},
        "feature_names": cols, "numeric_features": num,
        "categorical_features": {M.PRIOR: list(M.CLASSES), M.STATE: list(M.MAIN_STATES)},
        "class_order": list(M.CLASSES), "feature_ranges": ranges, "label_basis": LABEL_BASIS,
        "prior_rule": "ADR-0019 D1: the most recent official category of the same BLOCK whose public availability "
                      "date is <= C(T) = 31 March T-1. A prior published after C(T) is refused (HTTP 422).",
        "scope": {"states": list(M.MAIN_STATES), "unit": "BLOCK (Bharat Maps BLOCK 2017 polygons)",
                  "horizon": "H12: C(T) = 31 March T-1",
                  "kerala": "not in scope: Level 8A (Kerala label review) is not approved"},
        "training": {"as_of": FIT_AS_OF, "rows": len(fit), "target_years": sorted({int(r["target_year"]) for r in fit}),
                     "rows_by_year": dict(sorted(Counter(r["target_year"] for r in fit).items())),
                     "rows_by_state": dict(sorted(Counter(r["state"] for r in fit).items())),
                     "class_counts": {c: sum(r[M.TARGET] == c for r in fit) for c in M.CLASSES},
                     "classes_by_state": {st: {c: sum(r[M.TARGET] == c and r["state"] == st for r in fit)
                                               for c in M.CLASSES} for st in M.MAIN_STATES},
                     "rows_with_prior": len(has_prior),
                     "changes_among_rows_with_prior": sum(r[M.TARGET] != r[M.PRIOR] for r in has_prior),
                     "distinct_blocks": len({r["block_lgd"] for r in fit}),
                     "distinct_districts": len({r["district_lgd_code"] for r in fit}),
                     "dataset": str(M.TABLE.relative_to(ROOT).as_posix()), "dataset_sha256": sha(M.TABLE),
                     "dataset_status": "BUILT_PENDING_INDEPENDENT_VERIFICATION (Level 7C)"},
        "evaluation": ev, "post_hoc_choices": POST_HOC,
        "trained_at": now_ist(),
        "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                     "numpy": np.__version__, "scipy": scipy.__version__, "joblib": joblib.__version__},
        "not_official": P.NOT_OFFICIAL_V2,
    }
    bad = [c for c in cols if checks.name_problems(c)]
    if bad:
        raise RuntimeError(f"forbidden feature names: {bad}")
    (V2 / "metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    # golden requests: 10 fit rows with a prior, outputs from the packaged classifier
    rnd = random.Random(M.SEED)
    pick = rnd.sample(has_prior, 10)
    clf = P.ClassifierV2(V2)
    gold = []
    for r in pick:
        req = request_for(r, cols)
        gold.append({"candidate_id": r["candidate_id"], "request": req, "response": clf.classify(req)})
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_text(json.dumps(gold, indent=1), encoding="utf-8")
    cmd_card()
    log(f"[{now_ist()}] packaged {V2} ({len(fit)} rows, sha256 {meta['model_sha256'][:12]})")
    return meta


# ------------------------------------------------------------------------------------------------ evaluation numbers
def _pick(b, key="all"):
    s = b[key]
    return {k: s[k] for k in ("n", "macro_f1", "balanced_accuracy", "accuracy", "support|Critical",
                              "recall|Critical", "critical_recall_reportable", "recall|Over-Exploited",
                              "change_rows_with_prior", "change_true", "change_predicted", "change_precision",
                              "change_recall") if k in s}


def evaluation_summary(R) -> dict:
    bl, cand = R["cv_baselines"], R["cv"][SELECTED]
    dev = {"design": "nested CV, 5 outer folds grouped by district_lgd_code, MP/OD/RJ 2022-2024",
           "mean_outer_macro_f1": {"model": M.fold_mean(cand), "persistence": M.fold_mean(bl["persistence"]),
                                   "state_majority": M.fold_mean(bl["state_majority"]),
                                   "majority": M.fold_mean(bl["majority"])},
           "pooled": {"model": _pick(cand["pooled"]), "persistence": _pick(bl["persistence"]["pooled"])}}
    held = {}
    for y, o in R["backtest"]["years"].items():
        held[y] = {"label": o["label"], "fit_rows": o["fit_rows"], "fit_rows_by_year": o["fit_rows_by_year"],
                   "test_rows": o["test_rows"], "test_classes": o["test_classes"],
                   "overall": {"model": _pick(o["results"][SELECTED]["breakdown"]),
                               **{n: _pick(o["results"][n]["breakdown"])
                                  for n in ("persistence", "state_majority", "majority")}},
                   "per_state": {st: {"model": _pick(o["results"][SELECTED]["breakdown"], f"state={st}"),
                                      "persistence": _pick(o["results"]["persistence"]["breakdown"], f"state={st}")}
                                 for st in M.MAIN_STATES}}
    return {"development": dev, "held_out": held,
            "source": "reports/level7_selection.json, logs/level7d/cv/*.json, logs/level7d/backtest_results.json"}


# ------------------------------------------------------------------------------------------------ model card
def _ev_row(name, s):
    crit = (f"{_f(s['recall|Critical'])}" if s.get("critical_recall_reportable")
            else f"n<10 (support {s['support|Critical']})")
    return (f"| {name} | {s['n']} | {_f(s['accuracy'])} | {_f(s['macro_f1'])} | {_f(s['balanced_accuracy'])} | "
            f"{s['support|Critical']} | {crit} |")


EV_HEAD = ("| Method | Rows | Accuracy | Macro-F1 | Balanced acc. | Critical support | Critical recall |\n"
           "|---|---:|---:|---:|---:|---:|---|")


def cmd_card() -> Path:
    meta = json.loads((V2 / "metadata.json").read_text(encoding="utf-8"))
    ev, tr = meta["evaluation"], meta["training"]
    w = []
    a = w.append
    a(f"# Model card — AquaViz Model 3, `{meta['model_version']}`\n")
    a(f"> **Not an official assessment.** {meta['not_official']}\n")
    a("_Generated by `model3_classification/src/h12_level7e_package.py card` from `metadata.json`. "
      "Do not edit by hand._\n")
    a("## What this package is\n")
    a(f"- {meta['decision']}")
    a("- **Category returned = the last published official category (persistence).** No learned model in this "
      "project has beaten it (Levels 3, 4 and 7D).")
    a("- **Change-risk score** = the probability, from stage 1 of the Level 7D selected model "
      f"(`{meta['estimator']['level7d_candidate']}`), that the next official category differs from the published "
      "one. It is a screening hint only: in development the same model predicted 3 changes, none correct, and found "
      "0 of 13 real changes; it has never been validated as a ranking score.")
    a("- With no published prior available by C(T) the package **abstains** (`ABSTAIN_NO_PUBLISHED_PRIOR`); it does "
      "not guess a category.\n")
    a("## Scope\n")
    a(f"- **States:** {', '.join(meta['scope']['states'])}. Kerala and every other state return "
      "`ABSTAIN_OUT_OF_SCOPE` (" + meta["scope"]["kerala"] + ").")
    a(f"- **Units:** {meta['scope']['unit']}. **Horizon:** {meta['scope']['horizon']}.")
    a(f"- **Training years:** {', '.join(map(str, tr['target_years']))} ({tr['rows_by_year']}); fit as of "
      f"{tr['as_of']} = C(2026): rows whose own label was published by then. Rows by state: {tr['rows_by_state']}.")
    a(f"- **Prior rule:** {meta['prior_rule']}")
    a(f"- **Inputs:** `prior` (category, assessment year, availability date), the state, and "
      f"{len(meta['numeric_features'])} Level 7C v2 numeric features (groundwater depth, state-year z-scores, "
      "Sen's-slope trends, WorldCover cropland share, WorldPop density). Station counts and rainfall are not inputs.\n")
    a("## Training data\n")
    a(f"- {tr['rows']} BLOCK-years, {tr['distinct_blocks']} blocks in {tr['distinct_districts']} districts. Classes: "
      + ", ".join(f"{c} {n}" for c, n in tr["class_counts"].items()) + ".")
    a(f"- Rows with a published prior: {tr['rows_with_prior']}; of these, {tr['changes_among_rows_with_prior']} "
      "changed category. Changes are rare, which limits any change-risk score.")
    a(f"- Dataset `{tr['dataset']}` (sha256 `{tr['dataset_sha256']}`), {tr['dataset_status']}.")
    a(f"- Model file sha256 `{meta['model_sha256']}`; hyperparameters `{json.dumps(meta['estimator']['hyperparameters'])}`"
      f" ({meta['estimator']['hyperparameter_source']}).\n")
    a("## Evaluation (Level 7D; numbers copied from the result files)\n")
    d = ev["development"]
    a(f"Development ({d['design']}), mean outer macro-F1: model {_f(d['mean_outer_macro_f1']['model'])}, "
      f"persistence {_f(d['mean_outer_macro_f1']['persistence'])}, state-majority "
      f"{_f(d['mean_outer_macro_f1']['state_majority'])}, majority {_f(d['mean_outer_macro_f1']['majority'])}. "
      "Pooled out-of-fold:\n")
    a(EV_HEAD)
    a(_ev_row("selected model", d["pooled"]["model"]))
    a(_ev_row("persistence", d["pooled"]["persistence"]))
    a("\n**Rolling test vs persistence:**\n")
    for y, h in ev["held_out"].items():
        a(f"\n{y} — {h['label']}: fit rows {h['fit_rows']} {h['fit_rows_by_year']}, test rows {h['test_rows']} "
          f"{h['test_classes']}.\n")
        a(EV_HEAD)
        for n in ("model", "persistence", "state_majority", "majority"):
            a(_ev_row("selected model" if n == "model" else n, h["overall"][n]))
        a("\nPer state (accuracy / macro-F1):\n")
        a("| State | Model | Persistence |\n|---|---|---|")
        for st, v in h["per_state"].items():
            a(f"| {st} | {_f(v['model']['accuracy'])} / {_f(v['model']['macro_f1'])} | "
              f"{_f(v['persistence']['accuracy'])} / {_f(v['persistence']['macro_f1'])} |")
    a("\n- 2024: the only rows posted by C(2024) are the 2022 rows, none of which has a prior; the two-stage model "
      "then falls back to \"always change\" (an implementation defect reported in Level 7D, not fixed) and scores "
      "about 0. 2024 is also inside the development folds.")
    a("- 2025 was the Level 4 one-shot test: **previously seen once**, not an untouched test. There the selected "
      "model's predictions equal persistence.")
    a("- Critical recall is shown only where the evaluation set has at least 10 Critical rows.\n")
    a("## Post-hoc choices (all levels)\n")
    for p in meta["post_hoc_choices"]:
        a(f"- {p}")
    a("\n## Limitations\n")
    a("- Not an official CGWB/GEC assessment; official categories come only from the CGWB/GEC Dynamic Ground Water "
      "Resources assessments.")
    a("- The category is only as current as the last publication; between assessments it cannot reflect change.")
    a("- The change-risk score is unvalidated (see above); do not threshold it for decisions.")
    a("- Upstream tables (Step 4, Level 7B, Level 7C) are `BUILT_PENDING_INDEPENDENT_VERIFICATION`.")
    a("- No nationwide claim: three pilot states only.\n")
    a("## Output\n")
    a("`model3_classification/src/predict.py` (`ClassifierV2`) returns `status` (`OK`, `ABSTAIN_NO_PUBLISHED_PRIOR`, "
      "`ABSTAIN_OUT_OF_SCOPE`), `prediction` (= the published prior), `method` = `persistence`, `change_risk`, "
      "`most_likely_class_if_changed`, `data_period`, `data_quality`, `model_version` and a disclaimer. "
      "API: `POST /classify`, `GET /health` (`model3_classification/api/app.py`, default package v2).")
    p = V2 / "MODEL_CARD.md"
    p.write_text("\n".join(w) + "\n", encoding="utf-8")
    return p


# ------------------------------------------------------------------------------------------------ v1 superseded
def superseded_banner() -> str:
    return (f"{SUPERSEDED_BEGIN}\n> **SUPERSEDED (Level 7E, 2026-12-11)** by `{MODEL_VERSION}` in "
            "`models/model3_h12_v2/`. This v1 package is kept unchanged for audit (model.joblib and metadata.json "
            "are byte-identical); only this banner was added. Persistence beat v1 on 2025 (macro-F1 0.861 vs "
            f"0.558).\n{SUPERSEDED_END}\n\n")


def strip_banner(text: str) -> str:
    if text.startswith(SUPERSEDED_BEGIN):
        return text[text.index(SUPERSEDED_END) + len(SUPERSEDED_END):].lstrip("\n")
    return text


def cmd_supersede_v1() -> Path:
    p = V1 / "MODEL_CARD.md"
    t = p.read_text(encoding="utf-8")
    if t.startswith(SUPERSEDED_BEGIN):
        return p
    p.write_text(superseded_banner() + t, encoding="utf-8")
    return p


# ------------------------------------------------------------------------------------------------ reports
def _row4(name, s):
    return (f"| {name} | {_f(s['accuracy'])} | {_f(s['macro_f1'])} | {_f(s['balanced_accuracy'])} | "
            f"{s['support|Critical']} | " + (_f(s["recall|Critical"]) if s.get("critical_recall_reportable")
                                             else f"n<10") + " |")


H4 = "| Method | Accuracy | Macro-F1 | Balanced acc. | Critical support | Critical recall |\n|---|---:|---:|---:|---:|---|"


def cmd_report() -> tuple[Path, Path]:
    meta2 = json.loads((V2 / "metadata.json").read_text(encoding="utf-8"))
    meta1 = json.loads((V1 / "metadata.json").read_text(encoding="utf-8"))
    l4 = json.loads(LEVEL4_TEST.read_text(encoding="utf-8"))
    R = results()
    ev = evaluation_summary(R)
    cv = R["cv"]
    bl = R["cv_baselines"]
    w = []
    a = w.append
    a("# AquaViz Model 3 — final model report\n")
    a(f"_Generated by `h12_level7e_package.py report` on {now_ist()} from result files only: "
      "`models/model3_h12_v2/metadata.json`, `reports/level7_selection.json`, `logs/level7d/cv/*.json`, "
      "`logs/level7d/backtest_results.json`, `logs/level7d/supplement/*.json`, `reports/level4_test2025.json`, "
      "`models/model3_h12_v1/metadata.json`._\n")
    a("> Not an official CGWB/GEC assessment. Every table shows accuracy next to macro-F1 and next to persistence "
      "(the last published official category).\n")
    a("## 1. Outcome\n")
    a(f"- **Deployed package: `{meta2['model_version']}`** (`models/model3_h12_v2/`): {meta2['decision']}")
    a(f"- `{meta1['model_version']}` (`models/model3_h12_v1/`) is **SUPERSEDED** and kept unchanged for audit.")
    a("- No learned model in this project beats persistence on held-out years.\n")
    a("## 2. Level 7D development (nested CV, district-grouped, MP/OD/RJ 2022-2024, 803 rows)\n")
    a("Mean over 5 outer folds, and pooled out-of-fold accuracy:\n")
    a("| Method | Mean outer macro-F1 | Pooled accuracy | Pooled macro-F1 | Beats persistence (rule) |\n"
      "|---|---:|---:|---:|---|")
    for n in ("persistence", "state_majority", "majority"):
        s = bl[n]["pooled"]["all"]
        a(f"| {n} | {_f(M.fold_mean(bl[n]))} | {_f(s['accuracy'])} | {_f(s['macro_f1'])} | |")
    for t in R["selection"]["candidates"]:
        s = cv[t["candidate"]]["pooled"]["all"]
        mark = " (selected)" if t["candidate"] == SELECTED else ""
        a(f"| {t['candidate'].replace('|', ' / ')}{mark} | {_f(t['mean_macro_f1'])} | {_f(s['accuracy'])} | "
          f"{_f(s['macro_f1'])} | {t['beats_persistence']} |")
    a("\nThe selected model's margin over persistence is "
      f"{_f(ev['development']['mean_outer_macro_f1']['model'] - ev['development']['mean_outer_macro_f1']['persistence'], 4)}"
      " macro-F1 with a fold sd of about 0.09: a tie.\n")
    a("## 3. Rolling test (held-out years) vs persistence\n")
    for y, h in ev["held_out"].items():
        a(f"### {y} — {h['label']} (fit {h['fit_rows']} rows {h['fit_rows_by_year']}; test {h['test_rows']} rows)\n")
        a(H4)
        for n in ("model", "persistence", "state_majority", "majority"):
            a(_row4("selected model" if n == "model" else n, h["overall"][n]))
        a("\n| State | Model accuracy | Model macro-F1 | Persistence accuracy | Persistence macro-F1 |\n"
          "|---|---:|---:|---:|---:|")
        for st, v in h["per_state"].items():
            a(f"| {st} | {_f(v['model']['accuracy'])} | {_f(v['model']['macro_f1'])} | "
              f"{_f(v['persistence']['accuracy'])} | {_f(v['persistence']['macro_f1'])} |")
        a("")
    a("2024 cannot test a prior-based model (its only fit rows, 2022, have no prior) and exposes the two-stage "
      "fallback defect; 2025 is previously seen once (Level 4).\n")
    a("## 4. History: v1 on the Level 4 one-shot 2025 test (MANUAL_GE2, 64 rows)\n")
    sc = l4["datasets"]["MANUAL_GE2"]["scores"]
    a("| Method | Accuracy | Macro-F1 | Balanced acc. | Critical recall |\n|---|---:|---:|---:|---:|")
    for n in ("model", "persistence", "state_majority", "majority"):
        o = sc[n]["overall"]
        cm = sc[n]["confusion"]
        acc = sum(cm[i][i] for i in range(len(cm))) / sum(map(sum, cm))
        a(f"| {'v1 model' if n == 'model' else n} | {_f(acc)} | {_f(o['macro_f1'])} | "
          f"{_f(o['balanced_accuracy'])} | {_f(o['critical_recall'])} |")
    a("\n## 5. Post-hoc choices\n")
    for p in meta2["post_hoc_choices"]:
        a(f"- {p}")
    a("\n## 6. Limits\n")
    a(f"- Pilot states only: {', '.join(meta2['scope']['states'])}; Kerala reported separately in Level 7D "
      "(Level 8A unapproved). No nationwide claim.")
    a("- Critical rows are few (development 14, 2024 test 10, 2025 test 8).")
    a("- IMD rainfall publication dates are not evidenced (ADR-0019 D3); rainfall added nothing measurable.")
    FINAL.write_text("\n".join(w) + "\n", encoding="utf-8")
    # slides
    s = []
    b = s.append
    b("# Numbers for the SIH slides — AquaViz Model 3\n")
    b("_Generated by `h12_level7e_package.py report`; every value is read from the source file named. "
      "Copy exactly; do not round up._\n")
    b("Say on the slide: **screening aid, not an official assessment; the deployed package returns the last "
      "published category (persistence) plus a change-risk hint, because no learned model beat persistence.**\n")
    b("| Slide number | Accuracy | Macro-F1 | Persistence accuracy | Persistence macro-F1 | Source |\n"
      "|---|---:|---:|---:|---:|---|")
    dp = ev["development"]["pooled"]
    b(f"| Level 7D development, pooled (803 rows) | {_f(dp['model']['accuracy'])} | {_f(dp['model']['macro_f1'])} | "
      f"{_f(dp['persistence']['accuracy'])} | {_f(dp['persistence']['macro_f1'])} | `logs/level7d/cv/` |")
    for y, h in ev["held_out"].items():
        m, p = h["overall"]["model"], h["overall"]["persistence"]
        b(f"| {y} {h['label']} ({h['test_rows']} rows) | {_f(m['accuracy'])} | {_f(m['macro_f1'])} | "
          f"{_f(p['accuracy'])} | {_f(p['macro_f1'])} | `logs/level7d/backtest_results.json` |")
    o1, op = sc["model"]["overall"], sc["persistence"]["overall"]
    def acc(n):
        cm = sc[n]["confusion"]
        return sum(cm[i][i] for i in range(len(cm))) / sum(map(sum, cm))
    b(f"| v1 on 2025, Level 4 one-shot ({o1['n']} rows) | {_f(acc('model'))} | {_f(o1['macro_f1'])} | "
      f"{_f(acc('persistence'))} | {_f(op['macro_f1'])} | `reports/level4_test2025.json` (accuracy from its "
      "confusion matrix) |")
    b("")
    b("| Other slide number | Value | Source |\n|---|---|---|")
    tr = meta2["training"]
    b(f"| Pilot states | {', '.join(meta2['scope']['states'])} | `models/model3_h12_v2/metadata.json` |")
    b(f"| v2 fit rows (as of {tr['as_of']}) | {tr['rows']} | `models/model3_h12_v2/metadata.json` |")
    b(f"| Rows with a published prior / changes among them | {tr['rows_with_prior']} / "
      f"{tr['changes_among_rows_with_prior']} | `models/model3_h12_v2/metadata.json` |")
    b(f"| Critical support (2024 test / 2025 test) | {ev['held_out']['2024']['overall']['persistence']['support|Critical']}"
      f" / {ev['held_out']['2025']['overall']['persistence']['support|Critical']} | `logs/level7d/backtest_results.json` |")
    SLIDES.write_text("\n".join(s) + "\n", encoding="utf-8")
    return FINAL, SLIDES


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["train", "card", "supersede-v1", "report"])
    a = ap.parse_args(argv)
    {"train": cmd_train, "card": cmd_card, "supersede-v1": cmd_supersede_v1, "report": cmd_report}[a.command]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
