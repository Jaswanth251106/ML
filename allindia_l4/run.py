"""ALL-INDIA Level 4: improve, validate and test once (no network; .venv_ml).

Commands, in this order (each refuses unless reports/allindia_l4_selection_rule.md is committed, unchanged and
pins this code's hash):
  cv       nested district-grouped CV (outer 5, inner 3) on 2022-2024, per tier, 6 candidates; resumable per
           candidate; refused once the selection exists.
  select   applies the rule by code -> reports/allindia_l4_selection.json (never overwritten).
  explain  development-only explainability for the best-ranked candidate of each tier.
  test     ONE-SHOT: refit the selected model per tier on 2022-2024 rows with labels published <= C(2025), then score
           the 2025 rows once. Refused if it was ever started.
  report   reports/allindia_l4_results.md from the saved results.
No 2025 row is read before `test` (allindia_l3.run.read_dev drops them after the year field).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, clone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from allindia_l3 import run as L3  # noqa: E402
from level7d_model.model_v2 import grouped  # noqa: E402
from offline_preparation.modeling import metrics  # noqa: E402

CLASSES, PRIOR, TARGET, STATE, GROUP = L3.CLASSES, L3.PRIOR, L3.TARGET, L3.STATE, L3.GROUP
SEED = 20261212
OUTER, INNER, N_ITER, JOBS = 5, 3, 30, 6
TIERS = ("A", "B")
FAMILIES = ("rf", "hgb")                   # the two best Level 3 families (Tier A: rf_direct, hgb_direct)
IMBALANCE = ("balanced", "none", "oversample")
MIN_CRITICAL, MIN_CHANGES, N_BINS = 30, 50, 10
SEEN_ONCE = ("Madhya Pradesh", "Odisha", "Rajasthan")
C2025 = date(2024, 3, 31)
RULE = ROOT / "reports/allindia_l4_selection_rule.md"
SELECTION = ROOT / "reports/allindia_l4_selection.json"
EXPLAIN = ROOT / "reports/allindia_l4_explain.json"
TEST = ROOT / "reports/allindia_l4_test_results.json"
METRICS = ROOT / "reports/allindia_l4_metrics.csv"
RESULTS_MD = ROOT / "reports/allindia_l4_results.md"
FIGS = ROOT / "reports/figures/allindia_l4"
LOGS = ROOT / "logs/allindia_l4"
CODE_FILES = ("allindia_l4/run.py", "allindia_l3/run.py", "allindia_l2/rules.py", "level7d_model/model_v2.py",
              "offline_preparation/modeling/metrics.py", "offline_preparation/modeling/splits.py")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def code_sha() -> str:
    h = hashlib.sha256()
    for rel in CODE_FILES:
        h.update(rel.encode() + b"\0" + (ROOT / rel).read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def table_sha(tier: str) -> str:
    return sha256(L3.L2 / f"TIER_{tier}.csv.gz")


# ------------------------------------------------------------------------------------------------ rule guard
def rule_problems() -> list[str]:
    if not RULE.exists():
        return [f"{RULE.name} does not exist"]
    head = subprocess.run(["git", "show", f"HEAD:reports/{RULE.name}"], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8")
    if head.returncode != 0:
        return [f"{RULE.name} is not committed"]
    text = RULE.read_text(encoding="utf-8")
    p = []
    if head.stdout.replace("\r\n", "\n") != text.replace("\r\n", "\n"):
        p.append(f"{RULE.name} differs from HEAD")
    if f"`{code_sha()}`" not in text:
        p.append(f"code hash {code_sha()} is not pinned in the rule")
    p += [f"TIER_{t} hash not pinned" for t in TIERS if f"`{table_sha(t)}`" not in text]
    return p


def require_rule() -> None:
    p = rule_problems()
    if p:
        raise RuntimeError("refused: " + "; ".join(p))


# ------------------------------------------------------------------------------------------------ estimators
class Oversampled(BaseEstimator, ClassifierMixin):
    """Random oversampling of every class to the largest class count, applied in fit only (so inside training
    folds only); prediction is the wrapped estimator's. Stand-in for imblearn's RandomOverSampler (not installed)."""

    def __init__(self, estimator=None, random_state: int = SEED):
        self.estimator = estimator
        self.random_state = random_state

    def fit(self, X, y):
        y = np.asarray(y)
        rng = np.random.RandomState(self.random_state)
        cls, cnt = np.unique(y, return_counts=True)
        idx = np.concatenate([np.concatenate([np.flatnonzero(y == c),
                                              rng.choice(np.flatnonzero(y == c), cnt.max() - n, replace=True)])
                              for c, n in zip(cls, cnt)])
        self.estimator_ = clone(self.estimator).fit(X.iloc[idx], y[idx])
        self.classes_ = self.estimator_.classes_
        return self

    def predict(self, X):
        return self.estimator_.predict(X)

    def predict_proba(self, X):
        return self.estimator_.predict_proba(X)


def build(family: str, imbalance: str, cols: list[str]):
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.pipeline import Pipeline
    cw = "balanced" if imbalance == "balanced" else None
    if family == "rf":
        clf = RandomForestClassifier(class_weight=cw, random_state=SEED, n_jobs=1)
        grid = {"clf__n_estimators": [100, 300], "clf__max_depth": [None, 3, 5, 8, 12],
                "clf__min_samples_leaf": [1, 2, 4, 8], "clf__max_features": ["sqrt", 0.5, 1.0]}
    else:
        clf = HistGradientBoostingClassifier(class_weight=cw, random_state=SEED)
        grid = {"clf__learning_rate": [0.03, 0.05, 0.1, 0.2], "clf__max_depth": [None, 2, 3, 5],
                "clf__max_leaf_nodes": [7, 15, 31], "clf__min_samples_leaf": [5, 10, 20, 40],
                "clf__l2_regularization": [0.0, 0.1, 1.0], "clf__max_iter": [100, 200, 400]}
    pipe = Pipeline([("prep", L3.prep(cols)), ("clf", clf)])
    if imbalance == "oversample":
        return Oversampled(pipe), {f"estimator__{k}": v for k, v in grid.items()}
    return pipe, grid


def candidates() -> list[str]:
    """Fixed order = the rule's last tie-break."""
    return [f"{f}|{i}" for f in FAMILIES for i in IMBALANCE]


def search(cid: str, cols, X, y, rows, n_iter: int = N_ITER):
    from sklearn.model_selection import ParameterSampler, RandomizedSearchCV
    est, grid = build(*cid.split("|"), cols)
    n = min(n_iter, len(list(ParameterSampler(grid, n_iter=10 ** 6, random_state=SEED))))
    s = RandomizedSearchCV(est, grid, n_iter=n, scoring="f1_macro", cv=grouped(rows, INNER, seed=SEED),
                           random_state=SEED, n_jobs=JOBS, refit=True, error_score="raise")
    return s.fit(X, y)


def change_score(est, X, priors) -> np.ndarray:
    """Change risk = 1 - P(prior class); NaN without a four-class prior (or a prior unseen in training)."""
    p = est.predict_proba(X)
    cls = list(est.classes_)
    return np.array([1 - p[i, cls.index(pr)] if pr in cls else np.nan for i, pr in enumerate(priors)])


def fit_calibrator(s: np.ndarray, t: np.ndarray):
    """Isotonic with >= MIN_CHANGES changes, sigmoid (Platt) with fewer, none if one outcome only."""
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import LogisticRegression
    m = ~np.isnan(s)
    s, t = s[m], t[m].astype(int)
    if len(t) == 0 or t.min() == t.max():
        return None, "none"
    if t.sum() >= MIN_CHANGES:
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(s, t)
        return iso.predict, "isotonic"
    lr = LogisticRegression().fit(s.reshape(-1, 1), t)
    return (lambda x: lr.predict_proba(np.asarray(x).reshape(-1, 1))[:, 1]), "sigmoid"


def calibrate(f, s: np.ndarray) -> np.ndarray:
    out = np.full(len(s), np.nan)
    m = ~np.isnan(s)
    if f is not None and m.any():
        out[m] = f(s[m])
    return out


def brier(p, t) -> float:
    p, t = np.asarray(p, dtype=float), np.asarray(t, dtype=float)
    m = ~np.isnan(p)
    return float(np.mean((p[m] - t[m]) ** 2)) if m.any() else float("nan")


def changed(rows) -> tuple[np.ndarray, np.ndarray]:
    has = np.array([r[PRIOR] in CLASSES for r in rows])
    return has, np.array([h and r[TARGET] != r[PRIOR] for h, r in zip(has, rows)])


# ------------------------------------------------------------------------------------------------ nested CV
def nested(rows, cols, cid, app, n_iter=N_ITER, log=print) -> dict:
    L3.assert_development(rows)
    res = {"candidate": cid, "folds": [], "oof": {}}
    for fk, (tr, te) in enumerate(grouped(rows, OUTER, seed=SEED)):
        train, test = [rows[i] for i in tr], [rows[i] for i in te]
        L3.assert_development(train); L3.assert_development(test)
        Xtr, Xte = L3.frame(train, cols), L3.frame(test, cols)
        ytr = np.array([r[TARGET] for r in train])
        s = search(cid, cols, Xtr, ytr, train, n_iter)
        raw_in = np.full(len(train), np.nan)                     # inner out-of-fold change risk -> calibrator
        for itr, ite in grouped(train, INNER, seed=SEED):
            m = clone(s.best_estimator_).fit(Xtr.iloc[itr], ytr[itr])
            raw_in[ite] = change_score(m, Xtr.iloc[ite], [train[i][PRIOR] for i in ite])
        has_in, t_in = changed(train)
        cal, kind = fit_calibrator(raw_in[has_in], t_in[has_in])
        pred = list(s.predict(Xte))
        pmax = s.predict_proba(Xte).max(axis=1)
        raw = change_score(s.best_estimator_, Xte, [r[PRIOR] for r in test])
        cal_s = calibrate(cal, raw)
        has, t = changed(test)
        m = L3.score_block(test, pred, list(raw))
        m.update({"brier_raw": brier(raw[has], t[has]), "brier_calibrated": brier(cal_s[has], t[has]),
                  "calibration": kind})
        res["folds"].append({"fold": fk, "best_params": {k: v for k, v in s.best_params_.items()},
                             "inner_best_macro_f1": float(s.best_score_), **m})
        for j, i in enumerate(te):
            res["oof"][rows[i]["row_id"]] = [fk, pred[j], float(pmax[j]), _n(raw[j]), _n(cal_s[j])]
        log(f"  {cid} outer fold {fk}: macro-F1 {m['macro_f1']:.3f} ({kind})")
    return res


def _n(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def baseline_cv(rows, app) -> dict:
    res = {"folds": [], "oof": {}}
    for fk, (tr, te) in enumerate(grouped(rows, OUTER, seed=SEED)):
        train, test = [rows[i] for i in tr], [rows[i] for i in te]
        for name, p in L3.baselines(train, test, app).items():
            res["folds"].append({"fold": fk, "model": name, **L3.score_block(test, p)})
            for j, i in enumerate(te):
                res["oof"].setdefault(name, {})[rows[i]["row_id"]] = p[j]
    return res


def mean_sd(folds, key) -> tuple[float, float]:
    v = [f[key] for f in folds if not (isinstance(f[key], float) and np.isnan(f[key]))]
    return (statistics.fmean(v) if v else float("nan"), statistics.stdev(v) if len(v) > 1 else float("nan"))


def select(cand: dict[str, dict], base: dict[str, float]) -> dict:
    """Rule: rank candidates by mean outer macro-F1, then mean change PR-AUC (NaN last), then fixed order. The
    top candidate is selected only if its macro-F1 is strictly above BOTH persistence and the SoE-trend rule;
    otherwise (a tie included) persistence is selected."""
    order = candidates()
    ranked = sorted(cand, key=lambda c: (-cand[c]["macro_f1"],
                                         -(cand[c]["change_pr_auc"] if not np.isnan(cand[c]["change_pr_auc"])
                                           else -1.0), order.index(c)))
    top = ranked[0]
    beats = cand[top]["macro_f1"] > base["persistence"] and cand[top]["macro_f1"] > base["soe_trend_rule"]
    return {"ranking": ranked, "best_candidate": top, "selected": top if beats else "persistence",
            "beats_persistence_and_soe_trend": beats}


# ------------------------------------------------------------------------------------------------ commands
def cmd_cv(log=print) -> None:
    require_rule()
    if SELECTION.exists():
        raise RuntimeError("refused: the selection exists; CV results are final")
    cols = predictors()
    trans, _ = L3.load_transitions()
    app = L3.prior_prior_years(trans)
    for tier in TIERS:
        rows, _ = L3.load_tier(tier)
        d = LOGS / "cv" / f"TIER_{tier}"
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "baselines.json").exists():
            (d / "baselines.json").write_text(json.dumps(baseline_cv(rows, app)), encoding="utf-8")
        for cid in candidates():
            f = d / f"{cid.replace('|', '__')}.json"
            if f.exists():
                continue
            log(f"[{_now()}] TIER_{tier} {cid}")
            r = nested(rows, cols, cid, app, log=log)
            r.update({"code_sha256": code_sha(), "table_sha256": table_sha(tier), "finished_utc": _now()})
            f.write_text(json.dumps(r), encoding="utf-8")


def load_cv(tier: str) -> tuple[dict, dict]:
    d = LOGS / "cv" / f"TIER_{tier}"
    cand = {}
    for cid in candidates():
        r = json.loads((d / f"{cid.replace('|', '__')}.json").read_text(encoding="utf-8"))
        if r["code_sha256"] != code_sha() or r["table_sha256"] != table_sha(tier):
            raise RuntimeError(f"TIER_{tier} {cid}: CV result from other code or table")
        cand[cid] = r
    return cand, json.loads((d / "baselines.json").read_text(encoding="utf-8"))


def cmd_select() -> dict:
    require_rule()
    if SELECTION.exists():
        raise RuntimeError("refused: selection exists (never overwritten)")
    out = {"generated_utc": _now(), "code_sha256": code_sha(), "rule_sha256": sha256(RULE), "tiers": {}}
    for tier in TIERS:
        cand, base = load_cv(tier)
        cs = {c: {"macro_f1": mean_sd(r["folds"], "macro_f1")[0], "change_pr_auc": mean_sd(r["folds"], "change_pr_auc")[0]}
              for c, r in cand.items()}
        bs = {b: mean_sd([f for f in base["folds"] if f["model"] == b], "macro_f1")[0] for b in L3.BASELINES}
        out["tiers"][tier] = {**select(cs, bs), "candidates": cs, "baselines_macro_f1": bs,
                              "table_sha256": table_sha(tier)}
    SELECTION.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def load_selection() -> dict:
    s = json.loads(SELECTION.read_text(encoding="utf-8"))
    if s["code_sha256"] != code_sha() or s["rule_sha256"] != sha256(RULE):
        raise RuntimeError("selection was made with other code or another rule")
    return s


def cmd_explain(log=print) -> dict:
    """Development rows only: permutation importance (outer folds, refit with the fold's tuned settings),
    confusion matrices per tier and per state, the 20 worst errors, calibration bins, a state-prediction check."""
    from sklearn.inspection import permutation_importance
    require_rule()
    sel = load_selection()
    cols = predictors()
    out = {}
    for tier in TIERS:
        rows, _ = L3.load_tier(tier)
        by_id = {r["row_id"]: r for r in rows}
        cand, base = load_cv(tier)
        best = sel["tiers"][tier]["best_candidate"]
        r = cand[best]
        imp = defaultdict(list)
        for fk, (tr, te) in enumerate(grouped(rows, OUTER, seed=SEED)):
            train, test = [rows[i] for i in tr], [rows[i] for i in te]
            est, _ = build(*best.split("|"), cols)
            est.set_params(**r["folds"][fk]["best_params"])
            est.fit(L3.frame(train, cols), np.array([x[TARGET] for x in train]))
            pi = permutation_importance(est, L3.frame(test, cols), np.array([x[TARGET] for x in test]),
                                        scoring="f1_macro", n_repeats=5, random_state=SEED, n_jobs=JOBS)
            for c, v in zip(cols, pi.importances_mean):
                imp[c].append(float(v))
            log(f"  explain TIER_{tier} fold {fk}")
        oof = r["oof"]
        conf = {"tier": metrics.confusion([by_id[i][TARGET] for i in oof], [oof[i][1] for i in oof], CLASSES)}
        for st in sorted({by_id[i][STATE] for i in oof}):
            ids = [i for i in oof if by_id[i][STATE] == st]
            conf[st] = metrics.confusion([by_id[i][TARGET] for i in ids], [oof[i][1] for i in ids], CLASSES)
        worst = sorted((i for i in oof if oof[i][1] != by_id[i][TARGET]),
                       key=lambda i: (-abs(CLASSES.index(oof[i][1]) - CLASSES.index(by_id[i][TARGET])), -oof[i][2], i))
        bins = reliability([(oof[i][3], oof[i][4], by_id[i]) for i in oof])
        out[tier] = {"candidate": best,
                     "permutation_importance": dict(sorted(((c, statistics.fmean(v)) for c, v in imp.items()),
                                                           key=lambda kv: -kv[1])),
                     "confusion": conf, "classes_order": list(CLASSES),
                     "worst_errors": [{"row_id": i, "state": by_id[i][STATE], "target_year": by_id[i]["target_year"],
                                       "true": by_id[i][TARGET], "predicted": oof[i][1], "prior": by_id[i][PRIOR],
                                       "confidence": round(oof[i][2], 4)} for i in worst[:20]],
                     "reliability": bins, "state_prediction": state_check(rows, cols)}
    EXPLAIN.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def reliability(items) -> dict:
    """items: (raw, calibrated, row). 10 equal-width bins over rows with a four-class prior."""
    out = {}
    for k, idx in (("raw", 0), ("calibrated", 1)):
        b = [[0, 0.0, 0] for _ in range(N_BINS)]
        for it in items:
            p, row = it[idx], it[2]
            if p is None or row[PRIOR] not in CLASSES:
                continue
            j = min(int(p * N_BINS), N_BINS - 1)
            b[j][0] += 1; b[j][1] += p; b[j][2] += row[TARGET] != row[PRIOR]
        out[k] = [{"bin": j, "n": n, "mean_predicted": s / n if n else None, "observed": c / n if n else None}
                  for j, (n, s, c) in enumerate(b)]
    return out


def state_check(rows, cols) -> dict:
    """Balanced accuracy of predicting the state from the predictors (state_categorical removed); district-grouped."""
    from sklearn.metrics import balanced_accuracy_score
    use = [c for c in cols if c != STATE]
    states = sorted({r[STATE] for r in rows})
    if len(states) < 2:
        return {"states": len(states), "balanced_accuracy": None}
    pred = [None] * len(rows)
    for tr, te in grouped(rows, OUTER, seed=SEED):
        est = L3.hgb(use).fit(L3.frame([rows[i] for i in tr], use), [rows[i][STATE] for i in tr])
        for i, p in zip(te, est.predict(L3.frame([rows[i] for i in te], use))):
            pred[i] = p
    return {"states": len(states), "chance": 1 / len(states),
            "balanced_accuracy": float(balanced_accuracy_score([r[STATE] for r in rows], pred))}


def read_2025(tier: str) -> list[dict]:
    """The one read of the 2025 rows (SEALED + SEEN_ONCE). Only `test` may call it, after its start marker."""
    if not (LOGS / "test_started.json").exists():
        raise L3.SealViolation("2025 rows are read only by the one-shot test")
    with gzip.open(L3.L2 / f"TIER_{tier}.csv.gz", "rt", encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if r["target_year"] == "2025" and r[TARGET] in CLASSES]


def test_scores(rows, preds: dict, scores: dict) -> dict:
    out = {}
    for name, p in preds.items():
        s = L3.score_block(rows, p, scores.get(name))
        summ = metrics.summary([r[TARGET] for r in rows], p, CLASSES)
        s["per_class"] = summ["per_class"]
        s["per_state"] = {st: L3.score_block([r for r in rows if r[STATE] == st],
                                             [q for r, q in zip(rows, p) if r[STATE] == st])
                          for st in sorted({r[STATE] for r in rows})}
        out[name] = s
    return out


def cmd_test(log=print) -> dict:
    require_rule()
    sel = load_selection()
    marker = LOGS / "test_started.json"
    if TEST.exists() or marker.exists():
        raise RuntimeError("refused: the one-shot 2025 test was already started")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"started_utc": _now(), "code_sha256": code_sha()}), encoding="utf-8")
    cols = predictors()
    trans, _ = L3.load_transitions()
    app = L3.prior_prior_years(trans)
    out = {"started_utc": _now(), "code_sha256": code_sha(), "selection": {t: sel["tiers"][t]["selected"] for t in TIERS},
           "tiers": {}}
    for tier in TIERS:
        dev, _ = L3.load_tier(tier)
        fit = [r for r in dev if r["label_availability"] not in ("", "UNKNOWN")
               and date.fromisoformat(r["label_availability"]) <= C2025]
        test = read_2025(tier)
        preds = L3.baselines(fit, test, app)
        scores = {}
        choice = sel["tiers"][tier]["selected"]
        if choice != "persistence":
            Xf, Xt = L3.frame(fit, cols), L3.frame(test, cols)
            s = search(choice, cols, Xf, np.array([r[TARGET] for r in fit]), fit)
            preds[f"selected:{choice}"] = list(s.predict(Xt))
            scores[f"selected:{choice}"] = list(change_score(s.best_estimator_, Xt, [r[PRIOR] for r in test]))
        t = {"selected": choice, "fit_rows": len(fit), "fit_rows_by_year": dict(Counter(r["target_year"] for r in fit))}
        for grp, keep in (("sealed", lambda r: r[STATE] not in SEEN_ONCE), ("seen_once_MP_OD_RJ", lambda r: r[STATE] in SEEN_ONCE)):
            idx = [i for i, r in enumerate(test) if keep(r)]
            if not idx:
                continue
            rows = [test[i] for i in idx]
            t[grp] = {"n": len(rows), "classes": dict(Counter(r[TARGET] for r in rows)),
                      "models": test_scores(rows, {n: [p[i] for i in idx] for n, p in preds.items()},
                                            {n: [s[i] for i in idx] for n, s in scores.items()})}
        out["tiers"][tier] = t
        log(f"  test TIER_{tier}: {len(test)} rows scored once")
    out["finished_utc"] = _now()
    TEST.write_text(json.dumps(out, indent=1, default=_json), encoding="utf-8")
    return out


def _json(x):
    return None if isinstance(x, float) and np.isnan(x) else float(x) if isinstance(x, np.floating) else str(x)


def predictors() -> list[str]:
    return list(json.loads((L3.L2 / "manifest.json").read_text(encoding="utf-8"))["predictors"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("hash", "cv", "select", "explain", "test", "report"))
    a = ap.parse_args(argv)
    if a.command == "hash":
        print(json.dumps({"code_sha256": code_sha(), **{f"TIER_{t}": table_sha(t) for t in TIERS}}, indent=1))
    elif a.command == "cv":
        cmd_cv()
    elif a.command == "select":
        print(json.dumps({t: {k: v for k, v in d.items() if k != "candidates"} for t, d in cmd_select()["tiers"].items()},
                         indent=1))
    elif a.command == "explain":
        cmd_explain()
    elif a.command == "test":
        cmd_test()
    else:
        from allindia_l4 import report
        report.write()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
