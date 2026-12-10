# Handoff Report — Step 2 v2: label publication-date correction

## 1. Summary
- **Milestone ID:** Step 2 corrective release `step2_v2_20261210` (M6/M7 label layer under ADR-0017)
- **Responsible session:** Claude Code implementation session (2026-12-10)
- **Role:** implementation
- **Date and time:** 2026-12-10, about 13:30 IST (UTC+05:30)
- **Resulting status:** REVIEW PENDING. Independent verification by a fresh Claude Code session and operator acceptance are required. This session does not approve its own work.

**What was wrong.** `offline_followup/step2_build.py` assigned each label a publication date from the hard-coded `LABEL_POSTED_BY_DOC` table. The table took dates from a different document of the same assessment year, not from the cited document. That gave 4,408 of 8,870 rows a wrong date, 881 of them among the 2,183 eligible pilot rows.

**What changed.** Dates now come per document from the official inventory, `data/audit/labels_nationwide/official_document_inventory.csv` (the portal "posted" field, parsed strictly). An unknown date is never treated as timely. The v1 release and `step2_build.py` are unchanged, so v1 stays reproducible.

| Document | v1 date (wrong) | v2 date (inventory) | Rows changed | Days later |
|---|---|---|---:|---:|
| CGWB-BLOCK-2023 | 2024-02-20 | 2025-01-10 | 762 | 325 |
| MP-2024 | 2025-01-10 | 2025-04-02 | 317 | 82 |
| OD-2024 | 2025-01-10 | 2025-04-02 | 314 | 82 |
| TN-2024 | 2025-01-10 | 2025-05-26 | 1,200 | 136 |
| MP-2025 | 2026-01-02 | 2026-05-07 | 317 | 125 |
| RJ-2025 | 2026-01-02 | 2026-05-07 | 298 | 125 |
| TN-2025 | 2026-01-02 | 2026-05-07 | 1,200 | 125 |
| **Total** | | | **4,408** (881 eligible) | |

### Earlier witnesses
- **Source:** M6 duplicate groups.
- **Acceptance rule:** a witness counts only if all of these hold:
  - it is not in conflict;
  - it has the same category, state and assessment year;
  - its date is known and earlier than the cited document's date;
  - its district identity is `IDENTITY_VERIFIED`.
- **Counts:** 2,158 candidates, 1,490 accepted. Rejected: 639 `NOT_EARLIER_THAN_CITED` and 49 `WITNESS_DISTRICT_NOT_VERIFIED`.
- **What a witness changes:** only the new field `earliest_verified_availability`. The target row, its category, its cited document and the national document's date are unchanged. Nothing is backdated and no row is duplicated.
- **Rajasthan:** the 87 RJ-2023 state-report witnesses (posted 2024-02-20) make 87 Rajasthan 2023 targets available at the 2024-03-31 cutoff. Excluded Rajasthan conflicts are not promoted.

### 2025 historical-fitting eligibility (cutoff 2024-03-31), before environmental feature matching
| | Result | Expected in brief |
|---|---:|---:|
| Timely by cited document | 1,003 | 1,003 |
| Timely by earlier witness | 87 | 87 |
| Total rows | 1,090 | 1,090 |
| Distinct BLOCK units | 546 | 546 |
| Districts (LGD code) | 98 | 98 |
| Safe / Semi-Critical / Critical / Over-Exploited | 776 / 105 / 22 / 187 | same |

- **District count:** the result has 99 district spellings because `JHUNJHUNU` and `JHUNJHUNUN` are one LGD district. Counting by LGD code gives 98.
- **By state:**
  - Madhya Pradesh: 248 rows for 2022 and 248 for 2023, by cited document.
  - Odisha: 209 and 209, by cited document.
  - Rajasthan: 89 for 2022 by cited document, and 87 for 2023 by earlier witness.
- **Held-out target years 2023 and 2024:** no labels are available at their cutoffs. Only target year 2025 has historical fitting labels.

## 2. Files created
| Path | Purpose |
|---|---|
| `offline_followup/step2_v2_publication.py` | v2 builder (inventory dates, witnesses, availability matrix, summary) |
| `offline_followup/tests/test_step2_v2_publication.py` | v2 tests (dates, witnesses, no backdating, uniqueness, counts, immutability) |
| `data/processed/groundwater_labels/step2_v2_20261210/step2_v2_label_candidates.csv` | 8,870 rows: v1 columns plus corrected date, v1 date, date source and status, document SHA-256, LGD identity, polygon vintage, witness fields |
| `data/audit/step2_v2_publication_20261210/publication_date_manifest.csv` | per-document verified date and source |
| `data/audit/step2_v2_publication_20261210/publication_date_discrepancies.csv` | the 4,408 before/after changes |
| `data/audit/step2_v2_publication_20261210/earlier_witness_manifest.csv` | every witness candidate with its acceptance decision and reason |
| `data/audit/step2_v2_publication_20261210/chronological_availability.csv` | availability per target and held-out year (CITED_DOCUMENT / EARLIER_WITNESS / NOT_AVAILABLE) |
| `data/audit/step2_v2_publication_20261210/step2_v2_summary.json` | counts, integrity checks, input and output SHA-256 |

## 3. Files modified
| Path | Change |
|---|---|
| `offline_followup/tests/test_step2_m6_m7.py` | The temporal test no longer claims CGWB-BLOCK-2023 was published before 2024-03-31. It now asserts the inventory date 2025-01-10 and that v1's table differs. |

## 4. Files removed
None.

## 5. Commands executed
```text
.venv\Scripts\python.exe -B -m offline_followup.step2_v2_publication   -> exit 0; integrity_checks all true; unknown_dates 0
.venv\Scripts\python.exe -B -m unittest offline_followup.tests.test_step2_m6_m7 offline_followup.tests.test_step2_v2_publication -v   -> Ran 24 tests, OK
```

## 6. Tests performed and actual results
| Test / check | Result |
|---|---|
| Document dates equal the inventory (all seven corrected documents) | PASS |
| National document not backdated; witness changes only `earliest_verified_availability` | PASS |
| Unknown date is never available | PASS |
| Excluded or conflicting rows not promoted | PASS |
| No duplicate eligible unit-year targets | PASS |
| 87 RJ-2023 witnesses accepted; 2025 counts as in §1 | PASS |
| Chronological availability (T* = 2023/2024: 0; 2025: 1,003 + 87) | PASS |
| Tier A BLOCK on `LGD_BLOCK` with 2017 polygon vintage; Tier B separate | PASS |
| Source files unchanged (SHA-256 before and after) | PASS |

## 7. Blockers
- None for the label layer itself.

## 8. Pending tasks / restrictions kept
- Historical boundary equivalence of the 2017 Bharat Maps polygons is still unproven. Unit identity is LGD-coded, and polygon vintage is recorded as 2017.
- Kerala and Tamil Nadu remain outside the pilot.

## 9. Next recommended action
- Independent verification in a fresh session.
  - Rerun: `.venv\Scripts\python.exe -B -m offline_followup.step2_v2_publication`. Confirm that the summary counts and the output SHA-256 values match.
  - Spot-check five discrepancy rows against the inventory's `posted` field.
  - Spot-check five accepted RJ-2023 witnesses against the RJ-2023 source PDF page and row.

## 10. Changes requiring independent review
- All files in §2 and §3.
