# Handoff Report — Level 7B: more data (IMD gridded rainfall, Kerala, attrition)

- **Session:** Claude Code implementation session, 2026-12-11, 16:20–16:45 IST.
- **Authorization:** operator approval of Level 7B, 2026-12-11. Network use was allowed **only** for IMD 0.25° gridded daily rainfall, 2018–2026.
- **Status:** **REVIEW PENDING.** Nothing here is marked COMPLETED. Independent verification by a separate session is required (ADR-0013).
- **No model was trained and no feature table was written.** This level produces data and count tables only.
- **Nothing committed.** `MILESTONES.md` and `config/project.json` were not edited (single-writer rule; Level 7A owns them).

## 1. Summary

### Rainfall
- IMD 0.25° yearly rainfall binaries are archived for **2018–2025**, each with SHA-256.
  - That took 8 paced requests (one every ≥ 30 s) plus one read of the download page.
  - **2026 is not offered by IMD yet** (the download form lists up to 2025), so no request was sent for it.
- **Daily block rainfall** is built for **1,513 BLOCK polygons** (2017 vintage), by area-weighting the grid cells:

  | State | Blocks |
  |---|---:|
  | Madhya Pradesh | 313 |
  | Odisha | 314 |
  | Rajasthan | 347 |
  | Tamil Nadu | 387 |
  | Kerala | 152 |

  - It is a **new source, `IMD_RF25_GRIDDED`**, in its own release folder. It is never merged with India-WRIS station rainfall.
  - Every block has IMD values on every day from 2018 to 2025.

### Kerala
- **All 416 certified Kerala BLOCK rows** (104 blocks × 2022–2025) are in the H12 pipeline under the **unchanged Step 4 gates**.
- **297 of them pass the groundwater (GWL) gate.**
- Kerala has **no Over-Exploited** label. It adds 7 Critical rows (Critical is **no longer all Rajasthan**) and 42 Semi-Critical rows.

### Tamil Nadu
- **No official taluk or firka polygon source exists**, in the project or among the sources M7 checked. TN stays out of Tier A (§5).

### Attrition: IMD replacing the station gate
The **IMD gate never removes a row**, so GWL + IMD = GWL-only. In the three original states that gives **1,165 rows instead of 233** (PRIMARY, 5.0×). The MANUAL_GE2 variant gives **1,354 instead of 367** (3.7×). With Kerala: 1,462 and 1,658.

### Reproduction checks
- Every MP, Odisha and Rajasthan candidate row equals the Step 4 dry-run manifest **on every field** (0 differences).
- All 59,999 GWL station-windows, Kerala included, equal the pinned v3 eligibility file (0 differences).

## 2. Results

### 2.1 IMD download (`data/raw/imd_gridded_rainfall/rf25_binary/`)

| Year | Bytes | SHA-256 |
|---|---:|---|
| 2018 | 25,425,900 | `78ae7418…ad18c33` |
| 2019 | 25,425,900 | `dfb71418…c9733f3f` |
| 2020 | 25,495,560 | `e1953276…2e46ff` |
| 2021 | 25,425,900 | `7f5128e8…2a678` |
| 2022 | 25,425,900 | `9cd16546…fbb3e` |
| 2023 | 25,425,900 | `f308b916…800ced` |
| 2024 | 25,495,560 | `09d3c89a…495601` |
| 2025 | 25,425,900 | `b4fa5ffb…611d` |
| 2026 | — | not offered by the source; recorded as `NOT_OFFERED_BY_SOURCE` with no request |

- **Request:** HTTP POST to `https://www.imdpune.gov.in/cmpg/Griddata/rainfall.php` with `rain=<year>`. This is the page's own download form.
  - Every response was HTTP 200 `application/octet-stream`, with filename `Rainfall/ind<year>_rfp25.grd`.
  - No redirect left the allowed hosts.
- **Format** (from the source page): float32, 365/366 records, each 135 × 129 values. Longitude 66.5–100.0 E varies fastest; latitude runs 6.5–38.5 N, south to north. Unit mm; missing value −999.
- **Validation of every file before archiving:**
  - exact byte size;
  - no negative non-missing values;
  - a plausible maximum (≤ 534 mm/day in 2018);
  - **4,964 land cells**, the documented IMD count, identical in all 8 years;
  - orientation probes: 23 N 78 E has data, 15 N 67 E (Arabian Sea) is missing.
- **Archive rules:** write to `.part`, validate, rename. An existing file is never overwritten.
  - Every attempt is logged in `download_manifest.jsonl`.
  - The plan, with scope, pacing and allowed hosts, was written before the first request: `config/level7b_imd_collection_plan.json`.
- **No `imdlib` installed:** the format is read with numpy, so there is **no new dependency**.

### 2.2 Block rainfall (`data/processed/rainfall_imd_gridded/level7b_imd_rf25_block_daily_v1/`, 18 MB)

- **Method:**
  - Each block's weight for a 0.25° cell is the area of the block inside that cell, in degree², times the cosine of the cell-centre latitude.
  - Block rainfall on a day is the weighted mean over the cells that have a value that day.
  - A day with no valid cell gets an empty value, never zero. None occurred.
  - `valid_area_fraction` is recorded per block-day.
- **Polygons:**
  - MP, Odisha, Rajasthan and Tamil Nadu: the Step 4 layer `bm_block_2017_4326.geojson`.
  - Kerala: `nationwide/boundaries/BM_BLOCK_2017/Kerala.geojson`, the layer its 104 units were certified against.
  - 6 invalid polygons were repaired with `shapely.make_valid` and are listed in the manifest. They are 5 in MP/OD/RJ and 1 in Kerala.
- **Sanity checks:**
  - Summed block areas: MP 309,654 km², OD 156,341, RJ 343,593, TN 130,824, KL 39,115. These are close to the official state areas.
  - Median 2022 block totals: RJ 748 mm, MP 1,292, OD 1,433, TN 1,114, KL 2,948.
- **Coastal blocks:** 37 coastal blocks (Odisha, Tamil Nadu) have less than 90 % of their area covered by IMD land cells. The minimum is 0.137 in Tamil Nadu.
  - Their value is the mean of the land cells.
  - Rows below 50 % are flagged `IMD_PARTIAL_LAND_COVER`. **7 such rows** are in GWL + IMD.
- **Files:**
  - `block_registry.csv`;
  - `block_cell_weights.csv.gz`;
  - `daily/state=<S>/imd_block_daily_<year>.csv.gz` (40 files, 4.38 M rows);
  - `manifest.json` (`b49cb7c4…`), which lists every input and output SHA-256 and `never_mix_with`.

### 2.3 Kerala labels (derived file, Step 2 v2 not edited)

`data/processed/groundwater_labels/level7b_kerala_scope_v1/step2_v2_plus_kerala_label_candidates.csv` (`95d4adde…`) is the pinned Step 2 v2 file with these changes:

- **Kerala rows whose only reason was `OUTSIDE_PILOT_SCOPE(Kerala)` (416):**
  - eligibility becomes YES;
  - `polygon_vintage` "2017 (LGD 2017 block boundaries)" becomes "2017", the value Step 4 tests for.
- **The other 192 Kerala rows** keep their boundary reasons and stay ineligible.
- **Kept for audit:** the original values, in `*_step2_v2` columns.
- **Every other state's rows have unchanged values:** 0 rows changed.

The unchanged Step 4 code (`offline_followup/step4_h12_dataset.py`) then ran with MP, Odisha, Rajasthan and Kerala. Kerala needs two inputs that the four-state files lack:

- **Block polygons:** the nationwide Kerala 2017 layer, 152 polygons.
- **A state polygon, used for station location QA only:** the union of the 14 Bharat Maps *current* district polygons of Kerala. The union is one polygon, with Mahé (7.5 km²) left as a hole.

**Kerala GWL station location QA:**

| Location result | Stations |
|---|---:|
| Located and assigned to a block | 2,652 |
| Coordinates 0/0 | 102 |
| Outside the state polygon but near its boundary | 13 |
| Outside every pilot state polygon | 6 |

Kerala has no station rainfall in v3, so its station-gated counts are 0 by construction.

### 2.4 Totals, compared with the Step 4 / Level 2 reference (233 / 1,165 / 367)

The four class columns are Safe / Semi-Critical / Critical / Over-Exploited.

| Design | MP+OD+RJ rows | Classes (MP+OD+RJ) | + Kerala | Classes (4 states) | Blocks / districts (4 states) |
|---|---:|---|---:|---|---|
| valid geography | 2,183 | 1,547 / 220 / 46 / 370 | 2,599 | 1,892 / 283 / 54 / 370 | 651 / 110 |
| **PRIMARY** (GWL + station RF ≥ 90 %) | **233** (= ref) | 78 / 17 / 12 / 126 | 233 | same | 130 / 62 |
| **GWL-only** | **1,165** (= ref) | 854 / 100 / 22 / 189 | 1,462 | 1,102 / 142 / 29 / 189 | 593 / 109 |
| **GWL + IMD** | **1,165** | 854 / 100 / 22 / 189 | **1,462** | 1,102 / 142 / 29 / 189 | 593 / 109 |
| **MANUAL_GE2** (station RF) | **367** (= ref) | 90 / 26 / 23 / 228 | 367 | same | 146 / 62 |
| **MANUAL_GE2 + IMD** | **1,354** | 886 / 109 / 36 / 323 | **1,658** | 1,140 / 152 / 43 / 323 | 618 / 109 |

**Why the IMD gate never binds:** IMD has a value for every block on every day of every window, so `days ≥ 90 %` always holds. The only thing that stops a block-year in GWL + IMD is the GWL gate.

**Abstention reasons after geography, GWL + IMD (all states, all years):**
- the four-reading seasonal gate (most rows);
- no valid station in the block-window;
- a few sign-restriction failures.

The per-row reasons are in the candidate manifest (`gwl_imd_abstention_reason`).

### 2.5 Rows per state × year × class (Safe / Semi-Critical / Critical / Over-Exploited = total)

**GWL + IMD.** Identical to GWL-only, row for row.

| State | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|
| Madhya Pradesh | 8/0/0/2 = 10 | 16/0/0/1 = 17 | 157/40/4/21 = 222 | 87/26/3/15 = 131 |
| Odisha | 110/2/0/0 = 112 | 121/4/0/0 = 125 | 188/5/0/0 = 193 | 163/6/0/0 = 169 |
| Rajasthan | 0/0/2/22 = 24 | 0/2/2/34 = 38 | 2/6/6/48 = 62 | 2/9/5/46 = 62 |
| Kerala | 69/9/2/0 = 80 | 48/8/1/0 = 57 | 58/13/2/0 = 73 | 73/12/2/0 = 87 |

**MANUAL_GE2 + IMD**

| State | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|
| Madhya Pradesh | 9/0/0/4 = 13 | 16/0/0/1 = 17 | 159/40/4/21 = 224 | 87/26/3/15 = 131 |
| Odisha | 110/2/0/0 = 112 | 121/4/0/0 = 125 | 197/5/0/0 = 202 | 171/6/0/0 = 177 |
| Rajasthan | 5/4/6/74 = 89 | 4/6/8/69 = 87 | 4/6/8/71 = 89 | 3/10/7/68 = 88 |
| Kerala | 69/9/2/0 = 80 | 49/8/1/0 = 58 | 63/14/2/0 = 79 | 73/12/2/0 = 87 |

**PRIMARY (station rainfall; reference).**
- Madhya Pradesh: 7 / 8 / 33 / 15.
- Odisha: 7 / 2 / 9 / 0.
- Rajasthan: 21 / 36 / 58 / 37.
- Kerala: 0 in every year.

The full per-class tables, including valid geography and the MANUAL_GE2 station variant, are in `data/audit/level7b/level7b_class_counts_by_state_year.csv`. The attrition stages with block and district counts are in `level7b_attrition_by_state_year.csv`.

**Note on 2025 class counts:** they are label counts, already published in Level 2. No 2025 prediction or score was computed.

### 2.6 What this means for training (counts only)

- **GWL + IMD is the largest design**, at 5× PRIMARY.
  - It has **29 Critical** rows (MP 7, RJ 15, KL 7) instead of 12, all of which were in Rajasthan.
  - The **class and state confound remains**: every Over-Exploited row is in MP or RJ, and Odisha and Kerala are almost all Safe.
- **Rolling-origin backtest fit rows** (rows with target year < held-out year whose label was available by C(held-out)):

  | Held-out year | Step 2 v2 dates | Under ADR-0019 approved dates (2022 labels available 2022-11-09) |
  |---|---|---|
  | 2023 | **0** | **0** |
  | 2024 | 0 | GWL + IMD **226**; MANUAL_GE2 + IMD 294; PRIMARY 35 |
  | 2025 | GWL + IMD 406; MANUAL_GE2 + IMD 523 | same |

  **A 2023 hold-out has no training rows under any approved date:**
  - 2022 labels became available after C(2023) = 2022-03-31;
  - the 2020 labels are not H12 targets.

  The ADR-0019 plan of a rolling-origin backtest on 2023 and 2024 can therefore score only 2024, unless prior-only years are used as targets. That needs a separate decision.

## 3. Files created

| Path | SHA-256 | Purpose |
|---|---|---|
| `config/level7b_imd_collection_plan.json` | `bd802c08…` | Collection plan: scope, pacing, allowed hosts, archive rule (written before the first request) |
| `level7b_more_data/__init__.py` | `20cecbd4…` | Package |
| `level7b_more_data/imd_download.py` | `eb7f0edf…` | Paced IMD downloader with host allowlist, validation, hash, no-overwrite |
| `level7b_more_data/imd_block_rainfall.py` | `eb0649a4…` | Area-weighted daily block rainfall (`.venv_geo`) |
| `level7b_more_data/h12_extension.py` | `aee7dc90…` | Kerala label lift, Step 4 run with Kerala, Step 4 reproduction check, IMD gate, tables |
| `level7b_more_data/tests/test_level7b.py` (+ `__init__.py`) | `f16a2bfc…` | 13 tests (§6) |
| `docs/handoffs/LEVEL7B_MORE_DATA.md` | — | This report |
| `data/raw/imd_gridded_rainfall/rf25_binary/*` (git-ignored) | §2.1 | 8 raw binaries + `download_manifest.jsonl` |
| `data/processed/rainfall_imd_gridded/level7b_imd_rf25_block_daily_v1/*` (git-ignored) | manifest `b49cb7c4…` | Block registry, cell weights, daily block rainfall |
| `data/processed/groundwater_labels/level7b_kerala_scope_v1/*` (git-ignored) | `95d4adde…` / manifest `6d5866e3…` | Derived label file with Kerala in scope |
| `data/audit/level7b/*` (git-ignored) | summary `049033d6…`, candidates `b232c372…`, attrition `acafc705…`, classes `fbbce7a5…` | Candidate manifest (2,599 + ineligible rows), tables, summary |
| `logs/level7b/*` (git-ignored) | — | Download, build and run logs, test logs, network-guard logs |

## 4. Files modified / removed

None. In particular:
- `offline_followup/step4_h12_dataset.py`, the Step 2 v2 file, the H12 datasets, `MILESTONES.md` and `config/project.json` are untouched.
- No file in `data/checkpoints` changed.

## 5. Tamil Nadu: is there a taluk or firka polygon source?

**There is no official, certified source.**

| Candidate | Finding |
|---|---|
| Bharat Maps (the project's polygon source) | Only STATE, DISTRICT and BLOCK 2017 layers. TN BLOCK polygons exist (387, and IMD rainfall is built for them), but TN labels are TALUK (2023+) or FIRKA (2020–2022 and the state reports). Unit types are never converted (ADR-0017, M7). |
| LGD | Taluks exist as sub-district *identities* (231 TN taluks are identity-verified per year), but LGD has no polygons. Firkas have no LGD entity. |
| TNGIS, TN Revenue, Survey of India, Bhuvan, IN-GRES | Checked in M7 (`docs/handoffs/M7_implementation_report.md` §56–60, §82). TNGIS has no public OGC endpoint and restricts republication. The Revenue firka list returns 404. SOI and Bhuvan require registration. IN-GRES is blocked from this network. Not re-checked: Level 7B allows network access to IMD only. |
| Legacy `E:\Aqua` (read-only, only read) | **The nearest thing to a route.** It contains a TN **village** polygon shapefile, `TAMILNADU.shp`: 17,379 polygons, 38 districts. Its embedded metadata gives Survey of India / ORGI `SOI_VT_Poly` lineage, but its title reads "Maharashtra_SoI_updated_V1_4" and its distribution terms are unknown. It also contains a village-to-firka list taken from district PDFs (`data/audit/level2/03_revenue_village_to_firka_validated.csv`). Taluk or firka polygons could be *derived* by dissolving villages. They would not be official unit polygons, their vintage (2024/2025) differs from the 2017 vintage, and their provenance is "internally validated" only. |

**Decision applied: Tamil Nadu stays out of Tier A.**

To change that, the operator would need to:
1. obtain official taluk or firka polygons (for example with TNeGA/TNGIS permission); or
2. approve a derived village-dissolve route, with its provenance, licence and vintage verified, as a separate unit-geometry decision.

## 6. Commands executed and test results

```text
curl (one GET of the IMD download page, to read the form and the format note)
.venv\Scripts\python.exe -B -m level7b_more_data.imd_download --years 2018          -> archived (test year first)
.venv\Scripts\python.exe -B -m level7b_more_data.imd_download --years 2019-2026     -> 7 archived, 2026 not offered, exit 0
.venv_geo\Scripts\python.exe -B -m level7b_more_data.imd_block_rainfall build       -> 1,513 blocks x 8 years, exit 0 (34 s)
.venv_geo\Scripts\python.exe -B -m level7b_more_data.h12_extension run              -> exit 0 (about 5 min); Step 4 reproduction identical
```

The tests and verifiers below ran **offline**, with the socket and DNS guard (`sitecustomize.py`) on `PYTHONPATH`. The guard logs show it loaded and **0 blocked attempts**.

| Check | Interpreter | Result |
|---|---|---|
| `level7b_more_data/tests` | .venv_geo | **13 OK** |
| `level7b_more_data/tests` | .venv | 13 run, OK (8 skipped: need shapely) |
| `offline_followup/tests` | .venv | **162 OK** |
| `tools/tests` | .venv | **139 OK** (1 skipped: the file under the vanished Recycle Bin root) |
| `tools/verify_m0.py` | .venv | **PASS** |

**Data-safety checks:**
- **`data/raw`:** 387,351 files. That is 387,342 before plus the 9 new IMD files. **No other raw file has an mtime after 16:20 IST.**
- **`data/checkpoints`:** 29 files, none modified.

**The 13 tests cover:**
- grid byte size;
- orientation probes catching a flipped layout;
- negative values rejected;
- unauthorized year refused;
- cell weights (single cell, split by area, latitude factor);
- the Kerala lift: scope-only row → YES; other reasons kept; other states unchanged; missing LGD id refused; missing scope token refused.

## 7. Blockers and decisions for the operator

1. **IMD publication dates are UNKNOWN (ADR-0019 D3).** D3 allows a new covariate only when the vintage used was *published* on or before C(T). It also requires a feature-registry entry before anything is built.
   - The IMD yearly files were downloaded in December 2026.
   - When each year's final gridded file was first released is not documented here. The page currently describes the product as "1901–2024", yet it also offers 2025.
   - **Until per-year release dates are evidenced, or the operator rules that gridded rainfall is judged by observation date like station rainfall under ADR-0017, IMD rainfall must not be used as a model feature.** The counts above say where the data exists, not that it was available at C(T).
2. **IMD day attribution** (24 h ending 08:30 IST, per Pai et al. 2014) is taken from the documentation and was not re-verified. It can shift a window edge by one day. Status label: `IMD_DAY_ATTRIBUTION_DOCUMENTED_NOT_VERIFIED`.
3. **Kerala upstream label reviews.** Step 2's conflict, blocked-record and urban-overlay inputs have **no Kerala rows**:
   - `label_conflict_review.csv` has 22 items;
   - `urban_unit_correction_overlay.csv` has 80 items.
   - This session did not determine whether those reviews scanned Kerala and found nothing, or never covered Kerala, because they were built for the four-state scope.
   - **A verifier should confirm this before Kerala rows are used for fitting.**
4. **Kerala state polygon:** the union of the *current* district boundaries (2017 is not available for Kerala in the project). It is used only to locate stations.
5. **2026 IMD data:** not offered yet. If it is needed (target year 2027 or later), re-run `imd_download --years 2026` when IMD posts it. The no-overwrite rule makes that safe.
6. **Rolling-origin 2023 has 0 fit rows (§2.6).** This affects the ADR-0019 evaluation plan.

## 8. Pending tasks

- Feature-registry entry for `IMD_RF25_GRIDDED` with publication evidence, or an operator ruling (§7.1).
- An H12 IMD feature table, only after §7.1–7.3 are settled and under a new authorization. Not built here.
- Operator decision on the Tamil Nadu unit-geometry route (§5).

## 9. Next recommended action

A separate verification session should:
1. Re-hash the 8 raw files against `download_manifest.jsonl`, and re-read one or two with numpy (orientation, 4,964 land cells).
2. Rebuild the IMD block release into a scratch `--out` and compare SHA-256 per file. The writers are deterministic, except for `created_at` in the manifest.
3. Recompute a sample of block-days by hand from the grid and `block_cell_weights.csv.gz`.
4. Re-run `h12_extension` on a copy (the audit folder refuses to overwrite) and confirm:
   - the Step 4 reproduction is identical;
   - the totals in §2.4 and the tables in §2.5.
5. Review the Kerala lift rule and the Kerala state polygon, and answer §7.3.
6. Confirm that no host other than imdpune.gov.in was contacted (download manifest, plan, code).

## 10. Changes requiring independent review

- `level7b_more_data/*`: all new code.
- The Kerala scope lift and `polygon_vintage` normalization.
- The Kerala state and block polygon sources.
- The IMD gate definition: ≥ 90 % of window days with a value. In practice it never binds; the partial-land flag is at 50 %.
- The §2.6 backtest finding, and the ADR-0019 D3 question about IMD publication dates.
