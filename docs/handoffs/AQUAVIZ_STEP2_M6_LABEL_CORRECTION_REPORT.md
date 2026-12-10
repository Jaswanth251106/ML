# Step 2 Report 1 — M6 Label Correction Report

**Date:** 2026-12-10 (IST) | **Status:** Implementation Complete — Pending Independent Verification (`ADR-0013`)

## 1. Seven Wrapped Unit-Name Defects (`CGWB-BLOCK-2023`)
- **Root Cause:** `level4_labels/nationwide/list_parser.py` scanned only *below* each numbered row (`range(i+1, min(nxt, i+4))`), whereas `CGWB-BLOCK-2023` wraps multi-line cells **above** the numbered row (`doc_id == "CGWB-BLOCK-2023"`).
- **Fix Implemented:** `level4_labels/nationwide/list_parser.py` now supports `wrapped_lines="above"` (automatically enabled for `CGWB-BLOCK-2023`) with a table-header guard (`District|Assessment Unit|Categorization|Sl.No`) so row 0 on each page never absorbs the column header.
- **Before / After Verification:** All `115` pages of `CGWB-BLOCK-2023` (`6,553` records, `0` unresolved) were verified. All `10` affected Andhra Pradesh / Haryana / Himachal Pradesh rows in [wrapped_name_before_after_2023.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/wrapped_name_before_after_2023.csv) (covering all `7` rows in `wrapped_name_defects_2023.csv` + `p1:l81`, `p1:l119`, `p1:l123`) plus `8` Chhattisgarh wrapped-district rows on page 29 now parse cleanly with `original_record` preserved. Zero pilot-state (MP/OD/RJ) rows changed.

## 2. Rajasthan 2023 Conflicts & Eleven `EVIDENCE_FAVOURS` Rows
- All `11` `EVIDENCE_FAVOURS` rows in `data/audit/offline_followup/label_conflict_review.csv` correspond to the `5` Rajasthan 2023 conflicting units (`Bundi/Keshorai Patan`, `Jalor/Sayla`, `Jhunjhunu/Udaipurwati`, `Kota/Kota_Urban`, `Sirohi/Reodar`), where `RJ-2023` printed `Safe`/`SC` while its printed extraction stage (`76.23%`, `339.37%`, `214.75%`, `119.20%`, `163.10%`) and `CGWB-BLOCK-2023` indicate `Semi-Critical` or `Over-Exploited`.
- **Disposition:** Excluded from `step2_label_candidates.csv` (`training_eligibility = NO`) and preserved in [step2_exclusion_manifest.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/step2_exclusion_manifest.csv) and [step2_decision_register.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/step2_decision_register.csv) awaiting operator adjudication.

## 3. Madhya Pradesh 2025 Cases (`Shahgarh` & `Chachoda`)
- `CGWB-BLOCK-2025:p44:l109` (`GUNA / CHACHODA`) & `MP-2025:p219:l21` (`GUNA / Chachaura`): spelling variant with `EXCLUDED_PROBABLE_DUPLICATE_COUNT_EXCESS` / `NOT_VERIFIED` (`UNRESOLVED` identity).
- `CGWB-BLOCK-2025:p46:l107` (`SAGAR / SHAHGARH`) & `MP-2025:p227:l59` (`SAGAR / Shahnagar`): `MP-2025` misprinted Sagar's `Shahgarh` as `Shahnagar` (a distinct block in `PANNA`, LGD `3934`); `CGWB-BLOCK-2025` was blocked as `EXCLUDED_PROBABLE_DUPLICATE_COUNT_EXCESS`.
- **Disposition:** Both retained as unresolved/excluded (`training_eligibility = NO`).
