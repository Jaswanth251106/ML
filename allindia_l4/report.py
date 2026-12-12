"""ALL-INDIA Level 4 report: reports/allindia_l4_results.md, allindia_l4_metrics.csv, allindia_l4_confusion.csv and
figures, from the saved CV, selection, explain and test results (formatting only; reads no data table)."""
from __future__ import annotations

import csv
import json

import numpy as np

from allindia_l4 import run as R

CONF = R.ROOT / "reports/allindia_l4_confusion.csv"


def _p(v, nd=3):
    return "n/a" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{nd}f}"


def _ms(folds, k):
    m, s = R.mean_sd(folds, k)
    return f"{_p(m)} ± {_p(s)}"


def _plot_style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#cccccc")
    ax.tick_params(colors="#666666", labelsize=9)
    ax.grid(color="#eeeeee")
    ax.set_axisbelow(True)


def reliability_plot(tier: str, rel: dict) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(5.2, 4.6), dpi=150)
    ax.plot([0, 1], [0, 1], color="#cccccc", linewidth=1)
    for k, col in (("raw", "#f47230"), ("calibrated", "#257de0")):
        pts = [(b["mean_predicted"], b["observed"]) for b in rel[k] if b["n"]]
        if pts:
            ax.plot(*zip(*pts), marker="o", markersize=6, linewidth=2, color=col, label=k)
    _plot_style(ax)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.set_xlabel("mean predicted change risk (bin)", color="#666666", fontsize=9)
    ax.set_ylabel("observed change rate", color="#666666", fontsize=9)
    ax.set_title(f"TIER_{tier}: change-risk reliability (outer folds)", color="#191919", fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    name = f"tier_{tier.lower()}_reliability.png"
    fig.savefig(R.FIGS / name, facecolor="white")
    plt.close(fig)
    return name


def importance_plot(tier: str, imp: dict) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    items = list(imp.items())[:15][::-1]
    fig, ax = plt.subplots(figsize=(7, 5), dpi=150)
    ax.barh([k for k, _ in items], [v for _, v in items], color="#257de0", height=0.7)
    _plot_style(ax)
    ax.set_xlabel("mean drop in macro-F1 when permuted (outer folds)", color="#666666", fontsize=9)
    ax.set_title(f"TIER_{tier}: permutation importance (top 15)", color="#191919", fontsize=11, loc="left")
    fig.tight_layout()
    name = f"tier_{tier.lower()}_permutation_importance.png"
    fig.savefig(R.FIGS / name, facecolor="white")
    plt.close(fig)
    return name


def cv_table(cand: dict, base: dict, crit_n: int) -> str:
    lines = ["| model | macro-F1 | bal. acc | accuracy | Critical rec. | O-E rec. | change P | change R | change PR-AUC "
             "| Brier raw | Brier cal. |", "|" + "---|" * 11]
    groups = [(b, [f for f in base["folds"] if f["model"] == b]) for b in R.L3.BASELINES] + \
             [(c, r["folds"]) for c, r in cand.items()]
    for name, fs in groups:
        ch_n = sum(f["change_true"] for f in fs)
        crit = _ms(fs, "recall_Critical") if crit_n == 0 or crit_n >= R.MIN_CRITICAL else f"n < {R.MIN_CRITICAL}"
        ch = [(_ms(fs, k) if ch_n >= R.MIN_CHANGES else f"n < {R.MIN_CHANGES}")
              for k in ("change_precision", "change_recall", "change_pr_auc")]
        br = [_ms(fs, k) if k in fs[0] else "" for k in ("brier_raw", "brier_calibrated")]
        lines.append(f"| {name} | {_ms(fs, 'macro_f1')} | {_ms(fs, 'balanced_accuracy')} | {_ms(fs, 'accuracy')} | "
                     f"{crit} | {_ms(fs, 'recall_Over-Exploited')} | {' | '.join(ch)} | {' | '.join(br)} |")
    return "\n".join(lines)


def test_table(models: dict, n_crit: int, n_change: int) -> str:
    lines = ["| model | n | accuracy | macro-F1 | bal. acc | Critical rec. | O-E rec. | change P | change R | "
             "change PR-AUC |", "|" + "---|" * 10]
    for name, s in models.items():
        crit = _p(s["recall_Critical"]) if n_crit >= R.MIN_CRITICAL else f"n < {R.MIN_CRITICAL}"
        ch = [_p(s[k]) if n_change >= R.MIN_CHANGES else f"n < {R.MIN_CHANGES}"
              for k in ("change_precision", "change_recall", "change_pr_auc")]
        lines.append(f"| {name} | {s['n']} | {_p(s['accuracy'])} | {_p(s['macro_f1'])} | {_p(s['balanced_accuracy'])} "
                     f"| {crit} | {_p(s['recall_Over-Exploited'])} | {' | '.join(ch)} |")
    return "\n".join(lines)


def write() -> None:
    R.FIGS.mkdir(parents=True, exist_ok=True)
    sel = R.load_selection()
    exp = json.loads(R.EXPLAIN.read_text(encoding="utf-8")) if R.EXPLAIN.exists() else {}
    test = json.loads(R.TEST.read_text(encoding="utf-8")) if R.TEST.exists() else None
    md = ["# ALL-INDIA Level 4: improve, validate and test once", "",
          f"Rule: `reports/allindia_l4_selection_rule.md` (code `{sel['code_sha256'][:12]}`). Selection: "
          "`reports/allindia_l4_selection.json`. Nested CV: outer 5 / inner 3 folds grouped by district, target years "
          "2022–2024, tiers separate. Metrics are the mean ± sd over outer folds.", ""]
    mrows, crows = [], []
    info = json.loads((R.L3.OUT / "run_info.json").read_text(encoding="utf-8"))     # development class counts
    for tier in R.TIERS:
        cand, base = R.load_cv(tier)
        st = sel["tiers"][tier]
        md += [f"## TIER_{tier}", "", "### Nested CV (development, 2022–2024)", "", cv_table(cand, base, info[f"TIER_{tier}"]["classes"].get("Critical", 0)), "",
               f"Ranking: {', '.join(st['ranking'])}. Best candidate **{st['best_candidate']}** "
               f"({_p(st['candidates'][st['best_candidate']]['macro_f1'])}) vs persistence "
               f"{_p(st['baselines_macro_f1']['persistence'])} and SoE-trend rule "
               f"{_p(st['baselines_macro_f1']['soe_trend_rule'])} → selected **{st['selected']}**.", ""]
        for name, fs in [(b, [f for f in base["folds"] if f["model"] == b]) for b in R.L3.BASELINES] + \
                        [(c, r["folds"]) for c, r in cand.items()]:
            for f in fs:
                for k, v in f.items():
                    if k not in ("fold", "model", "best_params", "calibration") and not isinstance(v, dict):
                        mrows.append((tier, "cv", "development", name, "fold", f["fold"], k, v))
        e = exp.get(tier)
        if e:
            fig_r, fig_i = reliability_plot(tier, e["reliability"]), importance_plot(tier, e["permutation_importance"])
            sp = e["state_prediction"]
            md += [f"### Explainability ({e['candidate']}, development rows)", "",
                   f"![importance](figures/allindia_l4/{fig_i})", "",
                   f"![reliability](figures/allindia_l4/{fig_r})", "",
                   f"State-prediction check: balanced accuracy {_p(sp.get('balanced_accuracy'))} predicting the state "
                   f"from the predictors without `state_categorical` ({sp['states']} states; chance "
                   f"{_p(sp.get('chance'))}).", "",
                   "Confusion matrix, tier (rows = true, columns = predicted; Safe, Semi-Critical, Critical, "
                   "Over-Exploited):", "", "| true \\ pred | " + " | ".join(R.CLASSES) + " |", "|---|---|---|---|---|"]
            md += [f"| {c} | " + " | ".join(str(x) for x in row) + " |"
                   for c, row in zip(R.CLASSES, e["confusion"]["tier"])]
            for scope, m in e["confusion"].items():
                for c, row in zip(R.CLASSES, m):
                    crows.append([tier, e["candidate"], scope, c] + row)
            md += ["", "Per-state confusion matrices: `reports/allindia_l4_confusion.csv`.", "",
                   "20 worst out-of-fold errors (largest class distance, then highest confidence):", "",
                   "| row_id | state | T | true | predicted | prior | confidence |", "|---|---|---|---|---|---|---|"]
            md += [f"| {w['row_id']} | {w['state']} | {w['target_year']} | {w['true']} | {w['predicted']} | "
                   f"{w['prior']} | {w['confidence']} |" for w in e["worst_errors"]]
            md.append("")
        if test:
            t = test["tiers"][tier]
            md += [f"### One-shot 2025 test (selected: {t['selected']}; fit rows {t['fit_rows']} "
                   f"by year {t['fit_rows_by_year']})", ""]
            for grp, label in (("sealed", "SEALED 2025 (the test)"), ("seen_once_MP_OD_RJ", "MP/OD/RJ 2025 — seen once")):
                g = t.get(grp)
                if not g:
                    continue
                models = g["models"]
                n_change = int(models["persistence"]["change_true"])
                md += [f"**{label}** — {g['n']} rows, classes {g['classes']}", "",
                       test_table(models, g["classes"].get("Critical", 0), n_change), ""]
                for name, s in models.items():
                    for k, v in s.items():
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            mrows.append((tier, "test", grp, name, "overall", "", k, v))
                    for c, d in s["per_class"].items():
                        for k in ("precision", "recall", "support"):
                            mrows.append((tier, "test", grp, name, "class", c, k, d[k]))
                    for stt, d in s["per_state"].items():
                        for k, v in d.items():
                            mrows.append((tier, "test", grp, name, "state", stt, k, v))
                md += ["Per-state and per-class test metrics: `reports/allindia_l4_metrics.csv` (stage = test).", ""]
    if not test:
        md += ["The one-shot 2025 test has not been run.", ""]
    with open(R.METRICS, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tier", "stage", "group", "model", "scope", "scope_value", "metric", "value"])
        w.writerows([*r[:7], "" if r[7] is None or (isinstance(r[7], float) and np.isnan(r[7])) else r[7]]
                    for r in mrows)
    with open(CONF, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tier", "candidate", "scope", "true"] + [f"pred_{c}" for c in R.CLASSES])
        w.writerows(crows)
    R.RESULTS_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(R.RESULTS_MD)
