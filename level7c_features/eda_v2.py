"""Level 7C: exploratory data analysis of the v2 H12 feature tables. Descriptive only: no model is trained.

    .venv_ml\\Scripts\\python.exe -m level7c_features.eda_v2

Writes reports/level7c_features_v2_eda.md and small CSVs under data/audit/level7c/eda/ (never overwrites the report:
a second run writes it only if absent; the CSVs are regenerated deterministically from the hashed release).
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "level7c_features_v2_20261211"
REL = ROOT / "data/processed/h12" / RELEASE
EDA = ROOT / "data/audit/level7c/eda"
REPORT = ROOT / "reports/level7c_features_v2_eda.md"
CLASSES = ["Safe", "Semi-Critical", "Critical", "Over-Exploited"]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def md(df: pd.DataFrame, floatfmt: str = "{:.3g}") -> str:
    df = df.copy()
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join([df.index.name or ""] + cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for i, r in df.iterrows():
        cells = []
        for v in r.values:
            if isinstance(v, (float, np.floating)):
                cells.append("" if np.isnan(v) else floatfmt.format(v))
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join([str(i)] + cells) + " |")
    return "\n".join(lines)


def main() -> int:
    man = json.loads((REL / "manifest.json").read_text(encoding="utf-8"))
    tabs = {}
    for name, t in man["tables"].items():
        sub = REL / name
        dm = json.loads((sub / "manifest.json").read_text(encoding="utf-8"))
        p = sub / dm["file"]
        if sha256(p) != dm["sha256"]:
            raise RuntimeError(f"{p} does not match its manifest")
        tabs[name] = (pd.read_csv(p, dtype={"block_lgd": str, "district_lgd_code": str}, keep_default_na=False,
                                  na_values=[""]), dm)
    dic = pd.read_csv(REL / "h12_feature_dictionary_v2.csv", keep_default_na=False)
    df, dm = tabs["GWL_IMD_PRIMARY"]
    EDA.mkdir(parents=True, exist_ok=True)
    out = []
    w = out.append
    w("# Level 7C: v2 H12 feature tables: exploratory data analysis\n")
    w(f"Release `{RELEASE}` (status {man['status']}). Descriptive statistics only: **no model was trained**. "
      "All numbers come from the hashed release files; the 2025 rows are the sealed Level 4 test year and are "
      "described here only as counts and missingness, never used to select features.\n")
    for name, (t, m) in tabs.items():
        w(f"- `{name}`: {len(t)} rows, {len(m['predictors'])} predictors, sha256 `{m['sha256']}`")
    w("")
    # 1. rows and classes
    rc = pd.crosstab([df["state"], df["target_year"]], df["official_category"]).reindex(columns=CLASSES, fill_value=0)
    rc["total"] = rc.sum(axis=1)
    rc.to_csv(EDA / "rows_by_state_year_class.csv")
    rc2 = rc.copy()
    rc2.index = [f"{s} {y}" for s, y in rc2.index]
    rc2.index.name = "state year"
    w("## 1. Rows and classes by state and year\n")
    w(md(rc2, "{:.0f}"))
    w(f"\nTotal: {len(df)} rows; classes {df['official_category'].value_counts().reindex(CLASSES).fillna(0).astype(int).to_dict()}.\n")
    # 2. missingness
    preds = dm["predictors"]
    extra = dm["pending_availability_columns"] + dm["adr_blocked_columns"]
    miss = df.groupby("target_year")[preds + extra].apply(lambda g: g.isna().mean()).T
    miss.index.name = "column"
    miss.to_csv(EDA / "missingness_by_year.csv")
    w("## 2. Missing share per column and target year (GWL_IMD_PRIMARY)\n")
    w("Predictors first, then the IMD columns pending availability and the ADR-blocked `years_since_prior`. "
      "`prior_published_category` = MISSING is a category, not a missing value; see section 4.\n")
    w(md(miss, "{:.2f}"))
    w("")
    # 3. summaries by class (2022-2024 only: 2025 sealed)
    num = [c for c in preds + extra if c in df and pd.api.types.is_numeric_dtype(df[c])]
    dev = df[df["target_year"] <= 2024]
    summ = dev.groupby("official_category")[num].median().reindex(CLASSES).T
    summ.index.name = "column (median, T<=2024)"
    summ.to_csv(EDA / "median_by_class_2022_2024.csv")
    w("## 3. Median of each numeric column by class (T = 2022-2024; 2025 excluded)\n")
    w(md(summ))
    w("")
    # 4. prior coverage
    pc = pd.crosstab([df["state"], df["target_year"]], df["prior_published_category"])
    pc.to_csv(EDA / "prior_coverage.csv")
    pc.index = [f"{s} {y}" for s, y in pc.index]
    pc.index.name = "state year"
    w("## 4. prior_published_category coverage (ADR-0019 D1, approved dates)\n")
    w(md(pc, "{:.0f}"))
    tr = pd.crosstab(dev["prior_published_category"], dev["official_category"]).reindex(columns=CLASSES, fill_value=0)
    tr.to_csv(EDA / "prior_vs_class_2022_2024.csv")
    tr.index.name = "prior \\ class (T<=2024)"
    w("\nPrior vs current class (T <= 2024):\n")
    w(md(tr, "{:.0f}"))
    w("")
    # 5. correlations
    cn = [c for c in num if c in preds and dev[c].notna().sum() >= 30]
    cor = dev[cn].corr(method="spearman", min_periods=30)
    cor.to_csv(EDA / "spearman_predictors_2022_2024.csv")
    pairs = []
    for i, a in enumerate(cn):
        for b in cn[i + 1:]:
            v = cor.loc[a, b]
            if not np.isnan(v) and abs(v) >= 0.8 and not (b == f"{a}_state_year_z" or a == f"{b}_state_year_z"):
                pairs.append((a, b, v))
    w("## 5. Strongly correlated predictor pairs (|Spearman| >= 0.8, T <= 2024, excluding a column and its z-score)\n")
    if pairs:
        p = pd.DataFrame(pairs, columns=["a", "b", "spearman"]).set_index("a")
        w(md(p, "{:.2f}"))
    else:
        w("None.")
    w("\nFull matrix: `data/audit/level7c/eda/spearman_predictors_2022_2024.csv`.\n")
    # 6. static covariate vintage per year
    v = pd.crosstab(df["target_year"], df["worldcover_vintage"].fillna("none"))
    v.to_csv(EDA / "worldcover_vintage_by_year.csv")
    w("## 6. WorldCover vintage used per target year (latest published <= C(T))\n")
    w(md(v, "{:.0f}"))
    w("\nNo WorldCover map was published by C(2022) = 2021-03-31, so 2022 rows have no cropland share.\n")
    # 7. GWL-only table sanity
    go, gm = tabs["GWL_ONLY_SENSITIVITY"]
    same = go["candidate_id"].tolist() == df["candidate_id"].tolist()
    w("## 7. GWL_ONLY_SENSITIVITY\n")
    w(f"Same {len(go)} rows in the same order as GWL_IMD_PRIMARY: {same}. It drops "
      f"{len(set(df.columns) - set(go.columns))} IMD columns and has {len(gm['predictors'])} predictors. "
      "The two tables are never pooled.\n")
    w("## 8. Dictionary roles\n")
    w(md(dic["role"].value_counts().to_frame("columns"), "{:.0f}"))
    w("")
    text = "\n".join(out) + "\n"
    (EDA / "eda_report_copy.md").write_text(text, encoding="utf-8")
    if REPORT.exists():
        print(f"{REPORT} exists; not overwritten (copy in {EDA})")
    else:
        REPORT.write_text(text, encoding="utf-8")
    print(text[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
