"""RETIRED (Level 7A, 2026-12-11). Experimental baseline training for the old M8 cohort.

Do not use. Its temporal splits do not apply the ADR-0017 publication rule label_posted <= C(T*) (Level 1
verification §E.3), and it reads the pre-ADR-0017 cohort data/processed/ml_features/real. Running it now exits with
status 2 and does nothing. The ADR-0017 pipeline is model3_classification/src/h12_level3.py (baselines, grouped CV),
h12_level4.py (tuning, one-shot test) and h12_level5_package.py (packaged model).

The helper functions below (splits, metrics, state_majority, approval_problems) stay importable only so that the
historical level4_features tests keep running; nothing in the current pipeline uses them.

Historical usage (no longer works):
    python model3_classification/experiments/train_baseline.py --plan
    python model3_classification/experiments/train_baseline.py --train

Approval file config/m9_training_approval.json (written by the operator, not by an agent):
    {"approved_by": "...", "date": "...", "label_snapshot_approved": true, "mapping_snapshot_approved": true,
     "cutoff_approved": true, "training_examples_sha256": "<sha256 of the approved training_examples.csv>"}

Tier A (unit level) and Tier B (district approximation) are always evaluated separately.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "data" / "processed" / "ml_features" / "real"
APPROVAL = ROOT / "config" / "m9_training_approval.json"
OUT = ROOT / "models" / "experimental_baseline"
CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
SEED = 20261204
FOLDS = 5
FLAGS = ("label_snapshot_approved", "mapping_snapshot_approved", "cutoff_approved")


def approval_problems(approval_path: Path, data_path: Path) -> list[str]:
    if not approval_path.is_file():
        return [f"no approval file at {approval_path}"]
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    problems = [f"{flag} is not true" for flag in FLAGS if approval.get(flag) is not True]
    if not approval.get("approved_by"):
        problems.append("approved_by is empty")
    if approval.get("training_examples_sha256") != hashlib.sha256(data_path.read_bytes()).hexdigest():
        problems.append("approved dataset hash differs from the current training_examples.csv")
    return problems


def group_folds(rows: list[dict], key: str, folds: int = FOLDS, seed: int = SEED) -> dict[str, int]:
    """group -> fold; whole groups only, deterministic, roughly balanced by row count."""
    sizes = Counter(r[key] for r in rows)
    groups = sorted(sizes)
    random.Random(seed).shuffle(groups)
    groups.sort(key=lambda g: -sizes[g])
    load, result = [0] * folds, {}
    for group in groups:
        fold = load.index(min(load))
        result[group] = fold
        load[fold] += sizes[group]
    return result


def splits(rows: list[dict]):
    """Yield (family, name, train, test)."""
    years = sorted({r["assessment_year"] for r in rows})
    for year in years[1:]:
        train = [r for r in rows if r["assessment_year"] < year]
        test = [r for r in rows if r["assessment_year"] == year]
        yield "temporal", f"test_{year}", train, test
    fold_of = group_folds(rows, "district_lgd_code")
    for fold in range(FOLDS):
        yield ("spatial_district", f"fold_{fold}",
               [r for r in rows if fold_of[r["district_lgd_code"]] != fold],
               [r for r in rows if fold_of[r["district_lgd_code"]] == fold])
    for state in sorted({r["state"] for r in rows}):
        yield ("leave_state_out", state, [r for r in rows if r["state"] != state],
               [r for r in rows if r["state"] == state])


def metrics(truth: list[str], predicted: list[str]) -> dict:
    matrix = [[0] * len(CLASSES) for _ in CLASSES]
    for t, p in zip(truth, predicted):
        matrix[CLASSES.index(t)][CLASSES.index(p)] += 1
    per_class = {}
    for i, name in enumerate(CLASSES):
        support, called, hit = sum(matrix[i]), sum(row[i] for row in matrix), matrix[i][i]
        recall = hit / support if support else None
        precision = hit / called if called else (0.0 if support else None)
        f1 = (2 * precision * recall / (precision + recall) if recall else 0.0) if support else None
        per_class[name] = {"support": support, "precision": precision, "recall": recall, "f1": f1}
    present = [c for c in per_class.values() if c["support"]]
    n = len(truth)
    return {
        "n": n, "accuracy": sum(matrix[i][i] for i in range(len(CLASSES))) / n,
        "balanced_accuracy": sum(c["recall"] for c in present) / len(present),
        "macro_f1": sum(c["f1"] for c in present) / len(present),
        "weighted_f1": sum(c["f1"] * c["support"] for c in present) / n,
        "classes_absent_from_test": [k for k, c in per_class.items() if not c["support"]],
        "per_class": per_class, "confusion_matrix_rows_true_cols_pred": matrix,
    }


def state_majority(train: list[dict], test: list[dict]) -> list[str]:
    """Geography-only comparator: the training majority class of the row's state (overall majority if unseen)."""
    by_state: dict = {}
    for r in train:
        by_state.setdefault(r["state"], Counter())[r["official_category"]] += 1
    overall = Counter(r["official_category"] for r in train).most_common(1)[0][0]
    return [by_state[r["state"]].most_common(1)[0][0] if r["state"] in by_state else overall for r in test]


def load(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def models():
    """Preprocessing sits inside each Pipeline, so it is fitted on the training rows only."""
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    def imputed(*steps):
        return make_pipeline(SimpleImputer(strategy="median", add_indicator=True), *steps)

    yield "dummy_majority", DummyClassifier(strategy="most_frequent")
    for weight in (None, "balanced"):
        tag = "balanced" if weight else "unweighted"
        yield f"logistic_{tag}", imputed(StandardScaler(), LogisticRegression(max_iter=5000, class_weight=weight))
        yield f"random_forest_{tag}", imputed(RandomForestClassifier(
            n_estimators=300, min_samples_leaf=3, class_weight=weight, random_state=SEED, n_jobs=1))
        yield f"hist_gb_{tag}", HistGradientBoostingClassifier(class_weight=weight, random_state=SEED,
                                                              max_depth=3, learning_rate=0.05)


RETIRED_MESSAGE = ("train_baseline.py is RETIRED (Level 7A): it does not apply the ADR-0017 rule label_posted <= C(T*). "
                   "Use model3_classification/src/h12_level3.py, h12_level4.py and h12_level5_package.py.")


def main(argv=None) -> int:
    print(RETIRED_MESSAGE, file=sys.stderr)
    return 2


def _historical_main(argv=None) -> int:
    """The pre-retirement entry point, kept unreachable for reference."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--plan", action="store_true")
    action.add_argument("--train", action="store_true")
    args = parser.parse_args(argv)
    data_path = REAL / "training_examples.csv"
    rows = load(data_path)
    schema = json.loads((REAL / "real_feature_schema.json").read_text(encoding="utf-8"))
    features = schema["feature_columns"]
    if set(features) & set(schema["never_predictors"] + schema["identifier_columns"]):
        raise SystemExit("leakage: a forbidden column is listed as a feature")
    if args.train:
        problems = approval_problems(APPROVAL, data_path)
        if problems:
            print("TRAINING HELD:\n  " + "\n  ".join(problems))
            return 2
    plan, results, predictions = [], [], []
    for tier in ("A", "B"):
        cohort = [r for r in rows if r["tier"] == tier]
        for family, name, train, test in splits(cohort):
            plan.append({"tier": tier, "family": family, "split": name, "train_n": len(train), "test_n": len(test),
                         "train_units": len({r["unit_key"] for r in train}),
                         "test_units": len({r["unit_key"] for r in test}),
                         "units_in_both": len({r["unit_key"] for r in train} & {r["unit_key"] for r in test}),
                         "train_years": sorted({r["assessment_year"] for r in train}),
                         "test_years": sorted({r["assessment_year"] for r in test}),
                         "test_states": dict(Counter(r["state"] for r in test)),
                         "train_classes": dict(Counter(r["official_category"] for r in train)),
                         "test_classes": dict(Counter(r["official_category"] for r in test))})
            if not args.train or not test or len({r["official_category"] for r in train}) < 2:
                continue

            def matrix(subset):
                return [[float(r[f]) if r[f] != "" else float("nan") for f in features] for r in subset]

            y_train = [r["official_category"] for r in train]
            y_test = [r["official_category"] for r in test]
            fitted = [("state_majority", state_majority(train, test))]
            fitted += [(m, [str(p) for p in est.fit(matrix(train), y_train).predict(matrix(test))])
                       for m, est in models()]
            for model_name, predicted in fitted:
                results.append({"tier": tier, "family": family, "split": name, "model": model_name,
                                **metrics(y_test, predicted)})
                predictions += [{"tier": tier, "family": family, "split": name, "model": model_name,
                                 "record_id": r["record_id"], "true": r["official_category"], "predicted": p}
                                for r, p in zip(test, predicted)]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "split_plan.json").write_text(json.dumps(
        {"status": "EXPERIMENTAL", "seed": SEED, "dataset_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
         "splits": plan}, indent=1), encoding="utf-8")
    if args.train:
        (OUT / "metrics.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
        with open(OUT / "predictions.csv", "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["tier", "family", "split", "model", "record_id", "true", "predicted"])
            writer.writeheader()
            writer.writerows(predictions)
    else:
        for p in plan:
            print(p["tier"], p["family"], p["split"], "train", p["train_n"], "test", p["test_n"],
                  "test classes", p["test_classes"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
