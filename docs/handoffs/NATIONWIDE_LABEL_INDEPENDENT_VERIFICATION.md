# Nationwide label database: re-verification against the official sources

## 1. Summary
- **Scope:** Re-verification of the nationwide label database in `data/processed/groundwater_labels/nationwide/` (36,538 recent primary labels; 6,869 historical 2017 primary labels).
- **Responsible session:** a Claude Code session that is **also the session that built the database** (same conversation, 2026-12-04).
- **Independence:** **This is not an independent verification under ADR-0013 / CLAUDE.md.** It uses separate code (`level4_labels/verification/`) that does not import the collection's merge or list parser. It also uses separate evidence: second official tables and the cited source lines themselves. A separate Claude Code verification session must still review it.
- **Date:** 2026-12-04 (IST, UTC+05:30).
- **Resulting status:** **REVIEW PENDING.** The dataset is **not approved**. The records verified here are listed individually; the quarantined and unverified ones are listed separately.
- **Data changed:** none. No label file, M6 output, checkpoint or collector was modified. The verdicts are a separate overlay: `independent_verification/verified_label_eligibility.csv`.

### Headline numbers
| Metric | Reported by collection | Re-verified result |
|---|---:|---:|
| Recent primary labels (2020–2025) | 36,538 | 36,538 records. Of these, 29 are duplicate primaries (one unit-year counted twice under two spellings) and 2,400 are Tamil Nadu firka labels covering the same territory as the national list. |
| Verified four-class labels, National-Compilation unit system | 33,255 (training candidates) | **33,459** (Safe 23,889 · Semi-Critical 4,105 · Critical 1,134 · Over-Exploited 4,331) |
| Verified Saline (kept out of the 4 classes) | – | 636 |
| Verified, alternate unit system (TN firka 2024/2025) | – | 2,332 four-class + 68 Saline |
| Quarantined (source conflict) | 11 records / 5 groups (RJ-2023), plus Assam 2025 (245 records) | 5 primaries (TN-2022 Namakkal 4, Assam-2025 Golaghat West 1), plus the 5 RJ-2023 groups, which have no primary |
| Excluded duplicate primaries | 0 | 29 |
| Not verified | – | 9 |
| State-year count reconciliation (category counts = official table) | 179/180 | 179/180 (Assam 2025 differs by one unit) |
| State-year final result | – | PASS 170 · PARTIAL 7 · CONFLICT 3 · FAIL 0 · SOURCE_UNAVAILABLE 0 |
| Historical 2017 primary labels | 6,869 | 6,869 (kept separate; none in any recent output) |

**Why the four-class number rose (33,255 → 33,459) and what is new:**
- +244: the Assam 2025 units released by narrowing the quarantine to the one disputed unit (Section 7).
- +1: one record not previously a training candidate is now verified.
- −29: duplicate primaries excluded.
- −4: TN-2022 Namakkal units quarantined.
- −6: source-line failures.
- −2: TN firka records that had been training candidates, moved to the alternate-system group.

All of these come from corrected validation rules; no new data was added.

## 2. Method (what was actually checked)
| Check | Evidence used | Coverage |
|---|---|---|
| Provenance | Every source PDF re-hashed (sha256) and compared with the inventory and with every record. The text-cache stamp is compared too, and the host must be cgwb.gov.in. | **All 72 documents that carry records: 72 PASS** |
| Source rows | For **every** record (55,562), the cited PDF page and line is re-read from the pdftotext cache. It must show the unit name, a category word that maps to the record's category, and the district (on the line, within 3 lines, or above on the page / previous 3 pages). | **Exhaustive**, not sampled: 54,801 PASS; 761 FAIL (6 of them primary; see Section 10) |
| Named-unit annexure | The National Compilation of each year names every Semi-Critical, Critical and Over-Exploited unit per district (2020 CGWB-NAT-2020; 2022 CGWB-NAT-2022; 2023 PNM1141; 2024 CGWB-NAT-2024; 2025 CGWB-NAT-2025). Each name is matched to a national-list record (exact first, then a spelling variant in the same district). | Every named unit, 9,583 names: 9,578 agree; 4 differ in category (TN 2022); 1 list unit not named (Assam 2025). A unit not named is, in that publication, not SC/C/OE. This corroborates every Safe/Saline record at unit level for the SC/C/OE distinction. |
| District tables | Category counts per district from the same compilations (2022: 7 states; 2023–2025: 36 states). | 2,122 district rows agree. The 26 that differ are district-name wraps in the table, district assignment (Chhattisgarh 2023, DNH & DD) or Assam Golaghat 2025. No category disagreement beyond Assam 2025. |
| State totals | `statewise_official_summaries.csv` rows used only after the cited PDF line is re-read and every count is re-found as a (count, %) pair consistent with the total. Two rows of one state (DNH + Daman & Diu, 2020/2022) are summed. | 180 state-years |
| Official criteria | GEC-2015 categorisation, as printed in CGWB-NAT-2025 PDF page 43, §2.1.1.11.1: ≤70 % Safe; >70–≤90 % Semi-critical; >90–≤100 % Critical; >100 % Over-exploited. | Used **only** to test the internal consistency of the conflicting RJ-2023 rows. Never used to create a label. |

Matching tolerances are deliberate and documented in code: case, spacing and punctuation; Roman vs Arabic numerals; names truncated by narrow columns; one word-order variant; a district name wrapped onto the next line. A name variant corroborates a category only within the same district, and is never used to assign identity.

## 3. Coverage by state/UT (36 states/UTs × 5 recent years)
| State/UT | Primary | Verified 4-class | Verified Saline | TN firka (alt.) | Excluded dup. | Quarantined | Not verified | 2020 | 2022 | 2023 | 2024 | 2025 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|
| Andaman And Nicobar Islands | 99 | 97 | 2 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Andhra Pradesh | 3,358 | 3,164 | 194 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Arunachal Pradesh | 148 | 148 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Assam | 791 | 790 | 0 | 0 | 0 | 1 | 0 | PASS | PASS | PASS | PASS | CONFLICT |
| Bihar | 2,674 | 2,674 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Chandigarh | 5 | 5 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Chhattisgarh | 730 | 727 | 0 | 0 | 0 | 0 | 3 | PASS | PASS | PASS | PARTIAL | PARTIAL |
| Delhi | 170 | 170 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Goa | 60 | 60 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Gujarat | 1,256 | 1,194 | 62 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Haryana | 713 | 713 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Himachal Pradesh | 66 | 66 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Jammu And Kashmir | 358 | 358 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Jharkhand | 1,311 | 1,311 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Karnataka | 1,169 | 1,169 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Kerala | 760 | 760 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Ladakh | 64 | 64 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Lakshadweep | 33 | 33 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Madhya Pradesh | 1,609 | 1,583 | 0 | 0 | 24 | 0 | 2 | PASS | PASS | PASS | PARTIAL | PARTIAL |
| Maharashtra | 1,777 | 1,772 | 5 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Manipur | 45 | 45 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Meghalaya | 143 | 143 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Mizoram | 130 | 130 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Nagaland | 178 | 178 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Odisha | 1,570 | 1,540 | 30 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Puducherry | 32 | 27 | 5 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Punjab | 762 | 762 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Rajasthan | 1,504 | 1,480 | 15 | 0 | 5 | 0 | 4 | PASS | PASS | CONFLICT | PASS | PARTIAL |
| Sikkim | 92 | 92 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Tamil Nadu | 5,670 | 3,183 | 83 | 2,400 | 0 | 4 | 0 | PASS | CONFLICT | PASS | PARTIAL | PARTIAL |
| Telangana | 3,035 | 3,035 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| The Dadra And Nagar Haveli And Daman And Diu | 15 | 15 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Tripura | 295 | 295 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Uttar Pradesh | 4,174 | 4,174 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| Uttarakhand | 94 | 94 | 0 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| West Bengal | 1,648 | 1,408 | 240 | 0 | 0 | 0 | 0 | PASS | PASS | PASS | PASS | PASS |
| **Total** | **36,538** | **33,459** | **636** | **2,400** | **29** | **5** | **9** | | | | | |

Per state-year detail is in `data/audit/labels_nationwide/independent_state_year_reconciliation.csv`. It has:
- total source records, national-list and state-report records, and primary records by series;
- four-class and Saline primaries, duplicates, conflicts;
- primaries missing unit identity, district identity or geometry;
- source-line failures and duplicate primaries;
- list vs official counts per category, annexure and district-table results;
- the result and its reason.

## 4. Reconciliation of the 180 recent state-years
- **Counts:** in 179/180 state-years the national list's category counts equal the official state-wise table exactly. The exception is Assam 2025 (list 243 Safe / 2 Semi-Critical; table 244 / 1).
- **Final results:** PASS 170, PARTIAL 7, CONFLICT 3.
  - PARTIAL: Madhya Pradesh 2024 and 2025, Rajasthan 2025 (duplicate primaries); Tamil Nadu 2024 and 2025 (two unit systems both primary); Chhattisgarh 2024 and 2025 (district of 1–2 primaries not in the source line).
  - CONFLICT: Assam 2025, Rajasthan 2023, Tamil Nadu 2022.
- Totals agreeing does not prove every unit is right. The unit-level annexure check is what supports each SC/C/OE label individually.
- Safe vs Saline is corroborated only through counts: per district where district tables exist (2023–2025), per state otherwise.

## 5. Four-state deduplication (12,516 → 10,353)
File: `data/audit/labels_nationwide/four_state_dedup_verification.csv`. Every one of the 12,523 M6 baseline rows is traced. The independent key is: same year, state, district key and unit key, **and** both documents print the same number of units for that state-year (same unit system).

| M6 primary row outcome | Rows |
|---|---:|
| Still primary | 10,353 |
| Same unit-year as another record in an independent group, same category | 1,857 |
| Same unit-year as a primary from another publication whose unit count differs (RJ-2023 prints 309 rows for 302 official units), same category | 296 |
| Quarantined conflict (RJ-2023) | 10 |
| **M6 primary rows with no nationwide primary and no quarantine** | **0** |

So no unique unit-year label disappeared. 1,857 + 296 + 10 = 2,163 = 12,516 − 10,353.
- **Duplicate publications:** the national list and the state GWRA report (MP, Odisha, Rajasthan) are two publications of the same assessment, with equal unit counts. No byte-identical duplicate file is among the four-state sources.
- **Original flags:** M6 primary flags are preserved in `m6_primary_record`.
- **Correction:** the 10,353 is itself slightly too high. 29 of these primaries are the same unit-year as a state-report primary under another spelling, so the merge did not pair them. They are 23 in MP 2025, 1 in MP 2024 and 5 in RJ 2025, for example NOWGONG/Nowgaon, SONKATCH/Sonkutch, GADRAROAD/GADRARO and KESHORAI PATAN/KESHORAIPATAN. List: `independent_verification/duplicate_primary_findings.csv`.
  - 27 are paired by a unique same-district spelling variant with the same category.
  - 2 (MP 2025 CHACHODA, SHAHGARH) are excluded only because MP 2025 has exactly 23 more primaries than official units; their state-report counterparts, Chachaura and Shahnagar, are marked NOT_VERIFIED. Shahgarh and Shahnagar may be different blocks, so this pair needs review.
- **Tamil Nadu:** 2,400 of the four-state primaries are TN firka records (TN-2024/TN-2025, 1,200 each). The National Compilation lists TN units as *Taluks* (313) for 2023–2025, so the firka labels are a second unit system over the same territory. They are kept, verified at source-row level and **not merged**. They must not be counted together with the taluk labels in one training cohort.

## 6. Rajasthan 2023 (five conflicts)
File: `independent_verification/source_conflicts.csv`.
| Unit (district) | National list (CGWB-BLOCK-2023) | National Compilation 2023 annexure (PNM1141) | RJ-2023 state report: printed category | RJ-2023 printed stage | Category implied by that stage (GEC-2015) |
|---|---|---|---|---:|---|
| Keshorai Patan (Bundi) | Semi-Critical | Semi-Critical (p355 l11) | safe (p59) | 76.23 % | Semi-Critical |
| Udaipurwati (Jhunjhunu) | Over-Exploited | Over-Exploited (p356 l11) | SC (p63) | 214.75 % | Over-Exploited |
| Sayla (Jalor) | Over-Exploited | Over-Exploited (p355 l119) | SC (p62) | 339.37 % | Over-Exploited |
| Reodar (Sirohi) | Over-Exploited | Over-Exploited (p357 l73) | SC (p66) | 163.10 % | Over-Exploited |
| Kota_Urban (Kota) | Over-Exploited | Over-Exploited (p356 l71) | overexploited (p44) **and** SC (p64) | 119.2 % | Over-Exploited |

**Finding:** in all five cases three things agree: two CGWB publications (the national list and the National Compilation annexure), and the category implied by the dissenting report's **own printed stage of extraction** under the official criteria. The RJ-2023 category column is internally inconsistent; for Kota_Urban it even prints two different categories.

**Decision:** no label is selected silently. The five list records are marked `CONFLICT_RESOLVABLE_LIST_CORROBORATED_AWAITING_DECISION`. They are **not** in the verified counts, and M8's `state_report_precedence_verified` stays false.

**Decision required from the user:** "For RJ-2023, accept the CGWB national-list category where the National Compilation annexure and the state report's printed stage agree with it." Accepting this would add 5 four-class labels (1 Semi-Critical, 4 Over-Exploited).

## 7. Assam 2025 (one unit)
- **Disagreeing documents:**
  - The national list (CGWB-BLOCK-2025, p12 l123) prints **GOLAGHAT WEST: semi_critical**.
  - The National Compilation 2025 (CGWB-NAT-2025) says Safe in three separate places:
    - the district table, p219: Golaghat 8 units, all Safe;
    - the named-unit annexure, p368: Assam's only Semi-Critical unit is Guwahati (Kamrup M);
    - the change summary, p443: Assam 0 improved, 0 deteriorated, 245 unchanged from 2024, when Golaghat West was Safe in both the list and the 2024 state report.
- **Scope:** one unit. All other 26 Assam districts agree district by district. Guwahati agrees at unit level. The other 243 units are Safe in both publications: Safe in the list, and not named as SC/C/OE in the annexure.
- **Change:** quarantine narrowed from 245 records to **1** (Golaghat West 2025, `QUARANTINED_SOURCE_CONFLICT`). The other 244 are `VERIFIED_FOUR_CLASS` with references to the annexure and the district table. Golaghat West is **not** relabelled Safe; that would be choosing a source.

## 8. Other source conflicts found by this verification
- **Tamil Nadu 2022, Namakkal:** four units are swapped between the 2022 list and the 2022 compilation annexure (CGWB-NAT-2022 p328 l123–125).

  | Unit | List | Annexure |
  |---|---|---|
  | Jedarpalayam | Critical | Semi-Critical |
  | Tiruchengode | Critical | Semi-Critical |
  | Elachipalayam | Semi-Critical | Critical |
  | Molasi | Semi-Critical | Critical |

  The TN state count is equal either way. No third source for 2022 is on file, so all 4 are quarantined. These were training candidates before.

## 9. Historical 2017
- **Records:** 6,881 source records from one document, PNM299 ("Block wise Categorization as per GWRA-2017", cgwb.gov.in, sha256 re-verified); 6,869 primary, all with cohort HISTORICAL.
- **Totals:** primary category counts are Safe 4,307, SC 972, C 313, OE 1,177, Saline 100. Table 1.2 of CGWB-NAT-2024 (p29) prints 4,310 / 972 / 313 / 1,186 / 100, total 6,881. All six printed values were re-found on that page. The difference (3 Safe, 9 OE) is the 12 rows the collection left unresolved (no state).
- **Duplicates:** 0 duplicate unit keys among the 2017 primaries.
- **Separation:** no 2017 record is in any recent training-candidate file or in the recent eligibility file.
- **Unit-type evidence:** the 2017 national compilation (PNM549) has no text layer, so 2017 unit types are not stated by a parsed source.
- **Name overlap with the 2020 list** (`historical_2017_check.csv`): 27 states have Jaccard ≥ 0.8, 7 states 0.5–0.8, 1 state < 0.5. Name overlap does not certify identity across years.
- **2009–2013:** only state totals exist (PNM537/PNM538); no unit-level records were produced or used.

## 10. Source-row validation details
- **Coverage:** exhaustive; every record's cited line was re-read.
- **Primary records failing (6):**
  - **3 Rajasthan 2025:** the unit name is split across table columns beyond the tolerance (SRI VIJAYNAGAR, KHARCHI (MARWAR JUNCTION), CHAUTH KA BARWARA).
  - **3 Chhattisgarh 2024/2025:** the district field is two district names glued together, e.g. "MANPUR_AMBAGARHCHOWKIMUNGELI" for Lormi of Mungeli (PNM1610 p97, PNM2101 p103). This is a real extraction defect.
- **Non-primary records failing (755):** most are new state reports where the M6 state-report parser took a **section heading as the district**:
  - "XVI": PNM1291 Gujarat;
  - "COMMITTEE": PNM1288 Kerala;
  - "CHARTER", "HYDROGEOLOGICAL SETUP": Andaman & Nicobar reports;
  - "MH": PNM1620;
  - "KL01"–"KL13": Kerala codes.

  At least 1,112 non-primary records carry such a district. **None of them is primary.** They are corroborating evidence only and must not be used as labels or for district identity.

## 11. Outstanding extraction issues (unchanged from the collection report)
- No OCR: scanned 2020/2022 compilation appendices, scanned state annexures and the 2017 compilation were not read.
- 27 state reports had no recognised unit table; 9 were partly parsed.
- 2020 National Compilation has no district-wise tables with a text layer, so 2020 Safe/Saline is corroborated by state counts only.

## 12. Tests
| Test | Command | Result |
|---|---|---|
| New re-verification tests (18) | `.venv\Scripts\python.exe -m unittest level4_labels.tests.test_independent_verification -v` | **18 passed** |
| All label tests (M6 + nationwide collection + re-verification) | `.venv\Scripts\python.exe -m unittest discover -s level4_labels/tests -t . -v` | **63 passed** (2026-12-04) |

The new tests cover:
- all 36 state/UT identities and spelling variants;
- category normalisation (two-word, glued and abbreviated forms);
- GEC thresholds;
- annexure parsing (columns, wrapped names, split cells, page breaks, wrapped districts);
- district tables;
- name variants (numerals, truncation, word order) and their limits;
- duplicate-primary detection;
- summing a state printed on two rows;
- that no collector checkpoint is referenced;
- the RAM guard;
- read-only regressions on the produced audit: Assam 2025 only Golaghat West, RJ-2023 five awaiting a decision, 2017 separated, Saline never four-class, unique ids.

## 13. Unresolved blockers and decisions
1. **Independent review** by a separate verification session (ADR-0013). This session built the data.
2. **User decision: RJ-2023 precedence** (Section 6; +5 labels if accepted).
3. **User decision: Tamil Nadu 2024/2025 unit system for training.** Taluk (national list, 313) or firka (state report, 1,200), never both in one cohort.
4. **Review:** MP 2025 Shahgarh vs Shahnagar; Chhattisgarh glued district names (3 primaries); TN-2022 Namakkal (no third source on file).
5. OCR approval would allow 2020 district tables, 2017 unit types and scanned annexures to be checked.

## 14. Verdict
- **Approved:** no. Status **REVIEW PENDING**.
- **Verified in this pass, pending independent review:** 33,459 four-class and 636 Saline labels on the National-Compilation unit system. Each has:
  - its cited source line confirmed;
  - its state-year counts reconciled;
  - SC/C/OE labels confirmed by name in a second official publication; Safe/Saline consistent with the absence of the unit from that list and with district or state counts.
- **Quarantined:** 5. **Excluded:** 29. **Not verified:** 9. **Separate unit system:** 2,400 (TN firka). **Awaiting decision:** 5 (RJ-2023).

## 15. Files
| Created | Purpose |
|---|---|
| `level4_labels/verification/__init__.py`, `official_tables.py`, `checks.py` | Re-verification code (annexure and district-table parsers; checks) |
| `level4_labels/verify_nationwide_labels.py` | CLI with RAM guard (refuses below 1,300 MiB available, aborts below 1,150 MiB) |
| `level4_labels/tests/test_independent_verification.py` | 18 tests |
| `data/audit/labels_nationwide/independent_state_year_reconciliation.csv` | 216 state-years (180 recent + 36 for 2017) |
| `data/audit/labels_nationwide/four_state_dedup_verification.csv` | 12,523 M6 rows traced |
| `data/audit/labels_nationwide/independent_verification/verified_label_eligibility.csv` | Per-record verdict overlay (36,538 + 5) |
| `.../provenance_check.csv`, `source_row_check_failures.csv`, `annexure_unit_check.csv`, `annexure_parse_problems.csv`, `district_table_check.csv`, `source_conflicts.csv`, `duplicate_primary_findings.csv`, `historical_2017_check.csv`, `verification_summary.json` | Evidence |

Modified: none of the collection's code or data. Re-run (offline, about 2–5 min, peak memory well under 300 MiB): `.venv\Scripts\python.exe -B level4_labels\verify_nationwide_labels.py`
