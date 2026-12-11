"""Level 3: baselines and first models on the Level 2 H12 datasets (ADR-0017 BLOCK pilot), sealed 2025 test.

What it does, per dataset (PRIMARY, GWL_ONLY, MANUAL_GE2; never pooled):
  * loads the table through load_dataset(), which verifies the operator approval and the dataset SHA-256 and DROPS
    every target_year 2025 row at parse time: the csv module tokenises the line, then only its target_year field is
    accessed; its label and features are never accessed, turned into a record, returned, counted by class or
    scored (sealed test);
  * builds 5 district-grouped folds (offline_preparation.modeling.splits.grouped_folds, seed 20261204) on target
    years 2022-2024 and checks that no district is in both train and test of any fold;
  * scores three baselines (majority, state-majority, publication-gated persistence) and three sklearn Pipelines
    (all preprocessing inside the pipeline, fitted on the training fold only) with offline_preparation.modeling
    .metrics.summary: macro-F1, balanced accuracy, per-class precision/recall/support, Critical and Over-Exploited
    recall, confusion matrix; overall and per state; mean and sample std across folds.

Predictors come only from each dataset manifest's `design_predictors` (the dictionary-v1 FEATURE columns; GWL_ONLY:
the 12 GWL columns). No model file is written. No network.

Run with the isolated ML environment:
  .venv_ml\\Scripts\\python.exe -B -m model3_classification.src.h12_level3 [--build DIR] [--out-dir DIR]
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from offline_preparation.modeling import gates, metrics, splits  # noqa: E402

CLASSES = metrics.CLASSES
STATES = ("Madhya Pradesh", "Odisha", "Rajasthan")
SEALED_YEAR = 2025
DEV_YEARS = (2022, 2023, 2024)
SEED = 20261204
FOLDS = 5
GROUP = "district_lgd_code"
TARGET = "official_category"
PRIOR = "baseline_persistence_prior_category"
DATASETS = ("GWL_ONLY", "PRIMARY", "MANUAL_GE2")
BUILD = ROOT / "data" / "processed" / "h12" / "step4_h12_20261210"
APPROVAL = ROOT / "config" / "m9_training_approval.json"
APPROVAL_FLAGS = ("label_snapshot_approved", "mapping_snapshot_approved", "cutoff_approved")
BASELINES = ("majority", "state_majority", "persistence")
MODELS = ("logistic_regression", "random_forest", "hist_gradient_boosting")
KEEP_COLS = ("candidate_id", "state", "target_year", "block_lgd", GROUP, TARGET, PRIOR,
             "baseline_persistence_prior_year", "fit_eligible_when_heldout_2025")


class SealedTestViolation(RuntimeError):
    """Raised when a sealed (target_year 2025) row reaches training or evaluation code."""


class ApprovalError(RuntimeError):
    pass


# ----------------------------------------------------------------------------------------------- loading
def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_approval(approval_path: Path, name: str, table: Path) -> dict:
    if not approval_path.is_file():
        raise ApprovalError(f"no training approval at {approval_path}")
    a = json.loads(approval_path.read_text(encoding="utf-8"))
    problems = [f"{f} is not true" for f in APPROVAL_FLAGS if a.get(f) is not True]
    if not (a.get("approved_by") or "").strip():
        problems.append("approved_by is empty")
    rec = (a.get("datasets") or {}).get(name)
    if not rec:
        problems.append(f"dataset {name} is not in the approval")
    elif rec.get("sha256") != sha256_file(table):          # integrity only: hashes bytes, parses nothing
        problems.append(f"{name}: approved SHA-256 differs from {table.name}")
    if problems:
        raise ApprovalError("training refused: " + "; ".join(problems))
    return a


def load_dataset(name: str, build: Path = BUILD, approval: Path = APPROVAL) -> tuple[list[dict], dict]:
    """Development rows (target years 2022-2024) of one dataset, and its info.

    Sealed test: each CSV line is tokenised by the csv module; target_year is accessed first and a 2025 record is
    discarded before any other field is accessed (only the number of discarded records is kept). Any other year
    outside 2022-2024 is refused."""
    man = json.loads((build / name / "manifest.json").read_text(encoding="utf-8"))
    table = build / name / man["file"]
    check_approval(approval, name, table)
    preds = list(man["design_predictors"])
    if not preds or any(p not in man["feature_columns"] for p in preds):
        raise ValueError(f"{name}: design_predictors must be a non-empty subset of the FEATURE columns")
    keep = list(KEEP_COLS) + preds
    rows, sealed = [], 0
    with gzip.open(table, "rt", encoding="utf-8", newline="") as f:
        rd = csv.reader(f)
        header = next(rd)
        iy = header.index("target_year")
        ix = {c: header.index(c) for c in keep}
        for rec in rd:
            y = int(rec[iy])
            if y == SEALED_YEAR:
                sealed += 1
                continue                                     # sealed: no other field of this record is accessed
            if y not in DEV_YEARS:
                raise ValueError(f"{name}: unexpected target_year {y}")
            rows.append({c: rec[ix[c]] for c in keep})
    if man["group_column"] != GROUP or man["target_column"] != TARGET:
        raise ValueError(f"{name}: manifest group/target columns differ from {GROUP}/{TARGET}")
    info = {"dataset": name, "file": str(table.relative_to(ROOT)) if table.is_relative_to(ROOT) else str(table),
            "sha256": man["sha256"], "predictors": preds, "dev_rows": len(rows), "sealed_rows_discarded": sealed}
    return rows, info


def assert_unsealed(rows) -> None:
    bad = sum(1 for r in rows if int(r["target_year"]) == SEALED_YEAR)
    if bad:
        raise SealedTestViolation(f"{bad} sealed target_year {SEALED_YEAR} rows reached training/evaluation code")


# ----------------------------------------------------------------------------------------------- folds
def make_folds(rows: list[dict], k: int = FOLDS, seed: int = SEED) -> list[tuple[list[int], list[int]]]:
    assert_unsealed(rows)
    test_folds = splits.grouped_folds(rows, GROUP, k=k, seed=seed)
    out = []
    for f in test_folds:
        ts = set(f)
        tr = [i for i in range(len(rows)) if i not in ts]
        overlap = splits.check_no_group_overlap(rows, tr, sorted(f), GROUP)
        if overlap:
            raise RuntimeError(f"district overlap between train and test: {overlap[:5]}")
        out.append((tr, sorted(f)))
    if sorted(i for _, te in out for i in te) != list(range(len(rows))):
        raise RuntimeError("folds do not partition the rows")
    return out


# ----------------------------------------------------------------------------------------------- baselines
def _majority(labels) -> str:
    c = Counter(labels)
    return max(CLASSES, key=lambda k: (c.get(k, 0), -CLASSES.index(k)))    # ties: earlier class order


def baseline_predictions(train: list[dict], test: list[dict]) -> tuple[dict[str, list[str]], dict]:
    assert_unsealed(train); assert_unsealed(test)
    maj = _majority(r[TARGET] for r in train)
    by_state = {st: _majority(r[TARGET] for r in train if r["state"] == st)
                for st in {r["state"] for r in train}}
    preds = {"majority": [maj] * len(test),
             "state_majority": [by_state.get(r["state"], maj) for r in test],
             "persistence": [r[PRIOR] if r[PRIOR] in CLASSES else maj for r in test]}
    info = {"train_majority": maj,
            "state_majority_fallback_rows": sum(1 for r in test if r["state"] not in by_state),
            "persistence_rows_with_prior": sum(1 for r in test if r[PRIOR] in CLASSES),
            "persistence_rows_without_prior_given_majority": sum(1 for r in test if r[PRIOR] not in CLASSES)}
    return preds, info


# ----------------------------------------------------------------------------------------------- models
def make_models(seed: int = SEED) -> dict:
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    return {
        "logistic_regression": Pipeline([
            ("impute", SimpleImputer(strategy="median", add_indicator=True)),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(class_weight="balanced", max_iter=2000, random_state=seed))]),
        "random_forest": Pipeline([
            ("impute", SimpleImputer(strategy="median", add_indicator=True)),
            ("clf", RandomForestClassifier(n_estimators=500, class_weight="balanced", min_samples_leaf=2,
                                           random_state=seed, n_jobs=-1))]),
        "hist_gradient_boosting": Pipeline([
            ("clf", HistGradientBoostingClassifier(class_weight="balanced", random_state=seed))]),
    }


def matrix(rows: list[dict], predictors: list[str]):
    import numpy as np
    return np.array([[float(r[p]) if r[p] != "" else math.nan for p in predictors] for r in rows], dtype=float)


# ----------------------------------------------------------------------------------------------- evaluation
def _scores(y_true, y_pred) -> dict:
    s = metrics.summary(y_true, y_pred, CLASSES)
    out = {"n": s["n"], "macro_f1": s["macro_f1"], "balanced_accuracy": s["balanced_accuracy"],
           "critical_recall": s["critical_recall"], "over_exploited_recall": s["over_exploited_recall"]}
    for c in CLASSES:
        pc = s["per_class"][c]
        out[f"precision|{c}"] = pc["precision"]
        out[f"recall|{c}"] = pc["recall"]
        out[f"support|{c}"] = pc["support"]
    return out, s["confusion_matrix"]


def evaluate_dataset(rows: list[dict], predictors: list[str], seed: int = SEED, with_models: bool = True,
                     models: dict | None = None) -> dict:
    """Out-of-fold predictions and per-fold scores for the 3 baselines and (optionally) the 3 models."""
    assert_unsealed(rows)
    folds = make_folds(rows, seed=seed)
    mdl = (models if models is not None else make_models(seed)) if with_models else {}
    names = list(BASELINES) + list(mdl)
    oof = [{"fold": None, **{n: None for n in names}} for _ in rows]
    fold_scores = {n: [] for n in names}
    state_scores = {n: {st: [] for st in STATES} for n in names}
    confusion = {n: [[0] * len(CLASSES) for _ in CLASSES] for n in names}
    fold_info = []
    for k, (tr, te) in enumerate(folds):
        train, test = [rows[i] for i in tr], [rows[i] for i in te]
        preds, binfo = baseline_predictions(train, test)
        if mdl:
            Xtr, Xte = matrix(train, predictors), matrix(test, predictors)
            ytr = [r[TARGET] for r in train]
            for name, pipe in mdl.items():
                from sklearn.base import clone
                p = clone(pipe).fit(Xtr, ytr)
                preds[name] = [str(x) for x in p.predict(Xte)]
        ytrue = [r[TARGET] for r in test]
        tr_counts = Counter(r[TARGET] for r in train)
        fold_info.append({"fold": k, "train_rows": len(tr), "test_rows": len(te),
                          "train_districts": len({r[GROUP] for r in train}),
                          "test_districts": len({r[GROUP] for r in test}), "district_overlap": 0,
                          "train_class_counts": {c: tr_counts.get(c, 0) for c in CLASSES},
                          "test_class_counts": dict(Counter(ytrue)),
                          "train_class_representation_ge30": gates.class_representation(tr_counts, CLASSES, 30),
                          **binfo})
        for n in names:
            sc, cm = _scores(ytrue, preds[n])
            fold_scores[n].append(sc)
            for i in range(len(CLASSES)):
                for j in range(len(CLASSES)):
                    confusion[n][i][j] += cm[i][j]
            for st in STATES:
                sel = [i for i, r in enumerate(test) if r["state"] == st]
                if sel:
                    s2, _ = _scores([ytrue[i] for i in sel], [preds[n][i] for i in sel])
                    state_scores[n][st].append(s2)
            for i, ri in enumerate(te):
                oof[ri]["fold"] = k
                oof[ri][n] = preds[n][i]
    return {"folds": fold_info, "fold_scores": fold_scores, "state_scores": state_scores, "confusion": confusion,
            "oof": oof, "names": names}


def mean_std(values) -> tuple[float | None, float | None, int]:
    v = [x for x in values if x is not None]
    if not v:
        return None, None, 0
    return statistics.fmean(v), (statistics.stdev(v) if len(v) > 1 else None), len(v)


METRIC_KEYS = ["macro_f1", "balanced_accuracy", "critical_recall", "over_exploited_recall"] + \
    [f"{m}|{c}" for c in CLASSES for m in ("precision", "recall", "support")]


def aggregate(res: dict) -> list[dict]:
    out = []
    for n in res["names"]:
        for scope, lst in [("overall", res["fold_scores"][n])] + [(st, res["state_scores"][n][st]) for st in STATES]:
            for m in METRIC_KEYS:
                vals = [s[m] for s in lst]
                mu, sd, k = mean_std(vals)
                out.append({"model": n, "scope": scope, "metric": m, "mean": mu, "std": sd, "n_folds": k,
                            "per_fold": json.dumps([None if x is None else round(x, 6) for x in vals])})
    return out


# ----------------------------------------------------------------------------------------------- outputs
def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def _ms(rows_by_key, n, scope, m, nd=3):
    r = rows_by_key[(n, scope, m)]
    if r["mean"] is None:
        return "—"
    return f"{r['mean']:.{nd}f} ± {_f(r['std'], nd)}" + (f" ({r['n_folds']})" if r["n_folds"] < FOLDS else "")


def plot_confusion(path: Path, title: str, cm) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    a = np.array(cm, dtype=float)
    rown = a / np.where(a.sum(1, keepdims=True) == 0, 1, a.sum(1, keepdims=True))
    fig, ax = plt.subplots(figsize=(5.2, 4.4), dpi=120)
    ax.imshow(rown, cmap="Blues", vmin=0, vmax=1)
    short = ["Safe", "Semi-Crit.", "Critical", "Over-Expl."]
    ax.set_xticks(range(4), short, rotation=30, ha="right"); ax.set_yticks(range(4), short)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Official (true)")
    for i in range(4):
        for j in range(4):
            ax.text(j, i, f"{int(a[i, j])}", ha="center", va="center",
                    color="white" if rown[i, j] > 0.55 else "black", fontsize=9)
    ax.set_title(title, fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Software": None})
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", default=str(BUILD))
    ap.add_argument("--approval", default=str(APPROVAL))
    ap.add_argument("--out-dir", default=str(ROOT / "reports"))
    ap.add_argument("--oof-dir", default=str(ROOT / "data" / "processed" / "h12_level3"))
    ap.add_argument("--conclusion", default=str(ROOT / "reports" / "level3_conclusion.md"))
    a = ap.parse_args(argv)
    import sklearn
    out, oofd = Path(a.out_dir), Path(a.oof_dir)
    figd = out / "figures" / "level3"
    all_metrics, results, infos = [], {}, {}
    for name in DATASETS:
        rows, info = load_dataset(name, Path(a.build), Path(a.approval))
        res = evaluate_dataset(rows, info["predictors"])
        agg = aggregate(res)
        for r in agg:
            all_metrics.append({"dataset": name, **r})
        results[name], infos[name] = (res, agg, rows), info
        for n in res["names"]:
            plot_confusion(figd / f"{name.lower()}_{n}_confusion.png",
                           f"{name} | {n} | OOF, 5 district folds, 2022-2024", res["confusion"][n])
        oofd.mkdir(parents=True, exist_ok=True)
        with open(oofd / f"oof_predictions_{name.lower()}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["candidate_id", "state", "target_year", "block_lgd", GROUP, TARGET, PRIOR, "fold",
                        *res["names"]])
            for r, o in zip(rows, res["oof"]):
                w.writerow([r["candidate_id"], r["state"], r["target_year"], r["block_lgd"], r[GROUP], r[TARGET],
                            r[PRIOR], o["fold"], *[o[n] for n in res["names"]]])
        info["oof_sha256"] = sha256_file(oofd / f"oof_predictions_{name.lower()}.csv")
        print(f"{name}: {info['dev_rows']} development rows, {info['sealed_rows_discarded']} sealed rows discarded")
    with open(out / "level3_metrics.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["dataset", "model", "scope", "metric", "mean", "std", "n_folds",
                                          "per_fold"])
        w.writeheader()
        for r in all_metrics:
            w.writerow({**r, "mean": "" if r["mean"] is None else f"{r['mean']:.6f}",
                        "std": "" if r["std"] is None else f"{r['std']:.6f}"})
    summary = {"seed": SEED, "folds": FOLDS, "group": GROUP, "dev_years": list(DEV_YEARS),
               "sealed_year": SEALED_YEAR, "sklearn": sklearn.__version__,
               "datasets": {n: {**infos[n], "folds": results[n][0]["folds"],
                                "confusion_summed": results[n][0]["confusion"]} for n in DATASETS}}
    (out / "level3_summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    write_markdown(out / "level3_results.md", results, infos, Path(a.conclusion), sklearn.__version__)
    return 0


def write_markdown(path: Path, results, infos, conclusion: Path, skv: str) -> None:
    L = ["# Level 3 — baselines and first models (H12 BLOCK pilot)", "",
         "- **Evaluation:** 5-fold cross-validation grouped by `district_lgd_code` (no district in both train and "
         "test, checked per fold), target years **2022–2024 only**, each dataset separately (never pooled). "
         f"Seed {SEED}. scikit-learn {skv} in the isolated `.venv_ml`.",
         "- **Sealed test:** target year 2025 rows are discarded at load time and never reach training or "
         "evaluation (`load_dataset`, `assert_unsealed`; tested).",
         "- **This is spatial (district-held-out) evaluation, not chronological.** Training folds mix target years "
         "and use labels that were posted after the other years' cutoffs; it is retrospective research, not an "
         "operational H12 forecast test. Chronological generalization is not evaluated in Level 3 (2025 is sealed; "
         "2023 and 2024 have no fit rows).",
         "- **Cells:** mean ± sample std across the 5 folds. A bracketed number is the number of folds in which the "
         "metric is defined (the class or state occurs in the test fold, or the model predicted it for precision). "
         "Macro metrics average only the classes present in each test fold.",
         "- **Persistence:** no 2022–2024 row has a publication-gated prior, so the persistence baseline predicts "
         "the training-fold majority for every row (counts below). It is identical to the majority baseline here.",
         ""]
    for name in DATASETS:
        res, agg, rows = results[name]
        by = {(r["model"], r["scope"], r["metric"]): r for r in agg}
        info = infos[name]
        cc = Counter(r[TARGET] for r in rows)
        L += [f"## {name}", "",
              f"- `{info['file']}` (SHA-256 `{info['sha256'][:16]}…`): **{info['dev_rows']}** development rows "
              f"(2022–2024); {info['sealed_rows_discarded']} sealed 2025 rows discarded before any field other than target_year was accessed.",
              f"- Classes (2022–2024): " + ", ".join(f"{c} {cc.get(c, 0)}" for c in CLASSES) +
              f"; districts {len({r[GROUP] for r in rows})}; predictors {len(info['predictors'])} "
              f"(`design_predictors`).",
              f"- Persistence rows without a prior (given the majority class): "
              f"{sum(f['persistence_rows_without_prior_given_majority'] for f in res['folds'])} of {len(rows)}. "
              f"State-majority fallback rows (state absent from the training fold): "
              f"{sum(f['state_majority_fallback_rows'] for f in res['folds'])}.",
              "", "### Folds", "", "| Fold | Train rows / districts | Test rows / districts | Test S / SC / C / OE |"
              " Train classes < 30 |", "|---:|---|---|---|---|"]
        for f in res["folds"]:
            t = f["test_class_counts"]
            L.append(f"| {f['fold']} | {f['train_rows']} / {f['train_districts']} | {f['test_rows']} / "
                     f"{f['test_districts']} | " + " / ".join(str(t.get(c, 0)) for c in CLASSES) + " | "
                     + (f["train_class_representation_ge30"]["why"] if f["train_class_representation_ge30"]["state"]
                        != "PASS" else "none") + " |")
        L += ["", "### Overall comparison (mean ± std across folds)", "",
              "| Model | Macro-F1 | Balanced acc. | Critical recall | Over-Exploited recall | Safe recall | "
              "Semi-Critical recall |", "|---|---|---|---|---|---|---|"]
        for n in res["names"]:
            L.append(f"| {n} | {_ms(by, n, 'overall', 'macro_f1')} | {_ms(by, n, 'overall', 'balanced_accuracy')} | "
                     f"{_ms(by, n, 'overall', 'critical_recall')} | {_ms(by, n, 'overall', 'over_exploited_recall')} "
                     f"| {_ms(by, n, 'overall', 'recall|Safe')} | {_ms(by, n, 'overall', 'recall|Semi-Critical')} |")
        L += ["", "### Per-class precision (mean ± std across folds; support = test rows per fold)", "",
              "| Model | " + " | ".join(f"P {c}" for c in CLASSES) + " |", "|---|" + "---|" * 4]
        for n in res["names"]:
            L.append(f"| {n} | " + " | ".join(_ms(by, n, "overall", f"precision|{c}") for c in CLASSES) + " |")
        L.append("| support | " + " | ".join(_ms(by, "majority", "overall", f"support|{c}", 1) for c in CLASSES)
                 + " |")
        L += ["", "### Per state (mean ± std across folds in which the state is in the test fold)", "",
              "| Model | " + " | ".join(f"{st} macro-F1 | {st} bal. acc." for st in STATES) + " |",
              "|---|" + "---|" * (2 * len(STATES))]
        for n in res["names"]:
            L.append(f"| {n} | " + " | ".join(f"{_ms(by, n, st, 'macro_f1')} | {_ms(by, n, st, 'balanced_accuracy')}"
                                              for st in STATES) + " |")
        L += ["", "### Confusion matrices (summed over the 5 test folds; rows = official, columns = predicted; "
              "S / SC / C / OE)", ""]
        for n in res["names"]:
            cm = res["confusion"][n]
            L.append(f"- **{n}:** " + "; ".join(f"{c}: " + " / ".join(map(str, cm[i])) for i, c in enumerate(CLASSES))
                     + f" — [figure](figures/level3/{name.lower()}_{n}_confusion.png)")
        L.append("")
    if conclusion.is_file():
        L += [conclusion.read_text(encoding="utf-8").rstrip(), ""]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
