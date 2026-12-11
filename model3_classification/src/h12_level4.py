"""Level 4: tuning, imbalance strategies, ordinal and binary framings, explainability, and the one-shot 2025 test.

Commands (run with .venv_ml; no network):
  cv       nested district-grouped CV on 2022-2024 (outer = the 5 Level 3 folds, inner = 3 grouped folds,
           RandomizedSearchCV <= 30 settings, scoring f1_macro) for 12 four-class candidates per dataset
           (random forest / gradient boosting x balanced / none / oversampling x nominal / ordinal) and the binary
           Safe-vs-Stressed framing. Resumable: one result file per (dataset, candidate) in logs/level4/cv/.
  select   applies reports/level4_selection_rule.md to the outer-fold results -> reports/level4_selection.json
  explain  permutation importance on the outer folds, per-state confusion matrices, the 20 worst errors and the
           state-proxy checks, for each dataset's selected candidate (or its best-ranked one if none is selected).
  test     ONE-SHOT 2025 scoring. Refused unless the rule and the selection are committed and unchanged and no
           earlier 2025 scoring is recorded. Fits on fit_eligible_when_heldout_2025 rows only.
  report   writes reports/level4_results.md from the saved results.

Until `test`, every row comes through h12_level3.load_dataset (2025 discarded at parse time) and every training and
evaluation entry point calls assert_unsealed. Oversampling happens only inside fit() on the rows passed to it, so
inner and outer validation rows are never resampled.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, clone

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from model3_classification.src import h12_level3 as L3  # noqa: E402
from offline_preparation.modeling import metrics, splits  # noqa: E402

CLASSES = L3.CLASSES
STATES = L3.STATES
SEED = L3.SEED
GROUP, TARGET, PRIOR = L3.GROUP, L3.TARGET, L3.PRIOR
DATASETS = L3.DATASETS
FAMILIES = ("hist_gradient_boosting", "random_forest")          # tie-break order of the rule
STRATEGIES = ("balanced", "none", "oversample")
FRAMINGS = ("nominal", "ordinal")
N_ITER = 30
INNER = 3
SEARCH_JOBS = 6
BINARY = ("Safe", "Stressed")
RULE = ROOT / "reports" / "level4_selection_rule.md"
SELECTION = ROOT / "reports" / "level4_selection.json"
LOGS = ROOT / "logs" / "level4"
CVDIR = LOGS / "cv"
MARKER = LOGS / "test_scored.json"
OUTDATA = ROOT / "data" / "processed" / "h12_level4"
FIT_FLAG = "fit_eligible_when_heldout_2025"


# ----------------------------------------------------------------------------------------------- estimators
class RandomOverSampleClassifier(BaseEstimator, ClassifierMixin):
    """Random oversampling of the rows passed to fit() (with replacement, up to the largest class), then fits a
    clone of `estimator`. predict/predict_proba never resample. Replaces imbalanced-learn's RandomOverSampler
    (not installed: no network)."""

    def __init__(self, estimator=None, random_state=SEED):
        self.estimator = estimator
        self.random_state = random_state

    def fit(self, X, y):
        y = np.asarray(y)
        rng = np.random.RandomState(self.random_state)
        cls, cnt = np.unique(y, return_counts=True)
        top = cnt.max()
        idx = []
        for c, n in zip(cls, cnt):
            ci = np.flatnonzero(y == c)
            idx.append(ci)
            if n < top:
                idx.append(rng.choice(ci, top - n, replace=True))
        idx = np.concatenate(idx)
        self.n_fit_rows_, self.n_resampled_rows_ = len(y), len(idx)
        self.estimator_ = clone(self.estimator).fit(X[idx], y[idx])
        self.classes_ = self.estimator_.classes_
        return self

    def predict(self, X):
        return self.estimator_.predict(X)

    def predict_proba(self, X):
        return self.estimator_.predict_proba(X)


class OrdinalClassifier(BaseEstimator, ClassifierMixin):
    """Cumulative binary decomposition (Frank & Hall 2001): one binary model per threshold P(y > k) for the
    order Safe < Semi-Critical < Critical < Over-Exploited; class probabilities from monotone differences."""

    def __init__(self, estimator=None, order=CLASSES):
        self.estimator = estimator
        self.order = order

    def fit(self, X, y):
        rank = {c: i for i, c in enumerate(self.order)}
        r = np.array([rank[v] for v in y])
        self.models_ = []
        for k in range(len(self.order) - 1):
            yk = (r > k).astype(int)
            if yk.min() == yk.max():
                self.models_.append(float(yk[0]))                      # constant threshold in this fit
            else:
                self.models_.append(clone(self.estimator).fit(X, yk))
        self.classes_ = np.array(self.order)
        return self

    def _p_gt(self, X):
        cols = []
        for m in self.models_:
            if isinstance(m, float):
                cols.append(np.full(X.shape[0], m))
            else:
                cols.append(m.predict_proba(X)[:, list(m.classes_).index(1)])
        p = np.column_stack(cols)
        return np.minimum.accumulate(p, axis=1)                        # P(y>k) non-increasing in k

    def predict_proba(self, X):
        p = self._p_gt(X)
        k = p.shape[1]
        out = np.empty((X.shape[0], k + 1))
        out[:, 0] = 1 - p[:, 0]
        for j in range(1, k):
            out[:, j] = p[:, j - 1] - p[:, j]
        out[:, k] = p[:, k - 1]
        return np.clip(out, 0, 1)

    def predict(self, X):
        return self.classes_[np.argmax(self.predict_proba(X), axis=1)]


def base_estimator(family: str, strategy: str):
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    cw = "balanced" if strategy == "balanced" else None
    if family == "random_forest":
        est = Pipeline([("impute", SimpleImputer(strategy="median", add_indicator=True)),
                        ("clf", RandomForestClassifier(class_weight=cw, random_state=SEED, n_jobs=1))])
        grid = {"clf__n_estimators": [100, 300], "clf__max_depth": [None, 3, 5, 8, 12],
                "clf__min_samples_leaf": [1, 2, 4, 8], "clf__max_features": ["sqrt", 0.5, 1.0]}
    elif family == "hist_gradient_boosting":
        est = Pipeline([("clf", HistGradientBoostingClassifier(class_weight=cw, random_state=SEED))])
        grid = {"clf__learning_rate": [0.03, 0.05, 0.1, 0.2], "clf__max_depth": [None, 2, 3, 5],
                "clf__max_leaf_nodes": [7, 15, 31], "clf__min_samples_leaf": [5, 10, 20, 40],
                "clf__l2_regularization": [0.0, 0.1, 1.0], "clf__max_iter": [100, 200, 400]}
    else:
        raise ValueError(family)
    return est, grid


def build(family: str, strategy: str, framing: str):
    est, grid = base_estimator(family, strategy)
    if framing == "ordinal":
        est, grid = OrdinalClassifier(est), {f"estimator__{k}": v for k, v in grid.items()}
    elif framing not in ("nominal", "binary"):
        raise ValueError(framing)
    if strategy == "oversample":
        est, grid = RandomOverSampleClassifier(est), {f"estimator__{k}": v for k, v in grid.items()}
    return est, grid


def candidates():
    return [(f, s, fr) for f in FAMILIES for s in STRATEGIES for fr in FRAMINGS]


def cand_id(family, strategy, framing):
    return f"{family}|{strategy}|{framing}"


# ----------------------------------------------------------------------------------------------- scoring
def to_binary(labels):
    return ["Safe" if v == "Safe" else "Stressed" for v in labels]


def score(y_true, y_pred, framing: str) -> tuple[dict, list]:
    if framing != "binary":
        return L3._scores(y_true, y_pred)
    pc = metrics.per_class(y_true, y_pred, BINARY)
    present = [c for c in BINARY if pc[c]["support"] > 0]
    f1 = [pc[c]["f1"] if pc[c]["f1"] is not None else 0.0 for c in present]
    out = {"n": len(y_true), "macro_f1": sum(f1) / len(f1) if f1 else None,
           "balanced_accuracy": (sum(pc[c]["recall"] for c in present) / len(present)) if present else None}
    for c in BINARY:
        out[f"precision|{c}"], out[f"recall|{c}"], out[f"support|{c}"] = (pc[c]["precision"], pc[c]["recall"],
                                                                            pc[c]["support"])
    return out, metrics.confusion(y_true, y_pred, BINARY)


def inner_cv(train_rows: list[dict]):
    folds = splits.grouped_folds(train_rows, GROUP, k=INNER, seed=SEED)
    out = []
    for f in folds:
        te = sorted(f)
        tr = sorted(set(range(len(train_rows))) - set(te))
        if splits.check_no_group_overlap(train_rows, tr, te, GROUP):
            raise RuntimeError("inner district overlap")
        out.append((tr, te))
    return out


def tuned_fit(est, grid, X, y, rows):
    from sklearn.model_selection import RandomizedSearchCV
    s = RandomizedSearchCV(est, grid, n_iter=N_ITER, scoring="f1_macro", cv=inner_cv(rows), random_state=SEED,
                           n_jobs=SEARCH_JOBS, refit=True, error_score="raise")
    s.fit(X, y)
    return s


def _jsonable(d):
    return {k: (v if isinstance(v, (int, float, str, type(None), bool)) else str(v)) for k, v in d.items()}


# ----------------------------------------------------------------------------------------------- nested CV
def nested_cv(rows, predictors, family, strategy, framing, log=print) -> dict:
    L3.assert_unsealed(rows)
    folds = L3.make_folds(rows)
    X = L3.matrix(rows, predictors)
    ylab = [r[TARGET] for r in rows]
    y = np.array(to_binary(ylab) if framing == "binary" else ylab)
    classes = BINARY if framing == "binary" else CLASSES
    res = {"folds": [], "oof_pred": [None] * len(rows), "oof_proba": [None] * len(rows), "fold_of": [None] * len(rows)}
    for k, (tr, te) in enumerate(folds):
        est, grid = build(family, strategy, framing)
        s = tuned_fit(est, grid, X[tr], y[tr], [rows[i] for i in tr])
        pred = [str(v) for v in s.predict(X[te])]
        pr = s.predict_proba(X[te])
        cols = [str(c) for c in s.classes_]
        sc, cm = score(list(y[te]), pred, framing)
        per_state = {}
        for st in STATES:
            sel = [j for j, i in enumerate(te) if rows[i]["state"] == st]
            if sel:
                per_state[st] = score([y[te][j] for j in sel], [pred[j] for j in sel], framing)[0]
        res["folds"].append({"fold": k, "best_params": _jsonable(s.best_params_), "inner_best_f1_macro":
                             float(s.best_score_), "scores": sc, "confusion": cm, "per_state": per_state})
        for j, i in enumerate(te):
            res["oof_pred"][i] = pred[j]
            res["oof_proba"][i] = {c: round(float(pr[j][cols.index(c)]), 6) if c in cols else 0.0 for c in classes}
            res["fold_of"][i] = k
        log(f"    fold {k}: outer macro-F1 {sc['macro_f1']:.4f}  inner {s.best_score_:.4f}")
    res["confusion_summed"] = np.sum([f["confusion"] for f in res["folds"]], axis=0).tolist()
    return res


def baselines_cv(rows, framing="nominal") -> dict:
    """Majority, state-majority and persistence on the same outer folds (Level 3 logic)."""
    L3.assert_unsealed(rows)
    out = {n: {"folds": [], "oof_pred": [None] * len(rows)} for n in L3.BASELINES}
    for k, (tr, te) in enumerate(L3.make_folds(rows)):
        train, test = [rows[i] for i in tr], [rows[i] for i in te]
        preds, _ = L3.baseline_predictions(train, test)
        yt = [r[TARGET] for r in test]
        if framing == "binary":
            yt = to_binary(yt)
        for n, p in preds.items():
            p = to_binary(p) if framing == "binary" else p
            sc, cm = score(yt, p, framing)
            per_state = {st: score([yt[j] for j, r in enumerate(test) if r["state"] == st],
                                   [p[j] for j, r in enumerate(test) if r["state"] == st], framing)[0]
                         for st in STATES if any(r["state"] == st for r in test)}
            out[n]["folds"].append({"fold": k, "scores": sc, "confusion": cm, "per_state": per_state})
            for j, i in enumerate(te):
                out[n]["oof_pred"][i] = p[j]
    for n in out:
        out[n]["confusion_summed"] = np.sum([f["confusion"] for f in out[n]["folds"]], axis=0).tolist()
    return out


def code_sha() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def cmd_cv(datasets, log=print) -> None:
    CVDIR.mkdir(parents=True, exist_ok=True)
    for name in datasets:
        rows, info = L3.load_dataset(name)
        preds = info["predictors"]
        bfile = CVDIR / f"{name}__baselines.json"
        if not bfile.exists():
            bfile.write_text(json.dumps({"nominal": baselines_cv(rows), "binary": baselines_cv(rows, "binary"),
                                         "candidate_ids": [r["candidate_id"] for r in rows]}), encoding="utf-8")
        jobs = candidates() + [(f, "balanced", "binary") for f in FAMILIES]
        for fam, strat, fr in jobs:
            cid = cand_id(fam, strat, fr)
            out = CVDIR / f"{name}__{cid.replace('|', '__')}.json"
            if out.exists():
                log(f"{name} {cid}: done earlier, skipped"); continue
            t0 = datetime.now(timezone.utc)
            log(f"{name} {cid}: nested CV")
            res = nested_cv(rows, preds, fam, strat, fr, log)
            res.update({"dataset": name, "candidate": cid, "family": fam, "strategy": strat, "framing": fr,
                        "code_sha256": code_sha(), "seconds": (datetime.now(timezone.utc) - t0).total_seconds(),
                        "candidate_ids": [r["candidate_id"] for r in rows]})
            out.write_text(json.dumps(res), encoding="utf-8")


def load_cv(name):
    base = json.loads((CVDIR / f"{name}__baselines.json").read_text(encoding="utf-8"))
    cands = {}
    for fam, strat, fr in candidates() + [(f, "balanced", "binary") for f in FAMILIES]:
        p = CVDIR / f"{name}__{cand_id(fam, strat, fr).replace('|', '__')}.json"
        if p.exists():
            cands[cand_id(fam, strat, fr)] = json.loads(p.read_text(encoding="utf-8"))
    return base, cands


def fold_mean(res, key):
    v = [f["scores"][key] for f in res["folds"] if f["scores"][key] is not None]
    return (statistics.fmean(v) if v else None, statistics.stdev(v) if len(v) > 1 else None, len(v))


# ----------------------------------------------------------------------------------------------- selection
def apply_rule(name, base, cands) -> dict:
    """reports/level4_selection_rule.md section 3, literally."""
    pers = fold_mean(base["nominal"]["persistence"], "macro_f1")[0]
    table = []
    for fam, strat, fr in candidates():
        cid = cand_id(fam, strat, fr)
        r = cands.get(cid)
        if r is None:
            raise RuntimeError(f"{name}: candidate {cid} has no CV result; selection refused")
        m, sd, _ = fold_mean(r, "macro_f1")
        ba = fold_mean(r, "balanced_accuracy")[0]
        crit_tp = r["confusion_summed"][CLASSES.index("Critical")][CLASSES.index("Critical")]
        table.append({"candidate": cid, "family": fam, "strategy": strat, "framing": fr, "mean_outer_macro_f1": m,
                      "std_outer_macro_f1": sd, "mean_outer_balanced_accuracy": ba,
                      "gain_over_persistence": m - pers, "rule_a_gain_ge_0.05": (m - pers) >= 0.05,
                      "pooled_critical_true_positives": crit_tp, "rule_b_critical_recall_gt_0": crit_tp > 0,
                      "eligible": (m - pers) >= 0.05 and crit_tp > 0})
    order = {c: i for i, c in enumerate(candidates())}
    elig = [t for t in table if t["eligible"]]
    elig.sort(key=lambda t: (-round(t["mean_outer_macro_f1"], 9), -t["mean_outer_balanced_accuracy"],
                             order[(t["family"], t["strategy"], t["framing"])]))
    chosen = elig[0]["candidate"] if elig else "NO_MODEL_SELECTED"
    return {"dataset": name, "persistence_mean_outer_macro_f1": pers, "chosen": chosen, "candidates": table}


def cmd_select() -> dict:
    sel = {"rule_file": str(RULE.relative_to(ROOT)), "rule_sha256": hashlib.sha256(RULE.read_bytes()).hexdigest(),
           "code_sha256": code_sha(), "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "datasets": {}}
    for name in DATASETS:
        base, cands = load_cv(name)
        sel["datasets"][name] = apply_rule(name, base, cands)
    SELECTION.write_text(json.dumps(sel, indent=1), encoding="utf-8")
    return sel


# ----------------------------------------------------------------------------------------------- explain
def explain_candidate(name, sel) -> str:
    d = sel["datasets"][name]
    if d["chosen"] != "NO_MODEL_SELECTED":
        return d["chosen"]
    return max(d["candidates"], key=lambda t: t["mean_outer_macro_f1"])["candidate"]


def cmd_explain(log=print) -> dict:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.inspection import permutation_importance
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))
    out = {}
    for name in DATASETS:
        rows, info = L3.load_dataset(name)
        preds = info["predictors"]
        base, cands = load_cv(name)
        cid = explain_candidate(name, sel)
        r = cands[cid]
        fam, strat, fr = cid.split("|")
        X = L3.matrix(rows, preds)
        y = np.array([x[TARGET] for x in rows])
        imps = []
        for k, (tr, te) in enumerate(L3.make_folds(rows)):
            est, _ = build(fam, strat, fr)
            est.set_params(**r["folds"][k]["best_params"])
            est.fit(X[tr], y[tr])
            pi = permutation_importance(est, X[te], y[te], scoring="f1_macro", n_repeats=20, random_state=SEED,
                                        n_jobs=1)
            imps.append(pi.importances_mean.tolist())
            log(f"{name} {cid}: importance fold {k}")
        imp = [{"feature": f, "mean": statistics.fmean(c), "std": statistics.stdev(c),
                "folds_positive": sum(v > 0 for v in c)} for f, c in zip(preds, zip(*imps))]
        imp.sort(key=lambda t: -t["mean"])
        # per-state confusion (OOF) for the candidate and state-majority
        sm = base["nominal"]["state_majority"]["oof_pred"]
        per_state_cm = {}
        for st in STATES:
            idx = [i for i, x in enumerate(rows) if x["state"] == st]
            per_state_cm[st] = {"n": len(idx),
                                "model": metrics.confusion([rows[i][TARGET] for i in idx],
                                                           [r["oof_pred"][i] for i in idx]),
                                "state_majority": metrics.confusion([rows[i][TARGET] for i in idx],
                                                                    [sm[i] for i in idx])}
        # worst errors: ordinal distance, then model probability of the true class (lower = worse)
        rank = {c: i for i, c in enumerate(CLASSES)}
        errs = []
        for i, x in enumerate(rows):
            p = r["oof_pred"][i]
            if p != x[TARGET]:
                errs.append({"candidate_id": x["candidate_id"], "block_lgd": x["block_lgd"], "state": x["state"],
                             "district_lgd_code": x[GROUP], "target_year": x["target_year"], "true": x[TARGET],
                             "predicted": p, "ordinal_distance": abs(rank[p] - rank[x[TARGET]]),
                             "p_true": r["oof_proba"][i][x[TARGET]], "p_predicted": r["oof_proba"][i][p],
                             "fold": r["fold_of"][i]})
        errs.sort(key=lambda e: (-e["ordinal_distance"], e["p_true"], e["candidate_id"]))
        # state proxy checks
        agree = sum(1 for i in range(len(rows)) if r["oof_pred"][i] == sm[i]) / len(rows)
        ys = np.array([x["state"] for x in rows])
        spred = [None] * len(rows)
        for tr, te in L3.make_folds(rows):
            m = HistGradientBoostingClassifier(class_weight="balanced", random_state=SEED).fit(X[tr], ys[tr])
            for j, i in enumerate(te):
                spred[i] = str(m.predict(X[te][j:j + 1])[0])
        present = sorted(set(ys))
        rec = [sum(1 for i in range(len(rows)) if ys[i] == s and spred[i] == s) / sum(1 for v in ys if v == s)
               for s in present]
        within = {}
        for st in STATES:
            mm = [f["per_state"].get(st, {}).get("macro_f1") for f in r["folds"]]
            ss = [f["per_state"].get(st, {}).get("macro_f1") for f in base["nominal"]["state_majority"]["folds"]]
            pairs = [(a, b) for a, b in zip(mm, ss) if a is not None and b is not None]
            within[st] = {"folds": len(pairs), "mean_model": statistics.fmean(a for a, _ in pairs) if pairs else None,
                          "mean_state_majority": statistics.fmean(b for _, b in pairs) if pairs else None,
                          "mean_difference": statistics.fmean(a - b for a, b in pairs) if pairs else None,
                          "folds_model_higher": sum(a > b for a, b in pairs)}
        out[name] = {"candidate": cid, "selected": sel["datasets"][name]["chosen"] == cid,
                     "permutation_importance": imp, "per_state_confusion": per_state_cm, "worst_errors": errs[:20],
                     "n_errors": len(errs),
                     "state_proxy": {"agreement_with_state_majority_oof": agree,
                                     "state_from_features_balanced_accuracy": statistics.fmean(rec),
                                     "state_from_features_recall": dict(zip(present, rec)),
                                     "within_state_macro_f1_vs_state_majority": within}}
    (LOGS / "explain.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


# ----------------------------------------------------------------------------------------------- one-shot test
def _git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def unseal_problems() -> list[str]:
    p = []
    for f in (RULE, SELECTION):
        rel = f.relative_to(ROOT).as_posix()
        if _git("ls-files", "--error-unmatch", rel).returncode != 0:
            p.append(f"{rel} is not committed")
        elif _git("diff", "--quiet", "HEAD", "--", rel).returncode != 0:
            p.append(f"{rel} differs from HEAD")
    if MARKER.exists():
        p.append(f"2025 was already scored once ({MARKER}); a second scoring is refused")
    return p


def read_sealed_rows(name: str):
    """2025 rows of one dataset. Only called by cmd_test after unseal_problems() is empty."""
    man = json.loads((L3.BUILD / name / "manifest.json").read_text(encoding="utf-8"))
    table = L3.BUILD / name / man["file"]
    L3.check_approval(L3.APPROVAL, name, table)
    keep = list(L3.KEEP_COLS) + list(man["design_predictors"])
    out = []
    with gzip.open(table, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if int(r["target_year"]) == L3.SEALED_YEAR:
                out.append({c: r[c] for c in keep})
    return out, list(man["design_predictors"])


def baselines_unchecked(fit, test):
    maj = L3._majority(r[TARGET] for r in fit)
    by_state = {st: L3._majority(r[TARGET] for r in fit if r["state"] == st) for st in {r["state"] for r in fit}}
    return ({"majority": [maj] * len(test), "state_majority": [by_state.get(r["state"], maj) for r in test],
             "persistence": [r[PRIOR] if r[PRIOR] in CLASSES else maj for r in test]},
            {"fit_majority": maj, "state_majority_fallback_rows": sum(1 for r in test if r["state"] not in by_state),
             "persistence_rows_with_prior": sum(1 for r in test if r[PRIOR] in CLASSES)})


def cmd_test(log=print) -> dict:
    probs = unseal_problems()
    if probs:
        raise PermissionError("2025 test refused: " + "; ".join(probs))
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(json.dumps({"status": "STARTED", "utc": datetime.now(timezone.utc).isoformat(),
                                  "head": _git("rev-parse", "HEAD").stdout.strip(),
                                  "selection_sha256": hashlib.sha256(SELECTION.read_bytes()).hexdigest()}),
                      encoding="utf-8")
    results = {"head": _git("rev-parse", "HEAD").stdout.strip(), "datasets": {}}
    OUTDATA.mkdir(parents=True, exist_ok=True)
    for name in DATASETS:
        dev, info = L3.load_dataset(name)
        fit = [r for r in dev if r[FIT_FLAG] == "True"]
        test, preds = read_sealed_rows(name)
        chosen = sel["datasets"][name]["chosen"]
        bp, binfo = baselines_unchecked(fit, test)
        y_test = [r[TARGET] for r in test]
        allp = dict(bp)
        model_info = {"chosen": chosen}
        if chosen != "NO_MODEL_SELECTED":
            fam, strat, fr = chosen.split("|")
            est, grid = build(fam, strat, fr)
            Xf, yf = L3.matrix(fit, preds), np.array([r[TARGET] for r in fit])
            s = tuned_fit(est, grid, Xf, yf, fit)
            allp["model"] = [str(v) for v in s.predict(L3.matrix(test, preds))]
            model_info.update({"best_params": _jsonable(s.best_params_), "inner_best_f1_macro": float(s.best_score_)})
        scores = {}
        for n, p in allp.items():
            sc, cm = L3._scores(y_test, p)
            per_state = {st: L3._scores([y_test[i] for i, r in enumerate(test) if r["state"] == st],
                                        [p[i] for i, r in enumerate(test) if r["state"] == st])[0]
                         for st in STATES if any(r["state"] == st for r in test)}
            scores[n] = {"overall": sc, "confusion": cm, "per_state": per_state}
        with open(OUTDATA / f"test2025_predictions_{name.lower()}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["candidate_id", "state", "block_lgd", GROUP, TARGET, PRIOR, *allp])
            for i, r in enumerate(test):
                w.writerow([r["candidate_id"], r["state"], r["block_lgd"], r[GROUP], r[TARGET], r[PRIOR],
                            *[allp[n][i] for n in allp]])
        results["datasets"][name] = {"fit_rows": len(fit), "fit_classes": dict(Counter(r[TARGET] for r in fit)),
                                     "test_rows": len(test), "test_classes": dict(Counter(y_test)),
                                     "test_by_state": dict(Counter(r["state"] for r in test)), **binfo,
                                     "model": model_info, "scores": scores}
        log(f"{name}: scored once ({len(test)} test rows, {len(fit)} fit rows, model {chosen})")
    (ROOT / "reports" / "level4_test2025.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    MARKER.write_text(json.dumps({**json.loads(MARKER.read_text(encoding="utf-8")), "status": "DONE",
                                  "done_utc": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")
    return results


# ----------------------------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("cv", "select", "explain", "test", "report"))
    ap.add_argument("--datasets", nargs="*", default=list(DATASETS))
    a = ap.parse_args(argv)
    if a.command == "cv":
        cmd_cv(a.datasets)
    elif a.command == "select":
        s = cmd_select()
        print(json.dumps({k: v["chosen"] for k, v in s["datasets"].items()}, indent=1))
    elif a.command == "explain":
        cmd_explain()
    elif a.command == "test":
        cmd_test()
    else:
        from model3_classification.src import h12_level4_report
        h12_level4_report.write(ROOT / "reports" / "level4_results.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
