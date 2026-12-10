# Step 3 Report C — Rainfall Final Export & Integrity Report

**Date:** 2026-12-10 (IST) | **Source:** `data/checkpoints/rainfall.sqlite` (`mode=ro`) & `data/raw/rainfall/collection/`

## 1. Collection & Export Status
- **Collection:** Run `24` ended `QUEUE_FINISHED` (`2026-12-10T03:45:24+00:00`, `0` `PENDING`, `0` `PARTIAL`, `0` `FAILED`, `0` active Python processes).
- **Export Status (`FINAL_EXPORT_INCOMPLETE`):** `data/processed/rainfall/collection/partitions.__building__` contains `21` files (MP, OD, RJ), but hit `EOFError` on a truncated `.json.gz`/`.jsonl.gz` stream in Rajasthan (`09:52 IST`) before Tamil Nadu and Kerala were exported, so `partitions.__building__` was never atomically renamed to `partitions`.
- **Step 3 Action:** Did **not** modify `rainfall.sqlite` or `partitions.__building__`. Audited all `36,354,512` `COMPLETE` rows for **Madhya Pradesh (`9,441,356`), Odisha (`9,655,151`), and Rajasthan (`17,258,005`)** directly from `data/raw/rainfall/collection/`.

## 2. Downloaded vs. Saved Accounting (`67,658,887` vs. `57,565,887`)
Exact reconciliation from `rainfall.sqlite` (`pages` & `windows` tables):
- **`COMPLETE` (`74,153` windows):** **`57,565,887`** (`saved observations`)
- **`SPLIT` (`72,705` parent windows):** **`10,038,000`** (hit 1,000-row cap; re-fetched in child `COMPLETE` windows)
- **`REVIEW_REQUIRED` (`55` 1-day windows):** **`55,000`** (`55 * 1,000` rows)
- **`CONFIRMED_EMPTY` (`807` windows):** **`0`**
- **Sum:** `57,565,887 + 10,038,000 + 55,000 = 67,658,887` (`97,721` pages, `131` `within_page_duplicates`).

## 3. All `55` `REVIEW_REQUIRED` Windows ([step3_rainfall_55_review_windows.csv](file:///e:/classification/data/audit/step3_env_readiness_20261210/step3_rainfall_55_review_windows.csv))
- **Tamil Nadu (`50` windows) & Kerala (`5` windows); `0` in MP/OD/RJ.**
- Every window failed with `unstable pagination: page 1 repeats earlier rows at minimum span 1 day(s)` (`records_saved = 1000`, `pages_done = 1`). None were retried or promoted.
