# M6 / M7 final independent review (nationwide labels and geography)

- **Reviewer:** a fresh Claude Code session that built neither the labels nor the mapping.
- **Date:** 2026-12-04 to 2026-12-05 (IST).
- **Recommendation:** **M6 labels: continued review** until the seven name defects below are fixed. The four pilot
  states are unaffected by that defect and their verified subset is fit for approval. **M7 mapping: approve only the
  certified-identity and certified-polygon sets**, with the limits in section 7.
- **Statuses changed:** none. No label, mapping, `MILESTONES.md` or `config/project.json` file was edited.

## 1. What was checked, and what was not
| Checked here, with this session's own code | Not re-done here (relies on earlier work) |
|---|---|
| sha256 of all 30 documents that carry primary labels | Line-by-line re-read of state-report records |
| Fresh parse of the five national block-wise lists (2020–2025) | Named-unit annexure match for all 9,583 SC/C/OE names |
| Category of every primary label that cites a national list | State-wise official summary pages (their transcription was used) |
| Eligible totals per category against list totals | District tables |
| Conflict pages: RJ-2023, Assam 2025, TN 2022, MP 2025 | 2017 historical labels (count only) |
| Crosswalk set nesting, LGD codes, polygon presence | District name-matching decisions; polygon geometry validity |

## 2. Reproduced label counts
| Measure | Result |
|---|---|
| Recent primary records | 36,538, all ids unique, 36 states/UTs × 5 years = 180 state-years |
| By year 2020 / 2022 / 2023 / 2024 / 2025 | 6,964 / 7,089 / 6,548 / 7,947 / 7,990 |
| By category (all primaries) | Safe 24,864 · Semi-Critical 4,599 · Critical 1,254 · Over-Exploited 5,117 · Saline 704 |
| Verified four-class | 33,459 = Safe 23,889 · SC 4,105 · Critical 1,134 · OE 4,331 |
| Verified four-class by year | 6,867 / 6,927 / 6,420 / 6,618 / 6,627 |
| National-list rows parsed | 6,965 / 7,089 / 6,553 / 6,746 / 6,762 (equals the official unit totals) |
| National-list category disagreements | 0. 178 names that did not match directly (wrapped or truncated) were confirmed at their cited line |
| Exact-name duplicate primaries | 0 |

### 2.1 How 36,538 splits
| Group | Records |
|---|---:|
| Verified four-class | 33,459 |
| Verified Saline | 636 |
| Tamil Nadu firka series (2,332 four-class + 68 Saline), kept separate | 2,400 |
| Excluded spelling-variant duplicates (27) and count-excess duplicates (2) | 29 |
| Quarantined conflicts (TN-2022 ×4, Assam-2025 ×1) | 5 |
| Not verified | 9 |
| **Total** | **36,538** |

The five RJ-2023 conflict units have **no** primary record and are outside the 36,538.

### 2.2 Cross-check against the national lists
33,459 + 636 = 34,095. The five lists hold 34,115 rows. The 20 missing rows are all accounted for:

| Cause | Rows |
|---|---:|
| RJ-2023 conflicts | 5 |
| TN-2022 Namakkal | 4 |
| Rajasthan 2025 source-line failures | 3 |
| Chhattisgarh glued districts (2024 ×1, 2025 ×2) | 3 |
| MP-2025 Chachoda and Shahgarh | 2 |
| Assam-2025 Golaghat West | 1 |
| Row printed or parsed twice (TN-2020 Trichy West; AP-2023, see section 3) | 2 |

By category the gap is Safe 7, SC 5, Critical 2, OE 6, Saline 0, which matches those records.

### 2.3 179/180 versus 170 PASS, 7 PARTIAL, 3 CONFLICT
These measure different things. 179 state-years have category **counts** equal to the official table. Those 179 are the
170 PASS, the 7 PARTIAL and 2 of the CONFLICT states (RJ-2023, TN-2022), whose counts agree while individual units
do not. The one count mismatch is the third CONFLICT, Assam 2025.

## 3. New defect found: wrapped unit names in the 2023 national list
Where a unit name wraps in `CGWB-BLOCK-2023`, the first part was attached to the previous row. Seven primary records
carry a wrong or fragmentary name, and one real unit was merged away as a "duplicate". All seven are still marked
`VERIFIED_FOUR_CLASS`. Their categories agree with the source; their **identities** do not.

| Record (`CGWB-BLOCK-2023:`) | Stored name | Printed name |
|---|---|---|
| p1:l41 | Gangaraju Madugula Gangavaram (East | Gangaraju Madugula |
| p1:l45 | Godavari) | Gangavaram (East Godavari) |
| p1:l85 | (Visakhapatnam) | Devarapalle (Visakhapatnam) |
| p1:l123 (dropped as duplicate) | (Visakhapatnam) | Yelamanchili (Visakhapatnam) |
| p8:l39 | Seethampeta Seethanagaram | Seethampeta |
| p8:l43 | (Vizianagaram) | Seethanagaram (Vizianagaram) |
| p38:l43 | Sadaura (Part) Dharamshala Palampur | Sadaura (Part) |
| p38:l47 | Valley | Dharamshala Palampur Valley |

None has certified geometry; none is in a pilot state. File: `data/audit/final_review_20261204/wrapped_name_defects_2023.csv`.
The earlier re-verification passed these rows. **Fix required** in the list parser, followed by a re-merge. The scan
used here looks for unattached adjacent text and fragmentary names; it cannot prove no other wrap exists.

## 4. Conflicts, with recommendations (operator decisions; nothing applied)

### 4.1 Rajasthan 2023 — recommend the national-list category
| Unit | List / Compilation annexure (PNM1141 page) | State report printed category (page) | Printed stage |
|---|---|---|---:|
| Keshorai Patan | Semi-Critical (p355 l11, Semi-Critical column) | safe (p59) | 76.23 % |
| Sayla | Over-Exploited (p355 l119) | SC (p62) | 339.37 % |
| Udaipurwati | Over-Exploited (p356 l11) | SC (p63) | 214.75 % |
| Kota Urban | Over-Exploited (p356 l71) | overexploited (p44) **and** SC (p64) | 119.2 % |
| Reodar | Over-Exploited (p357 l73) | SC (p66) | 163.10 % |

All claims confirmed on the pages. Two CGWB publications agree, and the state report's own stage figure implies the
same category under GEC-2015. Stage is used only to test the source's consistency, never as a feature. Accepting adds
1 Semi-Critical and 4 Over-Exploited. It needs a re-merge, because no primary record exists today.

### 4.2 Assam 2025 — quarantine of one unit is right
Confirmed: the 2025 list prints Golaghat West `semi_critical` (2024 list: Safe); the 2025 Compilation shows Golaghat
8 of 8 Safe (p219), Guwahati as Assam's only Semi-Critical unit (p368), and 245 units unchanged (p443). The official
table (244 Safe / 1 SC) differs from the list (243 / 2) by exactly this unit, so restoring the other 244 is supported.
Recommend keeping Golaghat West quarantined.

### 4.3 Tamil Nadu 2022 Namakkal — keep excluded
Confirmed: the list has Jedarpalayam and Tiruchengode Critical, Elachipalayam and Molasi Semi-Critical; the annexure
(CGWB-NAT-2022 p328) has the reverse. The 2020 list matches the annexure for Jedarpalayam and Elachipalayam, but a
different year is not evidence for 2022.

### 4.4 MP 2025 Shahgarh / Shahnagar — same unit; recommend release as Shahgarh (Sagar)
- Shahnagar (Panna) and Shahgarh (Sagar) are different blocks; both appear in the 2020 and 2025 lists.
- The MP-2025 state report names the Sagar block **Shahgarh** in its recharge tables (p188, p207).
- Its categorisation table prints "Shahnagar" under Sagar (p227 l59) with extraction 3,171.37 and stage 52.09 %.
  That implies a resource of 6,088, which is p188's **Shahgarh** value (6,088.37).
- So p227 is a misprint. National lists 2022–2024 also print "Shahnagar" under Sagar, so aliases need
  district-scoped handling.
- Chachoda / Chachaura (Guna) is a spelling variant with the same category. Releasing both restores MP-2025 to the
  list count (317).

### 4.5 Other blocked records
| Records | Finding | Recommendation |
|---|---|---|
| Chhattisgarh Manpur (2024), Mohla and Lormi (2025) | National lists give Mohla-Manpur-Ambagarh Chowki (Manpur, Mohla) and Mungeli (Lormi), all Safe | Correct district from the list, then release |
| RJ-2025 Sri Vijaynagar, Kharchi, Chauth Ka Barwara | National list prints the same names and categories (Safe, OE, OE) | Release |
| RJ-2023 JAISALMERURBAN | RJ-2023 list count is already complete apart from the five conflicts, so this looks like an extra duplicate of `Jaisalmer_Urban` | Keep excluded |

Exact records: `data/audit/final_review_20261204/blocked_label_records.csv` (21 rows).

## 5. Reproduced geography counts (recent, 36,538)
| Set | All primaries | Verified four-class |
|---|---:|---:|
| State identity | 36,538 | 33,459 |
| District verified | 32,628 | 29,958 |
| Unit identity verified | 21,226 | 20,821 |
| Certified polygon | 11,599 | 11,385 |
| District verified but unit not | 11,652 | 9,385 |

These sets overlap: polygon is inside unit identity; unit identity is inside district **except 250 records** that have
a verified unit id without a verified district (mostly Odisha 100, MP 70, TN 57). The "about 21,205 district-only"
figure is a linkage class that does **not** overlap the 11,599 polygon records (11,599 + 21,205 + 3,734 unlinkable = 36,538).

| Verified four-class | Pilot states | Other states |
|---|---:|---:|
| Labels | 7,786 | 25,673 |
| District verified | 7,364 | 22,594 |
| Unit identity verified | 3,911 | 16,910 |
| Certified polygon | 2,712 | 8,673 |
| Unit identity unresolved or candidate | 1,633 | 8,707 |

Per state and year: `data/audit/final_review_20261204/geography_counts_by_state_year.csv`.

## 6. Mapping accuracy checks
- 11,559 certified block records: polygon present for all, polygon district equals label district for all. Names
  differ from the polygon in 5 records (Bihar Bibhutipur / "BIBHUTPUR").
- 7,372 sub-district identities: code, district and name agree with the LGD tables for all.
- No official id serves two different units within one year and series. No unit-year repeats across series in the
  certified verified set.
- Tamil Nadu: firka and taluk series are separate; no TN record has a certified polygon.
- 8 collisions confirmed: Meghalaya 2020 East Khasi Hills (2 records), Assam Nowboicha / Telahi (6, LGD 2648). Leave unresolved.
- 9,289 candidate or ambiguous records stay uncertified.

## 7. Limits on the mapping
- Block polygons are Bharat Maps 2017 applied to 2020–2025 labels. A name and code match does not prove the boundary
  is unchanged.
- Some rows were upgraded from M7 `HISTORICAL_GEOMETRY_REVIEW` to certified. That rule was read, not independently tested.
- No validity period is published for either boundary layer beyond its vintage.

## 8. Tests
| Suite | Result |
|---|---|
| `level4_labels/tests` | 63 passed |
| `level4_geography/tests` | 35 passed |
| `level4_features/tests` (includes new real-data tests) | 33 passed |
| `tools/tests` | 119 run, **2 failures, 2 errors**: M1 legacy-asset expectations and the M0 "no collected data" check |
| `tools/verify_m0.py` | **FAIL** ("no collected data" check, which lists `.venv_geo` files among others) |
| `level_nwdp_bulk` tests | not run (that job was active) |

## 9. Outstanding operator decisions
1. RJ-2023 source precedence (section 4.1).
2. Release of MP-2025, RJ-2025 and Chhattisgarh records (4.4, 4.5).
3. Parser fix for the 2023 wrapped names before nationwide approval (section 3).
4. Tamil Nadu series for training. Recommended: taluk (national list 2023–2025). Firka has no better linkage (no
   LGD entity, no polygon).
5. Approval of the label and mapping snapshots.
