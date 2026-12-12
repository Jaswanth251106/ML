"""Level 7D: v2 models with prior_published_category (ADR-0019), selected by reports/level7_selection_rule.md.

Commands (.venv_ml, no network):
  cv          nested district-grouped CV on target years 2022-2024, MP/OD/RJ rows of the Level 7C release:
              outer = 5 district-grouped folds (Level 3 make_folds, seed 20261204), inner = 3 district-grouped folds,
              RandomizedSearchCV <= 30 settings, scoring f1_macro. 12 candidates (HGB / RF x nominal / ordinal /
              two-stage x class weights balanced / none) + majority, state-majority, persistence. Resumable.
              Refused unless the rule file is committed, unchanged, and pins this code's hash.
  select      applies the rule by code -> reports/level7_selection.json (never overwritten).
  supplement  development-only extras for the selected candidate (else the best-ranked one): rainfall
              sensitivity (+IMD full window; +IMD ending 31 Dec T-2, three months before C(T)) and the
              four-state run with Kerala reported separately.
  backtest    ONE-SHOT. 2024 backtest (fit rows: T < 2024 and own label available <= C(2024)) and the 2025
              "previously seen once" scoring (fit rows: fit_eligible_heldout_2025), for every candidate,
              the baselines, the rainfall sensitivity and the Kerala run. Refused if its results exist.
  report      reports/level7_results.md from the saved results.

No 2025 row is read before `backtest`. The 2025 Level 4 test year was scored once already (Level 4): it can only
be reported as "previously seen once".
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

from model3_classification.src import h12_level4 as L4  # noqa: E402
from offline_preparation.modeling import metrics, splits  # noqa: E402

CLASSES = tuple(metrics.CLASSES)
MAIN_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan")
ALL_STATES = MAIN_STATES + ("Kerala",)
DEV_YEARS = (2022, 2023, 2024)
SEED = 20261204
OUTER, INNER, N_ITER, JOBS = 5, 3, 30, 6
GROUP, TARGET, PRIOR, STATE = "district_lgd_code", "official_category", "prior_published_category", \
    "state_categorical"
MISSING = "MISSING"
FAMILIES = ("hist_gradient_boosting", "random_forest")
FRAMINGS = ("nominal", "ordinal", "two_stage")
WEIGHTS = ("balanced", "none")
MIN_CRITICAL = 10

RELEASE = ROOT / "data/processed/h12/level7c_features_v2_20261211"
TABLE = RELEASE / "GWL_IMD_PRIMARY/h12_v2_feature_table_gwl_imd_primary.csv.gz"
RULE = ROOT / "reports/level7_selection_rule.md"
SELECTION = ROOT / "reports/level7_selection.json"
LOGS = ROOT / "logs/level7d"
CVDIR = LOGS / "cv"
SUPP = LOGS / "supplement"
BACKTEST = LOGS / "backtest_results.json"
RESULTS_MD = ROOT / "reports/level7_results.md"
IMD_DIR = ROOT / "data/processed/rainfall_imd_gridded/level7b_imd_rf25_block_daily_v1"
IMD_FIRST_YEAR = 2018
CODE_FILES = ("level7d_model/model_v2.py", "model3_classification/src/h12_level4.py",
              "model3_classification/src/h12_level3.py", "offline_preparation/modeling/metrics.py",
              "offline_preparation/modeling/splits.py")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def code_sha() -> str:
    """One hash over this module and the modelling code it reuses (pinned in the rule file)."""
    h = hashlib.sha256()
    for rel in CODE_FILES:
        h.update(rel.encode() + b"\0" + (ROOT / rel).read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------ data
def release_info() -> dict:
    man = json.loads((RELEASE / "manifest.json").read_text(encoding="utf-8"))
    sub = json.loads((RELEASE / "GWL_IMD_PRIMARY/manifest.json").read_text(encoding="utf-8"))
    return {"release_manifest_sha256": sha256(RELEASE / "manifest.json"), "table_sha256": sub["sha256"],
            "predictors": sub["predictors"], "pending": sub["pending_availability_columns"],
            "gwl_only_predictors": man["tables"]["GWL_ONLY_SENSITIVITY"]["predictors"]}


def load_rows(years, states, allow_2025: bool = False) -> list[dict]:
    """Rows of the Level 7C table for the given years and states, sorted by candidate_id (hash-checked)."""
    if 2025 in years and not allow_2025:
        raise RuntimeError("2025 rows are read only by the one-shot backtest command")
    info = release_info()
    if sha256(TABLE) != info["table_sha256"]:
        raise RuntimeError("Level 7C table does not match its manifest")
    with gzip.open(TABLE, "rt", encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if int(r["target_year"]) in years and r["state"] in states]
    rows.sort(key=lambda r: r["candidate_id"])
    return rows


def matrix(rows: list[dict], cols: list[str]):
    import pandas as pd
    data = {}
    for c in cols:
        if c in (PRIOR, STATE):
            data[c] = [r[c] for r in rows]
        else:
            data[c] = [float(r[c]) if r[c] not in ("", None) else np.nan for r in rows]
    return pd.DataFrame(data, columns=cols)


# ------------------------------------------------------------------------------------------------ estimators
def preprocessor(cols: list[str], states, impute: bool):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder
    cat = [c for c in (PRIOR, STATE) if c in cols]
    cats = [list(CLASSES) + [MISSING] if c == PRIOR else list(states) for c in cat]
    num = [c for c in cols if c not in cat]
    num_step = Pipeline([("impute", SimpleImputer(strategy="median", add_indicator=True,
                                                  keep_empty_features=True))]) if impute else "passthrough"
    return ColumnTransformer([("cat", OneHotEncoder(categories=cats, handle_unknown="ignore", sparse_output=False),
                               cat), ("num", num_step, num)], remainder="drop", verbose_feature_names_out=False)


def base_pipeline(family: str, weights: str, cols: list[str], states):
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.pipeline import Pipeline
    cw = "balanced" if weights == "balanced" else None
    if family == "random_forest":
        est = Pipeline([("prep", preprocessor(cols, states, impute=True)),
                        ("clf", RandomForestClassifier(class_weight=cw, random_state=SEED, n_jobs=1))])
        grid = {"clf__n_estimators": [100, 300], "clf__max_depth": [None, 3, 5, 8, 12],
                "clf__min_samples_leaf": [1, 2, 4, 8], "clf__max_features": ["sqrt", 0.5, 1.0]}
    elif family == "hist_gradient_boosting":
        est = Pipeline([("prep", preprocessor(cols, states, impute=False)),
                        ("clf", HistGradientBoostingClassifier(class_weight=cw, random_state=SEED))])
        grid = {"clf__learning_rate": [0.03, 0.05, 0.1, 0.2], "clf__max_depth": [None, 2, 3, 5],
                "clf__max_leaf_nodes": [7, 15, 31], "clf__min_samples_leaf": [5, 10, 20, 40],
                "clf__l2_regularization": [0.0, 0.1, 1.0], "clf__max_iter": [100, 200, 400]}
    else:
        raise ValueError(family)
    return est, grid


class TwoStageClassifier(BaseEstimator, ClassifierMixin):
    """Stage 1: CHANGE vs NO CHANGE relative to prior_published_category (fitted on rows that have a prior).
    Stage 2: the four-class model (fitted on all rows). Prediction: no prior -> stage 2; prior and predicted
    NO CHANGE -> the prior; prior and predicted CHANGE -> stage 2's most probable class other than the prior.
    Both stages are clones of the same `estimator` (one hyperparameter setting). If no fit row has a prior,
    stage 1 is None and every prediction is stage 2's (p_change is NaN)."""

    def __init__(self, estimator=None, threshold: float = 0.5):
        self.estimator = estimator
        self.threshold = threshold

    def fit(self, X, y):
        y = np.asarray(y)
        prior = np.asarray(X[PRIOR])
        has = np.isin(prior, CLASSES)
        ch = (y[has] != prior[has]).astype(int)
        if has.sum() == 0:
            # No prior to learn change from: stage 2 alone (ALL-INDIA L1 fix; Level 7D used "always CHANGE" here).
            self.stage1_ = None
        elif ch.min() == ch.max():
            self.stage1_ = float(ch[0])
        else:
            self.stage1_ = clone(self.estimator).fit(X[has], ch)
        self.stage2_ = clone(self.estimator).fit(X, y)
        self.classes_ = np.array(CLASSES)
        self.n_rows_with_prior_, self.n_changes_ = int(has.sum()), int(ch.sum())
        return self

    def p_change(self, X):
        if self.stage1_ is None:
            return np.full(len(X), np.nan)                 # undefined: no change model was fitted
        if isinstance(self.stage1_, float):
            return np.full(len(X), self.stage1_)
        return self.stage1_.predict_proba(X)[:, list(self.stage1_.classes_).index(1)]

    def _p2(self, X):
        p = self.stage2_.predict_proba(X)
        cols = [str(c) for c in self.stage2_.classes_]
        return np.column_stack([p[:, cols.index(c)] if c in cols else np.zeros(len(X)) for c in CLASSES])

    def predict_proba(self, X):
        if self.stage1_ is None:
            return self._p2(X)
        prior = np.asarray(X[PRIOR])
        p2, pc = self._p2(X), self.p_change(X)
        out = p2.copy()
        for i, pr in enumerate(prior):
            if pr in CLASSES:
                k = CLASSES.index(pr)
                rest = p2[i].copy(); rest[k] = 0.0
                s = rest.sum()
                rest = rest / s if s > 0 else np.full(4, 1 / 3) * (np.arange(4) != k)
                out[i] = pc[i] * rest
                out[i, k] = 1 - pc[i]
        return out

    def predict(self, X):
        if self.stage1_ is None:
            return np.array([CLASSES[int(i)] for i in np.argmax(self._p2(X), axis=1)])
        prior = np.asarray(X[PRIOR])
        p2, pc = self._p2(X), self.p_change(X)
        out = []
        for i, pr in enumerate(prior):
            if pr not in CLASSES:
                out.append(CLASSES[int(np.argmax(p2[i]))])
            elif pc[i] <= self.threshold:
                out.append(pr)
            else:
                rest = p2[i].copy(); rest[CLASSES.index(pr)] = -1.0
                out.append(CLASSES[int(np.argmax(rest))])
        return np.array(out)


def build(family, framing, weights, cols, states):
    est, grid = base_pipeline(family, weights, cols, states)
    if framing == "ordinal":
        return L4.OrdinalClassifier(est), {f"estimator__{k}": v for k, v in grid.items()}
    if framing == "two_stage":
        return TwoStageClassifier(est), {f"estimator__{k}": v for k, v in grid.items()}
    if framing == "nominal":
        return est, grid
    raise ValueError(framing)


def candidates():
    """Fixed order = the rule's tie-break order."""
    return [(f, fr, w) for f in FAMILIES for fr in FRAMINGS for w in WEIGHTS]


def cand_id(family, framing, weights) -> str:
    return f"{family}|{framing}|{weights}"


# ------------------------------------------------------------------------------------------------ folds, scores
def grouped(rows, k, seed=SEED):
    folds = splits.grouped_folds(rows, GROUP, k=k, seed=seed)
    out = []
    for f in folds:
        te = sorted(f)
        tr = sorted(set(range(len(rows))) - set(te))
        if splits.check_no_group_overlap(rows, tr, te, GROUP):
            raise RuntimeError("district overlap between train and test")
        out.append((tr, te))
    if sorted(i for _, te in out for i in te) != list(range(len(rows))):
        raise RuntimeError("folds do not partition the rows")
    return out


def tuned_fit(est, grid, X, y, rows):
    from sklearn.model_selection import RandomizedSearchCV
    s = RandomizedSearchCV(est, grid, n_iter=N_ITER, scoring="f1_macro", cv=grouped(rows, INNER),
                           random_state=SEED, n_jobs=JOBS, refit=True, error_score="raise")
    s.fit(X, y)
    return s


def scores(y_true, y_pred, prior=None) -> dict:
    s = metrics.summary(list(y_true), list(y_pred), CLASSES)
    out = {"n": s["n"], "macro_f1": s["macro_f1"], "balanced_accuracy": s["balanced_accuracy"],
           "accuracy": (sum(a == b for a, b in zip(y_true, y_pred)) / len(y_true)) if len(y_true) else None,
           "confusion": s["confusion_matrix"]}
    for c in CLASSES:
        pc = s["per_class"][c]
        out[f"precision|{c}"], out[f"recall|{c}"], out[f"support|{c}"] = pc["precision"], pc["recall"], pc["support"]
    out["critical_recall_reportable"] = out["support|Critical"] >= MIN_CRITICAL
    if prior is not None:
        idx = [i for i, p in enumerate(prior) if p in CLASSES]
        tc = [y_true[i] != prior[i] for i in idx]
        pcg = [y_pred[i] != prior[i] for i in idx]
        tp = sum(a and b for a, b in zip(tc, pcg))
        out.update({"change_rows_with_prior": len(idx), "change_true": sum(tc), "change_predicted": sum(pcg),
                    "change_precision": tp / sum(pcg) if sum(pcg) else None,
                    "change_recall": tp / sum(tc) if sum(tc) else None})
    return out


def breakdown(rows, y_pred) -> dict:
    """Pooled scores overall, per state, per target year."""
    y = [r[TARGET] for r in rows]
    pr = [r[PRIOR] for r in rows]
    out = {"all": scores(y, y_pred, pr)}
    for key, field in (("state", "state"), ("year", "target_year")):
        for v in sorted({r[field] for r in rows}):
            ix = [i for i, r in enumerate(rows) if r[field] == v]
            out[f"{key}={v}"] = scores([y[i] for i in ix], [y_pred[i] for i in ix], [pr[i] for i in ix])
    return out


def _majority(labels) -> str:
    c = Counter(labels)
    return max(CLASSES, key=lambda k: (c.get(k, 0), -CLASSES.index(k)))


def baseline_predictions(train, test) -> dict:
    maj = _majority(r[TARGET] for r in train)
    bys = {st: _majority(r[TARGET] for r in train if r["state"] == st) for st in {r["state"] for r in train}}
    return {"majority": [maj] * len(test), "state_majority": [bys.get(r["state"], maj) for r in test],
            "persistence": [r[PRIOR] if r[PRIOR] in CLASSES else maj for r in test]}


def _jsonable(d):
    return {k: (v if isinstance(v, (int, float, str, type(None), bool)) else str(v)) for k, v in d.items()}


def nested(rows, cols, states, family, framing, weights, log=print) -> dict:
    if any(int(r["target_year"]) == 2025 for r in rows):
        raise RuntimeError("2025 rows reached development code")
    X, y = matrix(rows, cols), np.array([r[TARGET] for r in rows])
    res = {"folds": [], "oof_pred": [None] * len(rows)}
    for k, (tr, te) in enumerate(grouped(rows, OUTER)):
        est, grid = build(family, framing, weights, cols, states)
        s = tuned_fit(est, grid, X.iloc[tr], y[tr], [rows[i] for i in tr])
        pred = [str(v) for v in s.predict(X.iloc[te])]
        sc = scores(list(y[te]), pred, [rows[i][PRIOR] for i in te])
        res["folds"].append({"fold": k, "best_params": _jsonable(s.best_params_),
                             "inner_best_f1_macro": float(s.best_score_), "scores": sc})
        for j, i in enumerate(te):
            res["oof_pred"][i] = pred[j]
        log(f"    fold {k}: outer macro-F1 {sc['macro_f1']:.4f}  inner {s.best_score_:.4f}")
    res["pooled"] = breakdown(rows, res["oof_pred"])
    return res


def baselines_dev(rows) -> dict:
    out = {n: {"folds": [], "oof_pred": [None] * len(rows)} for n in ("majority", "state_majority", "persistence")}
    for k, (tr, te) in enumerate(grouped(rows, OUTER)):
        test = [rows[i] for i in te]
        for n, p in baseline_predictions([rows[i] for i in tr], test).items():
            out[n]["folds"].append({"fold": k, "scores": scores([r[TARGET] for r in test], p,
                                                                 [r[PRIOR] for r in test])})
            for j, i in enumerate(te):
                out[n]["oof_pred"][i] = p[j]
    for n in out:
        out[n]["pooled"] = breakdown(rows, out[n]["oof_pred"])
    return out


def fold_mean(res, key="macro_f1"):
    v = [f["scores"][key] for f in res["folds"] if f["scores"][key] is not None]
    return statistics.fmean(v) if v else None


# ------------------------------------------------------------------------------------------------ guard
def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def rule_problems() -> list[str]:
    """The rule must be committed in HEAD, identical in the working copy, and pin this code and the table."""
    p = []
    if not RULE.exists():
        return ["reports/level7_selection_rule.md does not exist"]
    head = _git("show", "HEAD:reports/level7_selection_rule.md")
    if head.returncode != 0:
        return ["reports/level7_selection_rule.md is not committed"]
    if head.stdout.replace("\r\n", "\n") != RULE.read_text(encoding="utf-8").replace("\r\n", "\n"):
        p.append("reports/level7_selection_rule.md differs from HEAD")
    text = RULE.read_text(encoding="utf-8")
    if f"`{code_sha()}`" not in text:
        p.append(f"code hash {code_sha()} is not pinned in the rule")
    if f"`{release_info()['table_sha256']}`" not in text:
        p.append("Level 7C table hash is not pinned in the rule")
    return p


def require_rule():
    p = rule_problems()
    if p:
        raise RuntimeError("refused: " + "; ".join(p))


# ------------------------------------------------------------------------------------------------ commands
def main_cols() -> list[str]:
    return list(release_info()["predictors"])


def cmd_cv(log=print):
    require_rule()
    CVDIR.mkdir(parents=True, exist_ok=True)
    rows = load_rows(DEV_YEARS, MAIN_STATES)
    cols = main_cols()
    ids = [r["candidate_id"] for r in rows]
    bf = CVDIR / "baselines.json"
    if not bf.exists():
        bf.write_text(json.dumps({"baselines": baselines_dev(rows), "candidate_ids": ids}), encoding="utf-8")
    for fam, fr, w in candidates():
        cid = cand_id(fam, fr, w)
        out = CVDIR / f"{cid.replace('|', '__')}.json"
        if out.exists():
            log(f"{cid}: done earlier, skipped"); continue
        t0 = datetime.now(timezone.utc)
        log(f"[{_now()}] {cid}: nested CV on {len(rows)} rows, {len(cols)} predictors")
        res = nested(rows, cols, MAIN_STATES, fam, fr, w, log)
        res.update({"candidate": cid, "code_sha256": code_sha(), "candidate_ids": ids, "predictors": cols,
                    "seconds": (datetime.now(timezone.utc) - t0).total_seconds()})
        out.write_text(json.dumps(res), encoding="utf-8")


def load_cv():
    b = json.loads((CVDIR / "baselines.json").read_text(encoding="utf-8"))
    c = {}
    for fam, fr, w in candidates():
        p = CVDIR / f"{cand_id(fam, fr, w).replace('|', '__')}.json"
        if not p.exists():
            raise RuntimeError(f"missing CV result {p.name}")
        c[cand_id(fam, fr, w)] = json.loads(p.read_text(encoding="utf-8"))
        if c[cand_id(fam, fr, w)]["code_sha256"] != code_sha():
            raise RuntimeError(f"{p.name} was produced by different code")
    return b, c


def apply_rule(base, cands) -> dict:
    """Rule section 3: best mean outer macro-F1 among candidates whose mean beats persistence's (strictly)."""
    pers = fold_mean(base["persistence"])
    table = []
    for i, (fam, fr, w) in enumerate(candidates()):
        cid = cand_id(fam, fr, w)
        m = fold_mean(cands[cid])
        table.append({"candidate": cid, "order": i, "mean_macro_f1": m,
                      "mean_balanced_accuracy": fold_mean(cands[cid], "balanced_accuracy"),
                      "beats_persistence": m is not None and pers is not None and m > pers})
    elig = [t for t in table if t["beats_persistence"]]
    best = max(table, key=lambda t: (t["mean_macro_f1"], t["mean_balanced_accuracy"], -t["order"]))
    sel = max(elig, key=lambda t: (t["mean_macro_f1"], t["mean_balanced_accuracy"], -t["order"])) if elig else None
    return {"persistence_mean_macro_f1": pers, "candidates": table,
            "selected": sel["candidate"] if sel else "NO_MODEL_SELECTED",
            "best_ranked": best["candidate"]}


def cmd_select(log=print) -> dict:
    require_rule()
    if SELECTION.exists():
        raise RuntimeError(f"{SELECTION} exists; never overwritten")
    base, cands = load_cv()
    sel = apply_rule(base["baselines"], cands)
    sel.update({"generated_utc": _now(), "code_sha256": code_sha(), "rule_sha256": sha256(RULE),
                "table_sha256": release_info()["table_sha256"]})
    SELECTION.write_text(json.dumps(sel, indent=1), encoding="utf-8")
    log(json.dumps({k: sel[k] for k in ("selected", "best_ranked", "persistence_mean_macro_f1")}))
    return sel


def load_selection() -> dict:
    s = json.loads(SELECTION.read_text(encoding="utf-8"))
    if s["code_sha256"] != code_sha() or s["rule_sha256"] != sha256(RULE):
        raise RuntimeError("selection was produced by different code or rule")
    return s


def focus_candidate(sel) -> str:
    return sel["selected"] if sel["selected"] != "NO_MODEL_SELECTED" else sel["best_ranked"]


# ---- rainfall: full window (Level 7C columns) and ending 31 Dec T-2 (three months before C(T))
IMD_FULL = ["imd_monsoon_jjas_total_mm", "imd_water_year_total_mm", "imd_water_year_anomaly_pct",
            "imd_monsoon_anomaly_pct"]
IMD_LAG = ["imd_lag_monsoon_jjas_total_mm", "imd_lag_apr_dec_total_mm", "imd_lag_apr_dec_anomaly_pct",
           "imd_lag_monsoon_anomaly_pct"]


def imd_lagged(rows) -> None:
    """Adds IMD_LAG columns: rainfall up to 31 Dec T-2 only (Level 7B daily block release, hash-checked)."""
    man = json.loads((IMD_DIR / "manifest.json").read_text(encoding="utf-8"))
    blocks = {r["block_lgd"] for r in rows}
    ad = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))       # block -> year -> Apr-Dec [days, mm]
    js = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))       # block -> year -> JJAS
    for st in sorted({r["state"] for r in rows}):
        for y in range(IMD_FIRST_YEAR, 2025):
            rel = f"daily/state={st.replace(' ', '_')}/imd_block_daily_{y}.csv.gz"
            if sha256(IMD_DIR / rel) != man["outputs"][rel]["sha256"]:
                raise RuntimeError(f"{rel} does not match the IMD release manifest")
            with gzip.open(IMD_DIR / rel, "rt", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if r["block_lgd"] not in blocks or r["rain_mm"] == "":
                        continue
                    d = date.fromisoformat(r["date"])
                    if d.month >= 4:
                        a = ad[r["block_lgd"]][d.year]; a[0] += 1; a[1] += float(r["rain_mm"])
                    if 6 <= d.month <= 9:
                        j = js[r["block_lgd"]][d.year]; j[0] += 1; j[1] += float(r["rain_mm"])
    for r in rows:
        b, y = r["block_lgd"], int(r["target_year"]) - 2
        fa = {yy: v[1] for yy, v in ad[b].items() if v[0] == 275 and IMD_FIRST_YEAR <= yy <= y}
        fj = {yy: v[1] for yy, v in js[b].items() if v[0] == 122 and IMD_FIRST_YEAR <= yy <= y}
        ca, cj = fa.get(y), fj.get(y)
        ma = statistics.fmean(fa.values()) if fa else None
        mj = statistics.fmean(fj.values()) if fj else None
        r["imd_lag_monsoon_jjas_total_mm"] = "" if cj is None else f"{cj:.1f}"
        r["imd_lag_apr_dec_total_mm"] = "" if ca is None else f"{ca:.1f}"
        r["imd_lag_apr_dec_anomaly_pct"] = "" if ca is None or not ma else f"{100 * (ca - ma) / ma:.2f}"
        r["imd_lag_monsoon_anomaly_pct"] = "" if cj is None or not mj else f"{100 * (cj - mj) / mj:.2f}"


def variants():
    """Supplementary variants of the focus candidate: name -> (states, extra columns, rainfall lag)."""
    return {"rain_full_window": (MAIN_STATES, IMD_FULL), "rain_ending_dec_T-2": (MAIN_STATES, IMD_LAG),
            "with_kerala": (ALL_STATES, [])}


def cmd_supplement(log=print):
    sel = load_selection()
    fam, fr, w = focus_candidate(sel).split("|")
    SUPP.mkdir(parents=True, exist_ok=True)
    for name, (states, extra) in variants().items():
        out = SUPP / f"{name}.json"
        if out.exists():
            log(f"{name}: done earlier, skipped"); continue
        rows = load_rows(DEV_YEARS, states)
        if extra == IMD_LAG:
            imd_lagged(rows)
        cols = main_cols() + extra
        log(f"[{_now()}] supplement {name}: {focus_candidate(sel)} on {len(rows)} rows, {len(cols)} predictors")
        res = nested(rows, cols, states, fam, fr, w, log)
        res["baselines"] = baselines_dev(rows)
        res.update({"variant": name, "candidate": focus_candidate(sel), "predictors": cols, "code_sha256": code_sha(),
                    "candidate_ids": [r["candidate_id"] for r in rows]})
        out.write_text(json.dumps(res), encoding="utf-8")


def heldout(year: int, states) -> tuple[dict, list, list]:
    """Fit rows: T < year and own label available <= C(year) (Level 7C flag); test rows: every row of `year`."""
    flag = f"fit_eligible_heldout_{year}"
    allr = load_rows((2022, 2023, 2024, 2025), states, allow_2025=True)
    for r in allr:
        if r[flag] == "True" and int(r["target_year"]) >= year:
            raise RuntimeError(f"{flag} set on a row of year >= {year}")
    fit = [r for r in allr if r[flag] == "True"]
    test = [r for r in allr if int(r["target_year"]) == year]
    if {r["candidate_id"] for r in fit} & {r["candidate_id"] for r in test}:
        raise RuntimeError("fit and test overlap")
    out = {"year": year, "fit_rows": len(fit), "test_rows": len(test),
           "fit_rows_by_year": dict(Counter(r["target_year"] for r in fit)),
           "test_classes": dict(Counter(r[TARGET] for r in test)), "results": {}}
    return out, fit, test


def _score_heldout(fit, test, cols, states, fam, fr, w):
    X, y = matrix(fit, cols), np.array([r[TARGET] for r in fit])
    est, grid = build(fam, fr, w, cols, states)
    s = tuned_fit(est, grid, X, y, fit)
    pred = [str(v) for v in s.predict(matrix(test, cols))]
    return {"best_params": _jsonable(s.best_params_), "breakdown": breakdown(test, pred)}, pred


def cmd_backtest(log=print) -> dict:
    """ONE-SHOT: refused if any held-out result exists."""
    require_rule()
    if BACKTEST.exists() or (LOGS / "backtest_started.json").exists():
        raise RuntimeError("refused: the held-out scoring has already run (results or start marker exist)")
    sel = load_selection()
    for name in variants():
        if not (SUPP / f"{name}.json").exists():
            raise RuntimeError("run `supplement` first")
    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / "backtest_started.json").write_text(json.dumps({"started_utc": _now(), "code_sha256": code_sha()}),
                                                encoding="utf-8")
    res = {"selection": sel["selected"], "focus_candidate": focus_candidate(sel), "code_sha256": code_sha(),
           "rule_sha256": sha256(RULE), "years": {}}
    cols = main_cols()
    ffam, ffr, fw = focus_candidate(sel).split("|")
    for year, label in ((2024, "BACKTEST_2024_ONE_SHOT"), (2025, "PREVIOUSLY_SEEN_ONCE_2025")):
        out, fit, test = heldout(year, MAIN_STATES)
        out["label"] = label
        for n, p in baseline_predictions(fit, test).items():
            out["results"][n] = {"breakdown": breakdown(test, p)}
        for fam, fr, w in candidates():
            cid = cand_id(fam, fr, w)
            log(f"[{_now()}] {year} {cid}: fit {len(fit)} rows, score {len(test)}")
            out["results"][cid], _ = _score_heldout(fit, test, cols, MAIN_STATES, fam, fr, w)
        sup = {}
        for name, (states, extra) in variants().items():
            _o2, fit2, test2 = heldout(year, states)
            if extra == IMD_LAG:
                imd_lagged(fit2 + test2)
            r2, _ = _score_heldout(fit2, test2, cols + extra, states, ffam, ffr, fw)
            r2.update({"fit_rows": len(fit2), "test_rows": len(test2)})
            r2["baselines"] = {n: {"breakdown": breakdown(test2, p)}
                               for n, p in baseline_predictions(fit2, test2).items()}
            sup[name] = r2
            log(f"[{_now()}] {year} supplement {name} done")
        out["supplement"] = sup
        res["years"][str(year)] = out
    res["finished_utc"] = _now()
    BACKTEST.write_text(json.dumps(res), encoding="utf-8")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["cv", "select", "supplement", "backtest", "report", "hash"])
    a = ap.parse_args(argv)
    if a.command == "hash":
        print(json.dumps({"code_sha256": code_sha(), "table_sha256": release_info()["table_sha256"],
                          "release_manifest_sha256": release_info()["release_manifest_sha256"]}, indent=1))
    elif a.command == "cv":
        cmd_cv()
    elif a.command == "select":
        cmd_select()
    elif a.command == "supplement":
        cmd_supplement()
    elif a.command == "backtest":
        cmd_backtest()
    elif a.command == "report":
        from level7d_model import report_v2
        report_v2.write()
    return 0


if __name__ == "__main__":
    sys.exit(main())
