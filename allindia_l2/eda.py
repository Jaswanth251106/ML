"""ALL-INDIA Level 2 EDA: reports/allindia_l2_eda.md + PNG charts from the built release (read-only on it).
    .venv_ml\\Scripts\\python.exe -B -m allindia_l2.eda
"""
from __future__ import annotations

import csv
import gzip
import json
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from allindia_l2 import build, rules  # noqa: E402

REPORT = build.ROOT / "reports/allindia_l2_eda.md"
FIG = build.ROOT / "reports/allindia_l2"
CLASS_COLORS = ("#84b9f3", "#338ced", "#1b64be", "#0e3d7e")       # ordinal blue ramp 250/400/550/700
TEXT, TEXT2 = "#191919", "#666666"


def _read(name: str) -> list[dict]:
    with gzip.open(build.OUT / name, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#cccccc")
    ax.tick_params(colors=TEXT2, labelsize=9)
    ax.grid(axis="x", color="#eeeeee", linewidth=0.8)
    ax.set_axisbelow(True)


def chart_classes(rows: list[dict]) -> str:
    keys = [(t, y) for t in rules.TIERS for y in rules.TARGET_YEARS]
    cnt = Counter((r["tier"], int(r["target_year"]), r["official_category"]) for r in rows)
    fig, ax = plt.subplots(figsize=(8, 5.2), dpi=150)
    labels = [f"Tier {t}  {y}" for t, y in keys][::-1]
    left = [0.0] * len(keys)
    for cls, col in zip(rules.FOUR, CLASS_COLORS):
        vals = []
        for t, y in keys[::-1]:
            n = sum(cnt[(t, y, c)] for c in rules.FOUR)
            vals.append(100 * cnt[(t, y, cls)] / n if n else 0)
        ax.barh(labels, vals, left=left, color=col, edgecolor="white", linewidth=2, height=0.7, label=cls)
        left = [a + b for a, b in zip(left, vals)]
    _style(ax)
    ax.set_xlim(0, 100)
    ax.set_xlabel("share of four-class rows (%)", color=TEXT2, fontsize=9)
    ax.set_title("Official category mix by tier and target year (Saline excluded)", color=TEXT, fontsize=11, loc="left")
    ax.legend(ncol=4, frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0, -0.1))
    fig.tight_layout()
    p = FIG / "class_mix_by_tier_year.png"
    fig.savefig(p, facecolor="white")
    plt.close(fig)
    return p.name


def chart_stations(qa: list[dict]) -> str:
    c = Counter(q["filed_state"] for q in qa if q["station_status"] == "ASSIGNED")
    items = sorted(c.items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(8, max(3, 0.24 * len(items) + 1)), dpi=150)
    ax.barh([k for k, _ in items], [v for _, v in items], color="#257de0", height=0.7)
    for i, (_, v) in enumerate(items):
        ax.text(v, i, f" {v:,}", va="center", fontsize=8, color=TEXT2)
    _style(ax)
    ax.set_xlabel("GWL stations assigned to a certified unit polygon", color=TEXT2, fontsize=9)
    ax.set_title("Stations matched to certified polygons, by state", color=TEXT, fontsize=11, loc="left")
    fig.tight_layout()
    p = FIG / "stations_assigned_by_state.png"
    fig.savefig(p, facecolor="white")
    plt.close(fig)
    return p.name


def _table(head: list[str], body: list[list]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] +
                     ["| " + " | ".join(str(x) for x in r) + " |" for r in body])


def main() -> int:
    man = json.loads((build.OUT / "manifest.json").read_text(encoding="utf-8"))
    rows = [r for t in rules.TIERS for r in _read(f"TIER_{t}.csv.gz")]
    trans = _read("TRANSITIONS.csv.gz")
    qa = _read("station_qa.csv.gz")
    FIG.mkdir(parents=True, exist_ok=True)
    f1, f2 = chart_classes(rows), chart_stations(qa)

    ty = Counter((r["tier"], r["target_year"]) for r in rows)
    t1 = [[t] + [ty[(t, str(y))] for y in rules.TARGET_YEARS] + [sum(ty[(t, str(y))] for y in rules.TARGET_YEARS)]
          for t in rules.TIERS]
    cls = Counter((r["tier"], r["official_category"]) for r in rows)
    t2 = [[t] + [cls[(t, c)] for c in rules.FOUR + ("Saline",)] for t in rules.TIERS]
    reg = Counter()
    with open(build.REGISTRY, encoding="utf-8", newline="") as f:
        for g in csv.DictReader(f):
            reg[(g["tier"], g["downgrade_reason"].split(":")[0] or "(state tier kept)")] += 1
    t3 = [[a, b, n] for (a, b), n in sorted(reg.items())]
    st = defaultdict(Counter)
    for q in qa:
        st[q["filed_state"]][q["station_status"]] += 1
    statuses = sorted({s for c in st.values() for s in c})
    t4 = [[s] + [st[s][x] for x in statuses] for s in sorted(st)]
    feat = defaultdict(Counter)
    for r in rows:
        k = (r["tier"], r["target_year"])
        feat[k]["rows"] += 1
        feat[k]["gwl"] += bool(r["gwl_manual_window_median_depth_m"] or r["gwl_telemetric_window_median_depth_m"])
        feat[k]["imd"] += bool(r["imd_water_year_total_mm"])
        feat[k]["prior"] += r["prior_published_category"] != "MISSING"
        feat[k]["prior_soe"] += bool(r["prior_published_soe_pct"])
        feat[k]["near"] += rules.near_boundary(build._f(r["prior_published_soe_pct"]))
        feat[k]["sealed"] += r["holdout_status"] == "SEALED"
    t5 = [[t, y] + [feat[(t, str(y))][c] for c in ("rows", "gwl", "imd", "prior", "prior_soe", "near", "sealed")]
          for t in rules.TIERS for y in rules.TARGET_YEARS]
    tc = Counter((x["prior_year"], x["next_year"], x["link_method"], x["changed"], x["direction"]) for x in trans)
    t6 = [list(k) + [n] for k, n in sorted(tc.items())]

    md = f"""# ALL-INDIA Level 2: dataset EDA

Release `{build.RELEASE}`, built {man['generated_utc']} (status {man['status']}). No model was trained.
Source: `data/processed/allindia/{build.RELEASE}/` and `data/processed/allindia/unit_registry.csv`.
Tiers A, B and C are separate datasets and are never pooled. 2025 rows outside MP/OD/RJ are SEALED: their
counts appear here only as row counts and class totals.

## 1. Rows by tier and target year

{_table(["tier"] + [str(y) for y in rules.TARGET_YEARS] + ["total"], t1)}

## 2. Official category by tier (all target years)

{_table(["tier"] + list(rules.FOUR) + ["Saline"], t2)}

![class mix]({FIG.name}/{f1})

## 3. Unit registry: tiers and downgrade reasons (all assessment years)

{_table(["tier", "reason", "unit-years"], t3)}

## 4. GWL stations by state and status

{_table(["state"] + statuses, t4)}

![stations]({FIG.name}/{f2})

## 5. Feature coverage, priors and near-boundary rows

`gwl` = a manual or telemetric window-median depth exists; `imd` = water-year rainfall exists; `near` = prior SoE
within {rules.NEAR_POINTS:g} points of 70/90/100.

{_table(["tier", "T", "rows", "gwl", "imd", "prior", "prior SoE", "near", "SEALED"], t5)}

## 6. Transitions (consecutive official assessments of one unit)

{_table(["prior", "next", "link", "changed", "direction", "pairs"], t6)}

NAME_MATCH_UNVERIFIED pairs link units by state, district and normalised published name without an LGD identity;
use them for descriptive statistics only.
"""
    REPORT.write_text(md, encoding="utf-8")
    print(REPORT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
