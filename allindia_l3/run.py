"""ALL-INDIA Level 3: baselines and first models (no network; .venv_ml).
    .venv_ml\\Scripts\\python.exe -B -m allindia_l3.run

Seal (operator brief item 1): rows of target year 2025 are discarded by the loader after reading only their year
field (no other field of such a record is accessed); this covers the SEALED rows and the MP/OD/RJ 2025 rows.
`assert_development` refuses any non-development row in every fit / evaluate call.
Tiers are trained and evaluated separately (ADR-0020); TRANSITIONS is evaluated on its own.
"""
from __future__ import annotations

import csv
import gzip
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from allindia_l2 import rules  # noqa: E402
from level7d_model.model_v2 import TwoStageClassifier, grouped  # noqa: E402
from model3_classification.src import h12_level3 as L3  # noqa: E402
from offline_preparation.modeling import metrics  # noqa: E402

CLASSES = tuple(metrics.CLASSES)
DEV_YEARS = (2022, 2023, 2024)
SEED = 20261212
L2 = ROOT / "data/processed/allindia/level2_20261212"
LABELS = ROOT / "data/processed/groundwater_labels/nationwide/corrected_labels.csv"
OUT = ROOT / "data/processed/allindia/level3_20261212"
REPORT = ROOT / "reports/allindia_l3_results.md"
METRICS = ROOT / "reports/allindia_l3_metrics.csv"
FIGS = ROOT / "reports/figures/allindia_l3"
PRIOR, STATE, TARGET, GROUP = "prior_published_category", "state_categorical", "official_category", "district_lgd_code"
CAT = (PRIOR, STATE)
MIN_REG_ROWS = 30
BASELINES = ("majority", "state_majority", "persistence", "soe_trend_rule")
MODELS = ("hgb_direct", "rf_direct", "hgb_soe_regressor", "change_model")


class SealViolation(RuntimeError):
    pass


# ------------------------------------------------------------------------------------------------ data
def assert_development(rows: list[dict], year_col: str = "target_year") -> None:
    bad = [r for r in rows if int(r[year_col]) not in DEV_YEARS
           or r.get("holdout_status", "DEVELOPMENT") != "DEVELOPMENT"
           or r.get("next_holdout_status", "DEVELOPMENT") != "DEVELOPMENT"]
    if bad:
        raise SealViolation(f"{len(bad)} non-development rows reached Level 3 code")


def read_dev(path: Path, year_col: str) -> tuple[list[dict], int]:
    """Development rows of a gzip CSV. A row outside 2022-2024 is dropped after reading its year field only."""
    rows, dropped = [], 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        rd = csv.reader(f)
        head = next(rd)
        iy = head.index(year_col)
        for rec in rd:
            if int(rec[iy]) not in DEV_YEARS:
                dropped += 1
                continue                               # sealed / held out: no other field is accessed
            rows.append(dict(zip(head, rec)))
    assert_development(rows, year_col)
    return rows, dropped


def own_soe() -> dict:
    """record_id -> published SoE of development-year labels (2025 records skipped after their year field)."""
    out = {}
    with open(LABELS, encoding="utf-8", newline="") as f:
        rd = csv.reader(f)
        head = next(rd)
        iy, ii, iv = head.index("assessment_year"), head.index("record_id"), head.index("extraction_stage_percent")
        for rec in rd:
            if int(rec[iy]) not in DEV_YEARS:
                continue
            if rec[iv]:
                out[rec[ii]] = float(rec[iv])
    return out


def load_tier(tier: str) -> tuple[list[dict], dict]:
    name = f"TIER_{tier}"
    L3.check_approval(L3.APPROVAL, name, L2 / f"{name}.csv.gz")
    rows, dropped = read_dev(L2 / f"{name}.csv.gz", "target_year")
    four = [r for r in rows if r[TARGET] in CLASSES]
    soe = own_soe()
    for r in four:
        r["own_soe"] = soe.get(r["row_id"])
    return four, {"dropped_non_dev": dropped, "saline_dropped": len(rows) - len(four)}


def load_transitions() -> tuple[list[dict], dict]:
    L3.check_approval(L3.APPROVAL, "TRANSITIONS", L2 / "TRANSITIONS.csv.gz")
    rows, dropped = read_dev(L2 / "TRANSITIONS.csv.gz", "next_year")
    four = [r for r in rows if r["prior_category"] in CLASSES and r["next_category"] in CLASSES]
    for r in four:                                     # the change model's columns
        r.update({PRIOR: r["prior_category"], TARGET: r["next_category"], STATE: r["state"],
                  "prior_published_soe_pct": r["prior_soe_pct"], "target_year": r["next_year"],
                  GROUP: r["district_lgd_code"] or f"NODIST:{r['state']}", "row_id": r["next_record_id"]})
    return four, {"dropped_non_dev": dropped, "saline_dropped": len(rows) - len(four)}


def prior_prior_years(trans: list[dict]) -> dict:
    """(LGD unit_key, A*) -> A** from the development TRANSITIONS rows."""
    return {(r["unit_key"], int(r["next_year"])): int(r["prior_year"]) for r in trans
            if r["link_method"] == "LGD_IDENTITY_VERIFIED"}


def _f(s):
    return float(s) if s not in ("", None) else np.nan


def frame(rows: list[dict], cols: list[str]):
    import pandas as pd
    return pd.DataFrame({c: [r[c] for r in rows] if c in CAT else [_f(r[c]) for r in rows] for c in cols},
                        columns=cols)


# ------------------------------------------------------------------------------------------------ baselines
def cut(soe: float) -> str:
    """GEC 2015 limits: <= 70 Safe, <= 90 Semi-Critical, <= 100 Critical, else Over-Exploited."""
    return "Safe" if soe <= 70 else "Semi-Critical" if soe <= 90 else "Critical" if soe <= 100 else "Over-Exploited"


def soe_trend(r: dict, app: dict, fallback: str) -> str:
    """SOE_TREND_RULE: prior SoE + change / (A* - A**) * (T - A*), cut at 70/90/100; persistence without SoE."""
    soe = _f(r.get("prior_published_soe_pct"))
    if np.isnan(soe):
        return r[PRIOR] if r[PRIOR] in CLASSES else fallback
    ch, a = _f(r.get("prior_soe_change_pct")), r.get("prior_assessment_year")
    a2 = app.get((r.get("unit_key"), int(a))) if a else None
    if not np.isnan(ch) and a2 and int(a) > a2:
        soe += ch / (int(a) - a2) * (int(r["target_year"]) - int(a))
    return cut(soe)


def baselines(train: list[dict], test: list[dict], app: dict) -> dict:
    maj = L3._majority(r[TARGET] for r in train)
    st = {s: L3._majority(r[TARGET] for r in train if r[STATE] == s) for s in {r[STATE] for r in train}}
    return {"majority": [maj] * len(test),
            "state_majority": [st.get(r[STATE], maj) for r in test],
            "persistence": [r[PRIOR] if r[PRIOR] in CLASSES else maj for r in test],
            "soe_trend_rule": [soe_trend(r, app, maj) for r in test]}


# ------------------------------------------------------------------------------------------------ models
def prep(cols: list[str]):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import OneHotEncoder
    cat = [c for c in cols if c in CAT]
    return ColumnTransformer([
        ("num", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
         [c for c in cols if c not in CAT]),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat)])


def hgb(cols):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.pipeline import Pipeline
    return Pipeline([("prep", prep(cols)), ("clf", HistGradientBoostingClassifier(class_weight="balanced",
                                                                                  random_state=SEED))])


def rf(cols):
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.pipeline import Pipeline
    return Pipeline([("prep", prep(cols)), ("clf", RandomForestClassifier(
        n_estimators=300, min_samples_leaf=2, class_weight="balanced", n_jobs=-1, random_state=SEED))])


def hgb_reg(cols):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.pipeline import Pipeline
    return Pipeline([("prep", prep(cols)), ("reg", HistGradientBoostingRegressor(random_state=SEED))])


class ChangeModel(TwoStageClassifier):
    """Level 7D two-stage model (change yes/no vs the prior; stage 2 alone without a prior) plus a direction stage
    (better/worse, fitted on changed rows): a predicted change picks stage 2's most probable class on that side."""

    def fit(self, X, y):
        from sklearn.base import clone
        super().fit(X, y)
        y, prior = np.asarray(y), np.asarray(X[PRIOR])
        m = np.isin(prior, CLASSES) & (y != prior)
        d = np.array([rules.direction(p, t) for p, t in zip(prior[m], y[m])])
        self.dir_ = None if not len(d) else str(d[0]) if len(set(d)) == 1 else clone(self.estimator).fit(X[m], d)
        return self

    def predict(self, X):
        base = super().predict(X)
        if self.stage1_ is None or self.dir_ is None:
            return base
        prior, p2 = np.asarray(X[PRIOR]), self._p2(X)
        side = np.full(len(X), self.dir_) if isinstance(self.dir_, str) else self.dir_.predict(X)
        out = base.astype(object)                     # fixed-width str would truncate "Over-Exploited"
        for i, pr in enumerate(prior):
            if pr in CLASSES and base[i] != pr:
                k = CLASSES.index(pr)
                cand = [j for j in range(4) if (j > k if side[i] == "worse" else j < k)] or \
                       [j for j in range(4) if j != k]
                out[i] = CLASSES[max(cand, key=lambda j: p2[i, j])]
        return out


def model_predictions(train, test, cols, names=MODELS) -> tuple[dict, dict]:
    """name -> predicted classes, and name -> change score (for change PR-AUC)."""
    Xtr, Xte = frame(train, cols), frame(test, cols)
    ytr = np.array([r[TARGET] for r in train])
    prior = np.array([r[PRIOR] for r in test])
    preds, score = {}, {}
    for name, est in (("hgb_direct", hgb(cols)), ("rf_direct", rf(cols))):
        if name not in names:
            continue
        est.fit(Xtr, ytr)
        preds[name] = list(est.predict(Xte))
        p = est.predict_proba(Xte)
        cls = list(est.classes_)
        score[name] = [1 - p[i, cls.index(pr)] if pr in cls else np.nan for i, pr in enumerate(prior)]
    fit = [i for i, r in enumerate(train) if r.get("own_soe") is not None]
    if "hgb_soe_regressor" in names:
        if len(fit) >= MIN_REG_ROWS:
            reg = hgb_reg(cols).fit(Xtr.iloc[fit], np.array([train[i]["own_soe"] for i in fit]))
            preds["hgb_soe_regressor"] = [cut(v) for v in reg.predict(Xte)]
        else:
            preds["hgb_soe_regressor"] = None         # NOT_FITTED: too few training rows with a published SoE
    cm = ChangeModel(hgb(cols)).fit(Xtr, ytr)
    preds["change_model"] = list(cm.predict(Xte))
    score["change_model"] = list(cm.p_change(Xte))
    return preds, score


# ------------------------------------------------------------------------------------------------ metrics
def change_metrics(y, pred, prior, score=None) -> dict:
    from sklearn.metrics import average_precision_score
    idx = [i for i, p in enumerate(prior) if p in CLASSES]
    t = np.array([y[i] != prior[i] for i in idx], dtype=bool)
    p = np.array([pred[i] != prior[i] for i in idx], dtype=bool)
    s = np.array([score[i] for i in idx], dtype=float) if score is not None else p.astype(float)
    tp = int((t & p).sum())
    ok = t.any() and not np.isnan(s).any()
    return {"change_n": len(idx), "change_true": int(t.sum()),
            "change_precision": tp / p.sum() if p.sum() else np.nan,
            "change_recall": tp / t.sum() if t.sum() else np.nan,
            "change_pr_auc": float(average_precision_score(t, s)) if ok else np.nan}


def score_block(rows: list[dict], pred: list[str], score=None) -> dict:
    y = [r[TARGET] for r in rows]
    s = metrics.summary(y, pred, CLASSES)
    out = {"n": len(y), "macro_f1": s["macro_f1"], "balanced_accuracy": s["balanced_accuracy"],
           "accuracy": sum(a == b for a, b in zip(y, pred)) / len(y) if y else np.nan}
    out.update({f"recall_{c}": s["per_class"][c]["recall"] for c in CLASSES})
    out.update(change_metrics(y, pred, [r[PRIOR] for r in rows], score))
    nb = [i for i, r in enumerate(rows) if rules.near_boundary(None if np.isnan(_f(r.get("prior_published_soe_pct")))
                                                               else _f(r["prior_published_soe_pct"]))]
    out["near_boundary_n"] = len(nb)
    out["near_boundary_macro_f1"] = metrics.summary([y[i] for i in nb], [pred[i] for i in nb], CLASSES)["macro_f1"] \
        if nb else np.nan
    return {k: (np.nan if v is None else v) for k, v in out.items()}


# ------------------------------------------------------------------------------------------------ evaluation
def folds(rows: list[dict], scheme: str) -> list[tuple[str, list[int], list[int]]]:
    if scheme == "cv5_district":
        return [(str(k), tr, te) for k, (tr, te) in enumerate(grouped(rows, 5, seed=SEED))]
    states = sorted({r[STATE] for r in rows})
    return [(s, [i for i, r in enumerate(rows) if r[STATE] != s], [i for i, r in enumerate(rows) if r[STATE] == s])
            for s in states if len(states) > 1]


def evaluate(rows: list[dict], cols: list[str], app: dict, scheme: str, names, log=print):
    """Per-fold metrics, pooled out-of-fold predictions and change scores."""
    assert_development(rows)
    oof = {n: [None] * len(rows) for n in names}
    sc = {n: [np.nan] * len(rows) for n in names}
    fold_of = [""] * len(rows)
    per_fold = []
    for fk, tr, te in folds(rows, scheme):
        train, test = [rows[i] for i in tr], [rows[i] for i in te]
        assert_development(train); assert_development(test)
        preds = baselines(train, test, app)
        score = {}
        if cols:
            mp, score = model_predictions(train, test, cols, names)
            preds.update(mp)
        for n in names:
            p = preds.get(n)
            if p is None:
                continue
            for j, i in enumerate(te):
                oof[n][i] = p[j]
                sc[n][i] = score[n][j] if n in score else np.nan
            per_fold.append({"fold": fk, "model": n, **score_block(test, p, score.get(n))})
        for i in te:
            fold_of[i] = fk
        log(f"  {scheme} fold {fk}: {len(te)} rows")
    return per_fold, oof, sc, fold_of


def summarize(per_fold: list[dict]) -> dict:
    by = defaultdict(list)
    for f in per_fold:
        by[f["model"]].append(f)
    out = {}
    for m, fs in by.items():
        out[m] = {}
        for k in fs[0]:
            if k in ("fold", "model"):
                continue
            v = [f[k] for f in fs if not np.isnan(f[k])]
            out[m][k] = (statistics.fmean(v) if v else np.nan, statistics.stdev(v) if len(v) > 1 else np.nan)
    return out


def pooled_slices(rows, oof, sc, names) -> list[tuple]:
    """(model, scope, value, metrics) over the pooled out-of-fold predictions: overall, per state, per year."""
    out = []
    for n in names:
        idx_all = [i for i, p in enumerate(oof[n]) if p is not None]
        groups = {("pooled", "all"): idx_all}
        for i in idx_all:
            groups.setdefault(("state", rows[i][STATE]), []).append(i)
            groups.setdefault(("year", str(rows[i]["target_year"])), []).append(i)
        for (scope, val), idx in sorted(groups.items()):
            s = [sc[n][i] for i in idx]
            out.append((n, scope, val, score_block([rows[i] for i in idx], [oof[n][i] for i in idx],
                                                    None if all(np.isnan(x) for x in s) else s)))
    return out


# ------------------------------------------------------------------------------------------------ outputs
def write_oof(path: Path, rows, oof, sc, fold_of, names) -> None:
    from offline_followup import step4_h12_dataset as s4
    cols = ["row_id", "state", "target_year", GROUP, "fold", TARGET, PRIOR] + list(names) + \
           [f"{n}_change_score" for n in names if any(not np.isnan(x) for x in sc[n])]
    recs = []
    for i, r in enumerate(rows):
        d = {c: r[c] for c in ("row_id", "state", "target_year", GROUP, TARGET, PRIOR)}
        d["fold"] = fold_of[i]
        for n in names:
            d[n] = oof[n][i] or ""
            if f"{n}_change_score" in cols:
                d[f"{n}_change_score"] = "" if np.isnan(sc[n][i]) else f"{sc[n][i]:.5f}"
        recs.append(d)
    s4._write_csv_gz(path, cols, recs)


def figure(title: str, summ: dict, names, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ns = [n for n in names if n in summ][::-1]
    m = [summ[n]["macro_f1"][0] for n in ns]
    sd = [0 if np.isnan(summ[n]["macro_f1"][1]) else summ[n]["macro_f1"][1] for n in ns]
    fig, ax = plt.subplots(figsize=(7, 0.42 * len(ns) + 1.4), dpi=150)
    ax.errorbar(m, range(len(ns)), xerr=sd, fmt="o", color="#257de0", ecolor="#9dc8f7", elinewidth=2,
                markersize=7, capsize=0)
    for i, v in enumerate(m):
        ax.text(v, i + 0.22, f"{v:.3f}", ha="center", fontsize=8, color="#666666")
    ax.set_yticks(range(len(ns)), ns)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#cccccc")
    ax.tick_params(colors="#666666", labelsize=9)
    ax.grid(axis="x", color="#eeeeee")
    ax.set_axisbelow(True)
    ax.set_xlabel("macro-F1, mean ± sd over 5 district-grouped folds", color="#666666", fontsize=9)
    ax.set_title(title, color="#191919", fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def _p(v, nd=3):
    return "n/a" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{nd}f}"


def table(summ_cv: dict, summ_lo: dict, names) -> str:
    head = ("| model | macro-F1 CV | bal. acc CV | acc CV | Critical rec. | O-E rec. | change P | change R | "
            "change PR-AUC | macro-F1 LOSO |\n|---|---|---|---|---|---|---|---|---|---|")
    lines = [head]
    for n in names:
        if n not in summ_cv:
            lines.append(f"| {n} | NOT_FITTED | | | | | | | | |")
            continue
        c, lo = summ_cv[n], summ_lo.get(n)
        ms = lambda k: f"{_p(c[k][0])} ± {_p(c[k][1])}"
        lines.append(f"| {n} | {ms('macro_f1')} | {ms('balanced_accuracy')} | {ms('accuracy')} | "
                     f"{_p(c['recall_Critical'][0])} | {_p(c['recall_Over-Exploited'][0])} | "
                     f"{_p(c['change_precision'][0])} | {_p(c['change_recall'][0])} | {_p(c['change_pr_auc'][0])} | "
                     f"{(_p(lo['macro_f1'][0]) + ' ± ' + _p(lo['macro_f1'][1])) if lo else 'n/a'} |")
    return "\n".join(lines)


def verdict(summ: dict, per_fold: list[dict], names) -> list[str]:
    """Which model beats persistence and the SoE-trend rule on CV macro-F1, by how much, in how many folds."""
    fm = defaultdict(dict)
    for f in per_fold:
        fm[f["model"]][f["fold"]] = f["macro_f1"]
    out = []
    for m in [n for n in MODELS if n in summ]:
        for ref in ("persistence", "soe_trend_rule"):
            d = summ[m]["macro_f1"][0] - summ[ref]["macro_f1"][0]
            wins = sum(fm[m][k] > fm[ref][k] for k in fm[m] if k in fm[ref])
            out.append(f"- {m} vs {ref}: macro-F1 {d:+.3f} (wins {wins} of {len(fm[m])} folds)")
    return out


def main(log=print) -> int:
    if OUT.exists():
        raise RuntimeError(f"{OUT} exists; results are never overwritten")
    tmp = OUT.with_name(OUT.name + ".__building__")
    tmp.mkdir(parents=True, exist_ok=True)
    FIGS.mkdir(parents=True, exist_ok=True)
    man = json.loads((L2 / "manifest.json").read_text(encoding="utf-8"))
    cols = list(man["predictors"])
    trans, tinfo = load_transitions()
    app = prior_prior_years(trans)
    names = BASELINES + MODELS
    metric_rows, md = [], []
    info = {"transitions": tinfo}
    runs = [(f"TIER_{t}", *load_tier(t), cols, names) for t in ("A", "B")] + \
           [("TRANSITIONS", trans, tinfo, ["prior_published_soe_pct", "years_between", PRIOR, STATE],
             ("majority", "state_majority", "persistence", "soe_trend_rule", "change_model"))]
    for name, rows, inf, use_cols, nm in runs:
        info[name] = {**inf, "rows": len(rows), "classes": dict(Counter(r[TARGET] for r in rows)),
                      "rows_with_own_soe": sum(r.get("own_soe") is not None for r in rows)}
        log(f"{name}: {len(rows)} development rows")
        res = {}
        for scheme in ("cv5_district", "loso"):
            per_fold, oof, sc, fo = evaluate(rows, use_cols, app, scheme, nm, log)
            summ = summarize(per_fold)
            res[scheme] = (summ, per_fold)
            write_oof(tmp / f"oof_{name}_{scheme}.csv.gz", rows, oof, sc, fo, nm)
            for f in per_fold:
                metric_rows += [(name, scheme, f["model"], "fold", f["fold"], k, v) for k, v in f.items()
                                if k not in ("fold", "model")]
            for m, d in summ.items():
                for k, (mu, s) in d.items():
                    metric_rows += [(name, scheme, m, "mean", "", k, mu), (name, scheme, m, "sd", "", k, s)]
            for m, scope, val, d in pooled_slices(rows, oof, sc, nm):
                metric_rows += [(name, scheme, m, scope, val, k, v) for k, v in d.items()]
        figure(f"{name}: macro-F1 by model (district-grouped CV, 2022-2024)", res["cv5_district"][0], nm,
               FIGS / f"{name.lower()}_macro_f1_cv.png")
        md.append((name, info[name], table(res["cv5_district"][0], res["loso"][0], nm),
                   verdict(res["cv5_district"][0], res["cv5_district"][1], nm),
                   verdict(res["loso"][0], res["loso"][1], nm)))
    with open(METRICS, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "scheme", "model", "scope", "scope_value", "metric", "value"])
        w.writerows([*r[:6], "" if isinstance(r[6], float) and np.isnan(r[6]) else r[6]] for r in metric_rows)
    (tmp / "run_info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    write_report(md)
    tmp.rename(OUT)
    log(f"done: {REPORT}")
    return 0


def write_report(md) -> None:
    parts = ["# ALL-INDIA Level 3: baselines and first models", "",
             "Target years 2022-2024 only. Rows of 2025 are never read (SEALED, and MP/OD/RJ 2025 excluded from "
             "development). Tiers are trained and evaluated separately; TRANSITIONS (labels only) is reported on its "
             "own. Metrics: mean ± sd over folds; CV = 5 district-grouped folds, LOSO = leave one state out. "
             "Change metrics use rows with a four-class prior. Saline rows are excluded. No 2025 number appears here.",
             "", "Full metrics (per fold, per state, per year, pooled): `reports/allindia_l3_metrics.csv`.", ""]
    for name, inf, tab, v_cv, v_lo in md:
        parts += [f"## {name}", "", f"Rows {inf['rows']} (classes {inf['classes']}); rows with own published SoE "
                  f"{inf['rows_with_own_soe']}; Saline dropped {inf['saline_dropped']}; non-development rows dropped "
                  f"at load {inf['dropped_non_dev']}.", "", tab, "",
                  f"![{name}](figures/allindia_l3/{name.lower()}_macro_f1_cv.png)", "",
                  "Against the baselines (CV):", *v_cv, "", "Against the baselines (LOSO):", *v_lo, ""]
    REPORT.write_text("\n".join(parts) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
