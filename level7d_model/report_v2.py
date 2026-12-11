"""Level 7D: reports/level7_results.md from the saved CV, selection, supplement and held-out results.

Every model is shown next to persistence, per year, per state and per class. Critical recall is printed only where
the evaluation set has >= 10 official Critical rows (rule section 4); otherwise "n<10" with the support.
"""
from __future__ import annotations

import json
from pathlib import Path

from level7d_model import model_v2 as M

BASE = ("majority", "state_majority", "persistence")

FINDINGS = """## Key findings (interpretation written after the results; the numbers below are unchanged)

1. **No v2 model adds value over persistence.**
   - The rule selected `random_forest|two_stage|none`: mean outer macro-F1 0.847 against persistence's 0.845. That is a margin of 0.002, with a fold sd of about 0.09.
   - It passes the rule's "strictly greater" literally, but this is a tie.
   - Where a prior exists, the model reproduces it. In development it predicted 3 changes, none correct, and found 0 of 13 real changes.
   - Its whole development edge comes from the 2022 rows, which have no prior (macro-F1 0.43 vs 0.22).
2. **The 2024 backtest cannot evaluate a prior-based model.**
   - Its fit rows are the 146 rows of 2022, the only rows posted by C(2024). Every one of them has `prior_published_category = MISSING`.
   - So in training the prior is a constant, and all nominal and ordinal models fall to about the state-majority level.
3. **Two-stage defect, found only in the backtest.**
   - With no fit rows that have a prior, `TwoStageClassifier` falls back to "always CHANGE".
   - It therefore never predicts the prior, and all four two-stage models score about 0 on 2024.
   - This is an implementation defect. A neutral fallback, such as using stage 2 alone, would avoid it.
   - Under the rule it cannot be fixed or re-run on these results. Any corrected run must be labelled post hoc.
4. **2025 (previously seen once).** The fit rows (2022 + 2023) do have priors. The selected model's predictions are identical to persistence: macro-F1 0.867, accuracy 0.970, 0 changes predicted.
5. **Rainfall adds nothing measurable**, either with the full window or ending 31 Dec T-2: development mean outer macro-F1 0.853 (full window) and 0.856 (ending Dec T-2) vs 0.847 without rainfall and 0.845 for persistence, with fold sd about 0.09; 2025 identical. Publication dates are not evidenced (ADR-0019 D3).
6. **Kerala.** In 2025 the model and persistence are identical (87 rows). The 2024 Kerala result inherits the two-stage defect.
7. **Real class changes are rare.** Development has 13 changes among 651 MP/OD/RJ rows with a prior; 2024 has 8 among 476, and 2025 has 11 among 362. So little information exists to learn change detection from.

"""


def esc(name):
    return str(name).replace("|", "\\|")


def _f(x, nd=3):
    return "" if x is None else f"{x:.{nd}f}"


def _crit(s):
    sup = s["support|Critical"]
    if sup == 0:
        return "no Critical rows"
    return _f(s["recall|Critical"]) if s["critical_recall_reportable"] else f"n<10 (support {sup})"


def _row(name, s):
    cls = " | ".join(_f(s[f"recall|{c}"]) for c in M.CLASSES)
    return (f"| {esc(name)} | {s['n']} | {_f(s['macro_f1'])} | {_f(s['balanced_accuracy'])} | {_f(s['accuracy'])} | "
            f"{cls} | {_crit(s)} | {_f(s.get('change_precision'))} | {_f(s.get('change_recall'))} |")


HEAD = ("| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | "
        "recall Over-Expl. | Critical recall (rule) | change precision | change recall |\n"
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|")


def _table(entries, key):
    """entries: [(name, breakdown)] -> one markdown table for breakdown[key] (skips names lacking the key)."""
    lines = [HEAD]
    for name, b in entries:
        if key in b:
            lines.append(_row(name, b[key]))
    return "\n".join(lines)


def _keys(b):
    return [k for k in b if k != "all"]


def write() -> Path:
    base, cands = M.load_cv()
    sel = M.load_selection()
    bl = base["baselines"]
    w = []
    a = w.append
    a("# Level 7 results: v2 models with prior_published_category (Level 7D)\n")
    a(f"- Rule: `reports/level7_selection_rule.md` (sha256 `{sel['rule_sha256']}`), committed before training.")
    a(f"- Code sha256 (pinned): `{sel['code_sha256']}`; Level 7C table sha256 `{sel['table_sha256']}`.")
    a(f"- **Selected by the rule: `{sel['selected']}`** (best-ranked candidate: `{sel['best_ranked']}`). "
      f"Persistence mean outer macro-F1: {_f(sel['persistence_mean_macro_f1'])}.")
    a("- Main rows: Madhya Pradesh, Odisha, Rajasthan. Kerala is reported separately (Level 8A is not approved).")
    a("- Critical recall is printed only when the evaluation set has at least 10 official Critical rows.\n")
    a(FINDINGS)
    a("## 1. Development: nested CV, district-grouped, target years 2022-2024\n")
    a("Mean over the 5 outer folds (the rule's metric) next to persistence:\n")
    a("| model | mean macro-F1 | sd | mean bal. acc. | beats persistence |\n|---|---:|---:|---:|---|")
    import statistics
    for n in BASE:
        v = [f["scores"]["macro_f1"] for f in bl[n]["folds"]]
        a(f"| {n} | {_f(statistics.fmean(v))} | {_f(statistics.stdev(v))} | "
          f"{_f(M.fold_mean(bl[n], 'balanced_accuracy'))} | |")
    for t in sel["candidates"]:
        v = [f["scores"]["macro_f1"] for f in cands[t["candidate"]]["folds"]]
        mark = " **(selected)**" if t["candidate"] == sel["selected"] else ""
        a(f"| {esc(t['candidate'])}{mark} | {_f(t['mean_macro_f1'])} | {_f(statistics.stdev(v))} | "
          f"{_f(t['mean_balanced_accuracy'])} | {t['beats_persistence']} |")
    entries = [(n, bl[n]["pooled"]) for n in BASE] + [(c, cands[c]["pooled"]) for c in cands]
    a("\nPooled out-of-fold predictions, all development rows:\n")
    a(_table(entries, "all"))
    for k in _keys(bl["persistence"]["pooled"]):
        a(f"\n### Development, {k.replace('=', ' ')}\n")
        a(_table(entries, k))
    # supplements
    a("\n## 2. Development supplements for the focus candidate\n")
    for name in M.variants():
        p = M.SUPP / f"{name}.json"
        if not p.exists():
            a(f"- `{name}`: NOT RUN"); continue
        r = json.loads(p.read_text(encoding="utf-8"))
        a(f"\n### {name}: `{r['candidate']}`, {len(r['candidate_ids'])} rows, "
          f"mean outer macro-F1 {_f(M.fold_mean(r))} (persistence {_f(M.fold_mean(r['baselines']['persistence']))})\n")
        e = [(n, r["baselines"][n]["pooled"]) for n in BASE] + [(r["candidate"], r["pooled"])]
        for k in ["all"] + _keys(r["pooled"]):
            a(f"\n{k}:\n")
            a(_table(e, k))
    # held-out
    a("\n## 3. Held-out years\n")
    if not M.BACKTEST.exists():
        a("NOT RUN.")
    else:
        bt = json.loads(M.BACKTEST.read_text(encoding="utf-8"))
        for y, o in bt["years"].items():
            a(f"\n### {y}: {o['label']}\n")
            a(f"Fit rows {o['fit_rows']} (by year {o['fit_rows_by_year']}); test rows {o['test_rows']}, "
              f"classes {o['test_classes']}.\n")
            e = [(n, o["results"][n]["breakdown"]) for n in BASE] + \
                [(c, o["results"][c]["breakdown"]) for c in o["results"] if c not in BASE]
            for k in ["all"] + _keys(o["results"]["persistence"]["breakdown"]):
                a(f"\n{k}:\n")
                a(_table(e, k))
            for name, r in o["supplement"].items():
                a(f"\n#### {y} supplement {name} (`{bt['focus_candidate']}`), fit {r['fit_rows']}, "
                  f"test {r['test_rows']}\n")
                e = [(n, r["baselines"][n]["breakdown"]) for n in BASE] + [(bt["focus_candidate"], r["breakdown"])]
                for k in ["all"] + _keys(r["breakdown"]):
                    a(f"\n{k}:\n")
                    a(_table(e, k))
    M.RESULTS_MD.write_text("\n".join(w) + "\n", encoding="utf-8")
    return M.RESULTS_MD
