"""Writes reports/level4_results.md, reports/level4_cv_summary.json and reports/figures/level4/*.png from the saved
Level 4 results (logs/level4/cv, reports/level4_selection.json, logs/level4/explain.json, reports/level4_test2025.json).
Reads no dataset row itself."""
from __future__ import annotations

import json
import statistics
from pathlib import Path

from model3_classification.src import h12_level4 as L4

ROOT = L4.ROOT
FIG = ROOT / "reports" / "figures" / "level4"
CONCLUSION = ROOT / "reports" / "level4_conclusion.md"
ABBR = {"Safe": "S", "Semi-Critical": "SC", "Critical": "C", "Over-Exploited": "OE", "Stressed": "Str"}


def f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def ms(res, key, nd=3):
    m, s, n = L4.fold_mean(res, key)
    if m is None:
        return "—"
    return f"{m:.{nd}f} ± {f(s, nd)}" + (f" ({n})" if n < 5 else "")


def pooled(cm, classes, c):
    i = classes.index(c)
    sup = sum(cm[i])
    return f"{cm[i][i]}/{sup}"


def cm_text(cm, classes):
    return "; ".join(f"{ABBR[c]}: " + " / ".join(map(str, cm[i])) for i, c in enumerate(classes))


def plot_cm(path, title, cm, classes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    a = np.array(cm, dtype=float)
    rn = a / np.where(a.sum(1, keepdims=True) == 0, 1, a.sum(1, keepdims=True))
    fig, ax = plt.subplots(figsize=(4.6, 4.0), dpi=120)
    ax.imshow(rn, cmap="Blues", vmin=0, vmax=1)
    lab = [ABBR[c] for c in classes]
    ax.set_xticks(range(len(classes)), lab); ax.set_yticks(range(len(classes)), lab)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Official (true)")
    for i in range(len(classes)):
        for j in range(len(classes)):
            ax.text(j, i, int(a[i, j]), ha="center", va="center", color="white" if rn[i, j] > 0.55 else "black")
    ax.set_title(title, fontsize=8)
    fig.tight_layout(); path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Software": None}); plt.close(fig)


def plot_importance(path, title, imp):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    imp = imp[::-1]
    fig, ax = plt.subplots(figsize=(6.4, 0.32 * len(imp) + 1.2), dpi=120)
    ax.barh([t["feature"] for t in imp], [t["mean"] for t in imp], xerr=[t["std"] for t in imp], color="#31689e")
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("Drop in macro-F1 when permuted (mean ± std over 5 outer folds)")
    ax.set_title(title, fontsize=9); ax.tick_params(axis="y", labelsize=7)
    fig.tight_layout(); path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Software": None}); plt.close(fig)


def write(path: Path) -> None:
    sel = json.loads(L4.SELECTION.read_text(encoding="utf-8"))
    exp = json.loads((L4.LOGS / "explain.json").read_text(encoding="utf-8")) if (L4.LOGS / "explain.json").exists() \
        else {}
    tpath = ROOT / "reports" / "level4_test2025.json"
    test = json.loads(tpath.read_text(encoding="utf-8")) if tpath.exists() else None
    summary = {}
    L = ["# Level 4 — tuning, imbalance, framings, explainability and the one-shot 2025 test", "",
         "- **Protocol:** `reports/level4_selection_rule.md`, committed in `708a366` (11:44:47 IST) **before any Level 4 "
         "tuning ran** and before any 2025 row was read. The rule's result, `reports/level4_selection.json`, was "
         "committed before the single 2025 scoring.",
         "- **Development evidence:** target years 2022–2024 only. Nested CV: outer = the 5 district-grouped folds of "
         "Level 3, inner = 3 district-grouped folds, `RandomizedSearchCV` with 30 settings, scoring `f1_macro`, seed "
         "20261204. All preprocessing and oversampling are fitted inside training folds only.",
         "- **Imbalance:** `class_weight='balanced'`, no weights, and random oversampling of the training rows inside "
         "each fit. imbalanced-learn was not installed (no network); the project's `RandomOverSampleClassifier` "
         "implements random oversampling and is tested never to touch validation rows.",
         "- **Feature set v2: skipped.** `config/step4_h12_operator_decisions.json` has no approved entry for it "
         "(only S4-D3, dictionary v1).",
         "- **Cells:** mean ± sample std over the 5 outer folds; a bracketed number = folds in which the metric is "
         "defined. \"Pooled\" = from the confusion matrix summed over the outer folds (hits / official rows).",
         ""]
    for name in L4.DATASETS:
        base, cands = L4.load_cv(name)
        d = sel["datasets"][name]
        L += [f"## {name}", "", "### Tuning, imbalance and ordinal framing (4-class; outer folds)", "",
              "| Candidate | Macro-F1 | Balanced acc. | Critical recall (pooled) | OE recall | SC recall (pooled) | "
              "Inner best F1 (mean) | Eligible |", "|---|---|---|---|---|---|---|---|"]
        summ = {"baselines": {}, "candidates": {}, "binary": {}}
        for b in ("majority", "state_majority", "persistence"):
            r = base["nominal"][b]
            L.append(f"| *{b}* | {ms(r, 'macro_f1')} | {ms(r, 'balanced_accuracy')} | "
                     f"{pooled(r['confusion_summed'], L4.CLASSES, 'Critical')} | {ms(r, 'over_exploited_recall')} | "
                     f"{pooled(r['confusion_summed'], L4.CLASSES, 'Semi-Critical')} | — | — |")
            summ["baselines"][b] = {"macro_f1": L4.fold_mean(r, "macro_f1"),
                                    "balanced_accuracy": L4.fold_mean(r, "balanced_accuracy"),
                                    "confusion_summed": r["confusion_summed"]}
        elig = {t["candidate"]: t for t in d["candidates"]}
        for fam, strat, fr in L4.candidates():
            cid = L4.cand_id(fam, strat, fr)
            r = cands[cid]
            inner = statistics.fmean(x["inner_best_f1_macro"] for x in r["folds"])
            mark = "**chosen**" if d["chosen"] == cid else ("yes" if elig[cid]["eligible"] else "no")
            L.append(f"| {cid} | {ms(r, 'macro_f1')} | {ms(r, 'balanced_accuracy')} | "
                     f"{pooled(r['confusion_summed'], L4.CLASSES, 'Critical')} | {ms(r, 'over_exploited_recall')} | "
                     f"{pooled(r['confusion_summed'], L4.CLASSES, 'Semi-Critical')} | {inner:.3f} | {mark} |")
            summ["candidates"][cid] = {"macro_f1": L4.fold_mean(r, "macro_f1"),
                                       "balanced_accuracy": L4.fold_mean(r, "balanced_accuracy"),
                                       "confusion_summed": r["confusion_summed"], "inner_best_mean": inner,
                                       "best_params_per_fold": [x["best_params"] for x in r["folds"]],
                                       "seconds": r.get("seconds")}
        L += ["", f"- Persistence mean outer macro-F1 = {f(d['persistence_mean_outer_macro_f1'], 4)} (equals majority: "
              "no 2022–2024 prior). Rule threshold = persistence + 0.05.",
              f"- **Selection: `{d['chosen']}`.**", ""]
        L += ["### Binary framing: Safe vs Stressed (SC + C + OE); balanced weights, nested CV", "",
              "| Model | Macro-F1 | Balanced acc. | Stressed recall | Stressed precision | Safe recall |",
              "|---|---|---|---|---|---|"]
        for b in ("majority", "state_majority", "persistence"):
            r = base["binary"][b]
            L.append(f"| *{b}* | {ms(r, 'macro_f1')} | {ms(r, 'balanced_accuracy')} | {ms(r, 'recall|Stressed')} | "
                     f"{ms(r, 'precision|Stressed')} | {ms(r, 'recall|Safe')} |")
        for fam in L4.FAMILIES:
            cid = L4.cand_id(fam, "balanced", "binary")
            r = cands.get(cid)
            if r:
                L.append(f"| {fam} | {ms(r, 'macro_f1')} | {ms(r, 'balanced_accuracy')} | {ms(r, 'recall|Stressed')} "
                         f"| {ms(r, 'precision|Stressed')} | {ms(r, 'recall|Safe')} |")
                summ["binary"][cid] = {"macro_f1": L4.fold_mean(r, "macro_f1"),
                                       "balanced_accuracy": L4.fold_mean(r, "balanced_accuracy"),
                                       "confusion_summed": r["confusion_summed"]}
        for b in ("state_majority",):
            summ["binary"][b] = {"macro_f1": L4.fold_mean(base["binary"][b], "macro_f1"),
                                 "balanced_accuracy": L4.fold_mean(base["binary"][b], "balanced_accuracy")}
        L.append("")
        e = exp.get(name)
        if e:
            cid = e["candidate"]
            L += [f"### Explainability: `{cid}` ({'selected' if e['selected'] else 'best-ranked; no model selected'})",
                  "", f"Permutation importance on the outer test folds (20 repeats, macro-F1). "
                  f"![importance](figures/level4/{name.lower()}_importance.png)", "",
                  "| Feature | Mean drop | Std over folds | Folds > 0 |", "|---|---:|---:|---:|"]
            for t in e["permutation_importance"]:
                L.append(f"| `{t['feature']}` | {t['mean']:+.4f} | {t['std']:.4f} | {t['folds_positive']}/5 |")
            plot_importance(FIG / f"{name.lower()}_importance.png", f"{name} | {cid}", e["permutation_importance"])
            sp = e["state_proxy"]
            L += ["", "**Does the model only learn the state?**", "",
                  f"- Out-of-fold agreement with state-majority predictions: "
                  f"{100 * sp['agreement_with_state_majority_oof']:.1f}%.",
                  f"- State predictable from the features alone (gradient boosting, same outer folds): balanced "
                  f"accuracy {sp['state_from_features_balanced_accuracy']:.3f} (" +
                  ", ".join(f"{k} {v:.3f}" for k, v in sp["state_from_features_recall"].items()) + ").",
                  "- Within-state macro-F1, model vs state-majority (folds where the state is in the test fold):", "",
                  "| State | Folds | Model | State-majority | Mean difference | Folds model higher |",
                  "|---|---:|---:|---:|---:|---:|"]
            for st, w in sp["within_state_macro_f1_vs_state_majority"].items():
                diff = "—" if w["mean_difference"] is None else f"{w['mean_difference']:+.4f}"
                L.append(f"| {st} | {w['folds']} | {f(w['mean_model'])} | {f(w['mean_state_majority'])} | {diff} | "
                         f"{w['folds_model_higher']}/{w['folds']} |")
            L += ["", "Per-state confusion matrices (out-of-fold; rows = official, columns = predicted; S / SC / C / OE):",
                  ""]
            for st, c in e["per_state_confusion"].items():
                if c["n"]:
                    L.append(f"- **{st}** ({c['n']} rows) — model: {cm_text(c['model'], L4.CLASSES)}; state-majority: "
                             f"{cm_text(c['state_majority'], L4.CLASSES)} — "
                             f"[figure](figures/level4/{name.lower()}_cm_{st.replace(' ', '_').lower()}.png)")
                    plot_cm(FIG / f"{name.lower()}_cm_{st.replace(' ', '_').lower()}.png",
                            f"{name} | {st} | OOF | {cid}", c["model"], L4.CLASSES)
            L += ["", f"20 worst out-of-fold errors (of {e['n_errors']}; ranked by ordinal distance, then by the "
                  "model's probability of the true class):", "",
                  "| # | Block (LGD) | District | State | Year | True | Predicted | Distance | P(true) | P(pred) |",
                  "|---:|---|---|---|---|---|---|---:|---:|---:|"]
            for i, w in enumerate(e["worst_errors"], 1):
                L.append(f"| {i} | {w['block_lgd']} | {w['district_lgd_code']} | {w['state']} | {w['target_year']} | "
                         f"{w['true']} | {w['predicted']} | {w['ordinal_distance']} | {w['p_true']:.3f} | "
                         f"{w['p_predicted']:.3f} |")
            L.append("")
        summary[name] = summ
    if test:
        L += ["## One-shot 2025 test (scored once, after the rule and selection were committed)", "",
              f"- Commit at scoring time: `{test['head'][:10]}`. Fit rows = `fit_eligible_when_heldout_2025` "
              "(label available by 2024-03-31); test rows = all 2025 rows. Baselines fitted on the same fit rows.", ""]
        for name, t in test["datasets"].items():
            L += [f"### {name}", "",
                  f"- Fit rows {t['fit_rows']} (" + ", ".join(f"{ABBR[k]} {t['fit_classes'].get(k, 0)}"
                                                             for k in L4.CLASSES) +
                  f"); test rows {t['test_rows']} (" + ", ".join(f"{ABBR[k]} {t['test_classes'].get(k, 0)}"
                                                               for k in L4.CLASSES) + "); by state " +
                  ", ".join(f"{k} {v}" for k, v in t["test_by_state"].items()) + ".",
                  f"- Model: `{t['model']['chosen']}`" + (f", tuned on the fit rows (inner best F1 "
                                                          f"{t['model']['inner_best_f1_macro']:.3f}); parameters "
                                                          f"`{json.dumps(t['model']['best_params'])}`."
                                                          if "best_params" in t["model"] else "."),
                  f"- Persistence: {t['persistence_rows_with_prior']} of {t['test_rows']} test rows have a "
                  f"publication-gated prior; the rest get the fit-row majority ({t['fit_majority']}).", "",
                  "| Method | Macro-F1 | Balanced acc. | Recall S / SC / C / OE | Precision S / SC / C / OE | "
                  "Support S / SC / C / OE |", "|---|---|---|---|---|---|"]
            for n, s in t["scores"].items():
                o = s["overall"]
                L.append(f"| {n} | {f(o['macro_f1'])} | {f(o['balanced_accuracy'])} | " +
                         " / ".join(f(o[f'recall|{c}'], 2) for c in L4.CLASSES) + " | " +
                         " / ".join(f(o[f'precision|{c}'], 2) for c in L4.CLASSES) + " | " +
                         " / ".join(str(o[f'support|{c}']) for c in L4.CLASSES) + " |")
            L += ["", "Per state (macro-F1 / balanced accuracy):", "",
                  "| Method | " + " | ".join(t["test_by_state"]) + " |", "|---|" + "---|" * len(t["test_by_state"])]
            for n, s in t["scores"].items():
                L.append(f"| {n} | " + " | ".join(
                    f"{f(s['per_state'][st]['macro_f1'])} / {f(s['per_state'][st]['balanced_accuracy'])}"
                    if st in s["per_state"] else "—" for st in t["test_by_state"]) + " |")
            L += ["", "Confusion matrices (rows = official, columns = predicted; S / SC / C / OE):", ""]
            for n, s in t["scores"].items():
                L.append(f"- **{n}:** {cm_text(s['confusion'], L4.CLASSES)} — "
                         f"[figure](figures/level4/test2025_{name.lower()}_{n}.png)")
                plot_cm(FIG / f"test2025_{name.lower()}_{n}.png", f"2025 test | {name} | {n}", s["confusion"],
                        L4.CLASSES)
            L.append("")
    else:
        L += ["## One-shot 2025 test", "", "Not run yet.", ""]
    if CONCLUSION.exists():
        L += [CONCLUSION.read_text(encoding="utf-8").rstrip(), ""]
    (ROOT / "reports" / "level4_cv_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
