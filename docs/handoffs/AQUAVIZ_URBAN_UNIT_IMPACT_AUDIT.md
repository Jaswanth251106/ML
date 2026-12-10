# AquaViz Model 3: urban assessment units typed BLOCK in M7 (impact audit)

- **Date:** 2026-12-06.
- **Session:** Claude Code implementation session.
- **Status:** REVIEW PENDING. A separate verification session must confirm these findings, and the operator must approve any change.
- **What was left unchanged:** nothing in the original M6, M7 or M8 outputs was modified. The correction is a separate overlay with the status `PROPOSED_NOT_APPLIED`.

**Code:**
- `offline_followup/urban_units.py`
- runner: `offline_followup/run_followup.py --steps urban`

**Outputs, in `data/audit/offline_followup/`:**
- `urban_unit_evidence.csv` — each quote, with a check that it is still in the page text.
- `urban_unit_correction_overlay.csv` — one row per affected label record.
- `unit_type_identity_coverage_with_urban_overlay.csv`
- `followup_summary.json` → `urban`

## 1. Summary

| Question | Answer |
|---|---|
| M7 crosswalk rows (four states) typed BLOCK with a unit name containing "URBAN" | 47 |
| All four-state label records with such a name (including records outside the crosswalk) | 80 |
| Distinct units | 11: Madhya Pradesh (MP) 4, Rajasthan (RJ) 7. Odisha and Tamil Nadu: none |
| Of the 47 crosswalk rows: confirmed by the record's own document | 13 |
| Of the 47: supported by a report from the same year | 6 |
| Of the 47: review required (evidence is only about other years) | 21 |
| Of the 47: quarantined (official evidence conflicts) | 7 |
| Independently confirmed by a separate session | 0 (not yet) |
| Official GEC unit IDs assigned | 0. None is published, and none was invented |
| LGD administrative links held by these units | 0. No shared LGD block ID can collide |

The 19 confirmed or supported crosswalk rows have official evidence at unit level (13 + 6). Across all 80 records the split is:
- 26 confirmed in their own document;
- 19 supported by a same-year report;
- 21 review required;
- 14 quarantined.

## 2. Official evidence

Every quote below was re-checked against the cached page text of the official PDF, and all 7 were found. Pages are PDF pages.

| ID | Document, page | Quote | What it establishes |
|---|---|---|---|
| MP-2023-p76 | MP-2023 p.76 | "313 administrative blocks and 4 urban areas i.e Bhopal, Indore, Gwalior and Jabalpur." | The four MP urban units, by name |
| MP-2024-p83 | MP-2024 p.83 | same sentence | same, for 2024 |
| MP-2025-p79 | MP-2025 p.79 | same sentence | same, for 2025 |
| RJ-2023-p11 | RJ-2023 p.11 | "In the year 2022, 07 (seven) new urban assessment units have been added apart from 295" | Count only. Urban units exist from 2022 |
| RJ-2023-p44 | RJ-2023 p.44 | "Annexure-II Ground Water Resources of Urban Cities, Rajasthan-2023" | A table of urban units that lists all 7 RJ units by name |
| RJ-2025-p79 | RJ-2025 p.79 | "302 (295 blocks + 07 Urban units)" | Count only |
| RJ-2025-p89 | RJ-2025 p.89 | "Table: 6.3 Urban assessment units and SoE" | A table of urban units that lists all 7 RJ units by name |

**Conflicting official evidence:**
- RJ-2025's annexure rows (PDF pp.126–136) print **BLOCK** in the unit-type column for all 7 `*_URBAN` units.
- The same report's Table 6.3 lists them as urban units.
- Both kinds of evidence are unit-specific, so the 2025 RJ urban records are **quarantined** rather than corrected.

**Lowest-precedence evidence:** the National Compilation's per-state note lists "Blocks" for MP and RJ. It gives one type per state and does not address the urban units that the state reports describe separately, so it has the lowest precedence.

**The name suffix is not evidence:** "URBAN" in a name only selects a record as a candidate. If a record has no unit-level official evidence, its type is left unresolved; it is not set to URBAN.

## 3. Affected units and status (record level)

| Unit | 2020 (CGWB list) | 2022 (CGWB list) | 2023 | 2024 (CGWB list) | 2025 |
|---|---|---|---|---|---|
| MP Bhopal / Gwalior / Indore Urban | REVIEW | REVIEW | CGWB list SUPPORTED; MP-2023 CONFIRMED | CGWB list SUPPORTED; MP-2024 CONFIRMED | CGWB list SUPPORTED; MP-2025 CONFIRMED |
| MP Jabalpur Urban | not listed (see §6) | REVIEW | same as above | same as above | same as above |
| RJ Ajmer, Bikaner, Jaipur, Jaisalmer, Jodhpur, Kota, Udaipur Urban | – | REVIEW | CGWB list SUPPORTED; RJ-2023 CONFIRMED (2 tables per unit) | REVIEW (no same-year state report) | CGWB list and RJ-2025 both QUARANTINED |

The per-record list is in `urban_unit_correction_overlay.csv`. For each record it gives:
- state, district, published name and source document;
- original M7 type, printed type, original identifier and identity status;
- the evidence IDs (own document, same year, other years) and the conflicting evidence;
- the proposed type and the typed identity key;
- `independently_confirmed` = NO and `application_status` = PROPOSED_NOT_APPLIED.

## 4. Downstream impact

These are counts only. The input files were read streaming and filtered by column, and none was changed.

| Dataset | Rows | Affected | By evidence status |
|---|---:|---:|---|
| M6 four-state label records | 12,523 | 80 | confirmed 26, supported 19, review 21, quarantined 14 |
| M7 `label_geography_crosswalk.csv` (four states) | – | 47 (all typed BLOCK) | 13 / 6 / 21 / 7 |
| M7 `assessment_unit_mapping_readiness.csv` | 12,523 | 80 | – |
| M7 identity registry: four-state units with "URBAN" in a published name | – | 22 unit refs | – |
| M8 `unit_level_features.csv` (Tier A) | 870 | **0** | – |
| M8 `district_approximate_features.csv` (Tier B) | 2,605 | 24 | confirmed 4, supported 6, review 14 |
| M8 `training_examples.csv` | 2,605 | 24 (all Tier B) | as above |
| M8 `training_eligibility.csv` / `label_environment_linkage.csv` | 10,353 | 47 | 24 Tier B; 23 already excluded (Tier C) |

**Class distribution when the urban units are separated:**
- Tier A is unchanged.
- Tier B changes as follows:

| Class | With urban units | Urban units separated |
|---|---:|---:|
| Safe | 741 | 738 |
| Semi-Critical | 200 | 197 |
| Critical | 109 | 105 |
| Over-Exploited | 685 | 671 |

**Ambiguous matches:** the affected records have these M7 identity statuses:
- CANDIDATE: 31
- UNRESOLVED: 30
- UNIT_AS_PUBLISHED_PARENT_VERIFIED: 19

None is IDENTITY_VERIFIED, which is why none reaches Tier A.

**Potential duplicate identities:**
- Shared LGD IDs: 0, since none of these units has an LGD link.
- Same-name units: Indore Urban and the Indore block share a district in every year (8 records). In Tier B both receive the same district-level features. This is not an identity collision (the keys differ), but it is a modelling caveat.

**Typed-identity collisions:**
- The overlay adds **none**.
- 5 pre-existing collisions remain, each a unit printed twice in one document with the same category:
  - Jaisalmer urban is in RJ-2023's urban table (`JAISALMER_URBAN`) and its main annexure (`JAISALMERURBAN`). The two spellings prevented M6 from marking one as a duplicate.
  - Trichy North and Trichy South are each printed twice on TN-2024 p.88 and TN-2025 p.92.
- These are listed in `followup_summary.json` (`collisions_before_overlay` / `collisions_after_overlay`) for M6 review. They were not merged.

## 5. Correction logic (implemented and tested)

In `offline_followup/urban_units.py`:
- `verify_evidence`: re-checks every quote against the page text and lists the unit names printed in each urban table.
- `classify` / `overlay_row` / `build_overlay`: produce one overlay row per affected record. The row is deterministic, has an ID of the form `OV-<sha256>`, keeps every original value, and assigns no official ID.
- `apply_overlay`:
  - returns copies with `effective_unit_type`;
  - computed from the original field and the overlay only, so applying it twice gives the same result (idempotent);
  - rows without an overlay keep their type (BLOCK stays BLOCK);
  - a missing type becomes `UNRESOLVED`.
- `collisions`: finds typed identity keys claimed twice within one document and year.
- `training_unit_type_problems`: refuses QUARANTINED, UNRESOLVED_REVIEW and UNRESOLVED rows, and any mixture of types. It reuses `offline_preparation.geography.hierarchy.assert_same_unit_type`.
- **Unit types kept distinct:** BLOCK, URBAN_AREA, TALUK, FIRKA and MANDAL are never merged. `forecasting.build_rows` excludes UNRESOLVED_REVIEW (21) and QUARANTINED (14) rows.

**Tests:** 9 in `offline_followup/tests/test_urban_ocr_forecast.py::UrbanOverlay`. They cover:
- quote checking;
- supported urban units staying URBAN and blocks staying BLOCK;
- same-year support;
- that the name suffix alone is not evidence;
- quarantine of conflicting evidence;
- preservation of original values;
- idempotence and unknown types staying unresolved;
- the no-collision check;
- refusal of mixed training sets.

## 6. Remaining ambiguities

1. **RJ 2025 (14 records, quarantined).** The report's own urban table conflicts with its BLOCK type column, and the operator must decide which governs. The balance of evidence favours URBAN: the stated 295 + 7 split, Table 6.3, and RJ-2023's urban annexure. The rule here does not decide.
2. **MP 2020 and 2022, and RJ 2022 and 2024 (21 records, review).** Only statements from other years cover these.
   - RJ-2023 p.11 says the 7 urban units were added "in the year 2022", which supports RJ 2022 but is not unit-level for that list.
   - RJ 2024 has no state report in the label set. `RJ-2024-RQ` exists in raw data but was not extracted.
3. **MP 2020 list has no "Jabalpur Urban".** That list types a unit "JABALPUR" as BLOCK (LGD block 3866). Whether it is the urban area or the Jabalpur block is not established.
4. **Other states are outside this audit.** 157 crosswalk rows nationwide have "URBAN" in the name; only the 47 four-state rows were audited.
5. **The type statement in a report table** ("Blocks/Urban areas") versus the generic compilation note: this precedence rule is proposed here and needs the reviewer's agreement.

## 7. Required independent review

- [ ] Re-open the 7 cited pages and confirm the quotes and the unit lists.
- [ ] Confirm the evidence status of each of the 80 overlay rows.
- [ ] Agree the precedence rule (unit-level state report > generic compilation note) and the RJ 2025 quarantine.
- [ ] Re-run the tests: `.venv\Scripts\python.exe -B -m unittest discover -s offline_followup/tests -t .`

## 8. Safe correction application plan (not executed)

1. After review, the operator records approval in a decision record (for example ADR-0017) that lists the overlay rule version (`urban-overlay-1`) and the SHA-256 of `urban_unit_correction_overlay.csv`.
2. **Apply the overlay as a new derived layer.** Write a new versioned crosswalk, for example `label_geography_crosswalk_v2_urban.csv`, as `crosswalk + overlay`. Do not edit `label_geography_crosswalk.csv` itself.
3. **Run that step only when no collector or M8 build is running** (RAM ≥ 2 GiB). The crosswalk is about 43,000 rows.
4. **Rebuild the M8 feature tables from the versioned crosswalk** as new files. Expected effect:
   - 24 Tier-B rows change type: 10 move to URBAN_AREA; 14 become unresolved and leave the BLOCK set.
   - Tier A is unaffected.
5. Keep URBAN_AREA as a separate experiment. It has 4–11 rows a year, far too few to train on alone, so in practice urban units are excluded from training. They are never pooled with blocks.
6. Record the change in the M6/M7 handoffs. A separate session verifies it.
