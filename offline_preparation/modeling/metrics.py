"""Classification metrics (stdlib). Overall accuracy is deliberately not the headline; R^2 is never used."""
from __future__ import annotations

CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")


def confusion(y_true, y_pred, classes=CLASSES) -> list[list[int]]:
    idx = {c: i for i, c in enumerate(classes)}
    m = [[0] * len(classes) for _ in classes]
    for t, p in zip(y_true, y_pred):
        m[idx[t]][idx[p]] += 1
    return m


def per_class(y_true, y_pred, classes=CLASSES) -> dict:
    m = confusion(y_true, y_pred, classes)
    out = {}
    for i, c in enumerate(classes):
        tp = m[i][i]
        fn = sum(m[i]) - tp
        fp = sum(m[j][i] for j in range(len(classes))) - tp
        pr = tp / (tp + fp) if tp + fp else None
        rc = tp / (tp + fn) if tp + fn else None
        f1 = 2 * pr * rc / (pr + rc) if pr and rc else (0.0 if pr is not None and rc is not None else None)
        out[c] = {"precision": pr, "recall": rc, "f1": f1, "support": tp + fn}
    return out


def summary(y_true, y_pred, classes=CLASSES) -> dict:
    pc = per_class(y_true, y_pred, classes)
    present = [c for c in classes if pc[c]["support"] > 0]
    rec = [pc[c]["recall"] for c in present]
    f1 = [pc[c]["f1"] if pc[c]["f1"] is not None else 0.0 for c in present]
    return {"n": len(y_true), "classes_in_truth": present, "macro_f1": sum(f1) / len(f1) if f1 else None,
            "balanced_accuracy": sum(rec) / len(rec) if rec else None, "per_class": pc,
            "critical_recall": pc["Critical"]["recall"], "over_exploited_recall": pc["Over-Exploited"]["recall"],
            "confusion_matrix": confusion(y_true, y_pred, classes), "classes_order": list(classes),
            "note": "macro metrics average only classes present in the truth; report support beside every number"}


def majority_baseline(y_train, n_test: int) -> list:
    from collections import Counter
    return [Counter(y_train).most_common(1)[0][0]] * n_test
