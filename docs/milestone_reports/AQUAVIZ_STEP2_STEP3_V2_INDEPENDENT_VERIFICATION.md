# Independent Verification Report — Step 2 v2 (publication dates) and Step 3 v2 (environmental corrections)

## 1. Summary
- **Milestone ID:** Step 2 corrective release `step2_v2_20261210`; Step 3 corrective release `step3_v2_corrections_20261210` (ADR-0017 H12 pilot).
- **Responsible session:** separate Claude Code verification session. It was started fresh and does not continue either implementation conversation (ADR-0013).
- **Role:** verification. The session was read-only on all implementation code, data, checkpoints, tests and governance files. The only repository file written is this report.
- **Date and time:** 2026-12-10, about 15:00–16:30 IST (UTC+05:30).
- **Resulting status:** both releases stay **REVIEW PENDING**. Final authorization is the operator's. Step 4 is **not** started and **not** marked complete.

### Verdicts

| Release | Implementation correctness | Scientific validity | Overall |
|---|---|---|---|
| **Step 2 v2** | **PASS.** Byte-identical rerun; every count reproduced independently. | Conditional. The 2017 polygon vintage is unproven; posting dates are a conservative proxy; class mix is heavily confounded with state. | **CONDITIONAL PASS** |
| **Step 3 v2** | **PASS for accounting.** Every published count reproduced. Three logic defects were found (§3.4, §3.5, §3.7). | Not valid as released for three items: **MS4 acceptance**, the **"March–May" seasonal gate**, and the proposed **08:00/08:30 daily-rainfall rule**. | **CONDITIONAL PASS.** Usable only under the restricted policy in §I. Corrections H1–H4 are required before the Step 4 feature build. |

The difference between the two columns matters. Almost every published Step 3 number is arithmetically correct, but three of the scientific rules behind those numbers are not supported by the data.

---

## A. Step 2 v2 verdict — CONDITIONAL PASS

### A.1 Reproduction
- **Rerun.** I ran `offline_followup/step2_v2_publication.build()` against a scratch copy of its seven inputs, so nothing in the repository was overwritten. All 16 summary fields match, including every `input_sha256` and `output_sha256`. The release is byte-reproducible.
- **Independent script.** `verify_step2.py` (in the session scratchpad) re-derives everything without importing the module.

| Check | Result |
|---|---|
| Rows with v2 date ≠ inventory `publication_date` | **0** |
| Rows whose date changed v1 → v2 | **4,408** (881 eligible). Same set as `publication_date_discrepancies.csv`. |
| By document | CGWB-BLOCK-2023 762, MP-2024 317, OD-2024 314, TN-2024 1,200, MP-2025 317, RJ-2025 298, TN-2025 1,200 |
| Any date moved earlier | **0** (every correction is later, so conservative) |
| v1 columns changed other than the date | **none** (category, eligibility, exclusion and source fields unchanged for all 8,870 rows) |
| `source_document_sha256` equals the inventory hash | all rows |
| Rows with `earliest_verified_availability` later than the cited date | 0 |
| National CGWB document dates overridden by a witness | **0**. The cited date is preserved and the witness only fills `earliest_verified_availability`. |

### A.2 Independent corroboration of the posting dates
Every label PDF was re-hashed, and all 25 match the inventory SHA-256. The CGWB upload filename is an epoch-millisecond timestamp (for example `1708419040870726391file.pdf` is 2024-02-20). For **all 20 Step 2 label documents**, that epoch equals the portal "posted" date:
- CGWB-BLOCK-2023 = 2025-01-10;
- MP/OD-2024 = 2025-04-02;
- TN-2024 = 2025-05-26;
- MP/RJ/TN-2025 = 2026-05-07;
- RJ-2023 = 2024-02-20.

The only mismatch is CGWB-NAT-2024: posted 2024-12-30, but the file was replaced on 2025-02-05. It is not a Step 2 label source.

**Limit.** The posting date is the date the *current file* was uploaded. It is an upper bound on public availability. Ministry press releases may have come earlier. Using it is conservative for leakage, so it can remove usable rows but cannot admit leaked ones.

### A.3 Earlier witnesses
- **Acceptance recomputed.** I recomputed the acceptance rule myself and got **1,490** accepted of 2,158, with **0 disagreements** and no self-witnesses.
- **The 87 RJ-2023 witnesses used for 2025 fitting.** I checked each pair:
  - 87 targets, one witness each. Every witness is from RJ-2023 (posted 2024-02-20), and its SHA-256 matches the inventory.
  - Category is equal in 87/87 pairs, district LGD code in 87/87, and normalised unit name in 87/87.
  - The target is the `primary_record_id` of the duplicate group in 87/87 pairs.
- **Source spot-check.** Five witnesses were sampled with seed 20261210 and checked against `text/RJ-2023/page_NNNN.txt`. The district, unit and category all match:

  | Page:line | District / unit | Stage of extraction | Category |
  |---|---|---:|---|
  | p66:l43 | Sawai Madhopur | 174.69 | OE |
  | p63:l31 | Jhunjhunu / Alsisar | 108.41 | OE |
  | p65:l67 | Rajsamand / Deogarh | 119.00 | OE |
  | p65:l63 | Rajsamand / Amet | 152.86 | OE |
  | p62:l71 | Jhalawar / Aklera | 99.97 | C |

- **No duplicate targets.** No witness creates a duplicate target: 0 duplicate `(state, unit_identity, year)` keys among the 2,183 eligible rows and among the 1,090 pool rows. This key is stronger than the builder's name-based key, which the JHUNJHUNU/JHUNJHUNUN spellings could otherwise have defeated.

### A.4 Exclusions, vintage and v1
- **Exclusions.** Eligibility is identical to v1 for all 8,870 rows. No conflicted record ID and no exclusion-manifest ID is in the pool. The five RJ-2023 conflict units contribute 0 rows for 2023. Sayla and Reodar appear only as 2022 rows, which were never in conflict. This is not a promotion.
- **Vintage.** All 2,183 eligible rows and all 1,090 pool rows are `BLOCK`, `LGD_BLOCK`, `polygon_vintage = 2017`. The restriction is preserved.
- **v1 unchanged.** `step2_label_candidates.csv` SHA-256 is `04d467cb…48ec` and `step2_crosswalk_candidates.csv` is `c8c13ffc…f7234`. Both equal the hashes v2 recorded as inputs, and their mtime of 11:06 predates v2. No hash of v1 was recorded before v2 existed, so "unchanged since 11:06" rests on the mtime plus this match. `m6_original_20261203/SHA256SUMS.txt` passes 5/5.

### A.5 Step 2 tests
- **Result.** `test_step2_m6_m7` plus `test_step2_v2_publication`: **24 tests, OK**, exit 0.
- **Coverage.**
  - Covered: date parsing, the cutoff formula, unknown-date handling, inventory equality, no backdating, target preservation, unit-year uniqueness, conflict non-promotion, the RJ witness count, chronological availability, the 2025 counts, Tier A only, and source hashes.
- **Gaps.**
  - Mostly artefact tests; no fixture test of `build()`.
  - The witness test does not assert district-identity status, LGD equality or year/state equality. I checked these independently in §A.3.
  - `test_source_immutability` compares against hashes the builder wrote itself.

**These are candidate label rows, not H12 training examples.** None has been matched to environmental features.

---

## B. Step 3 v2 verdict — CONDITIONAL PASS (restricted; corrections H1–H4 required)

### B.1 Groundwater accounting (independent stream over 28,207,703 rows)
- **Status counts.** All 21 `(code, mode, status)` cells and all 9 exclusion reasons reproduce exactly:
  - GGZ positive (opposite sign): **774,821**
  - GGZ zero: 145,349
  - GGZ above 500 m: 118,071
  - GGZ sentinel: 34,211
  - HGZ negative: 284
  - HGZ zero: 7,820
- **Elevation.** MS4 values above 500 m: **369,069** now accepted and 3,507 flagged (below -500 m). MSL: 201 values above 500 m in absolute terms, all negative and all flagged.
- **Station classes.** All expected 26,583, mixed ≥ 90% expected 2,179, mixed unstable 371, all reversed **144**. Odisha GW telemetric GGZ: **93 stations, 226,511 readings**. Rajasthan GW manual GGZ: 4. MP CGWB manual HGZ: 2.
- **Original measurements preserved.** The reconciled export partitions re-hash 35/35 against the Dec 9 manifest (28,207,703 rows). `quarantined_conflicts.csv.gz` (627 rows) is unchanged. No `abs()` is applied, and v2 writes no GWL data files, only audit CSV/JSON.
- **Manual/Telemetric** stay separate in every count, and the station key is agency-qualified.

### B.2 Rainfall export (all 35 files)
- **Files.** 35 on disk and 35 in the manifest, none missing, none extra, **0 `.part` files**.
- **Integrity.** Every file re-hashed (SHA-256 match 35/35), byte size matches 35/35, and every file decoded to the end of the gzip stream (35/35) with line counts matching the manifest (35/35). Total **57,565,887**.
- **Checkpoint reconciliation.** I used a scratch copy of `rainfall.sqlite` **plus its WAL**:
  - COMPLETE `pages.records` = 57,565,887, and the per-state totals equal the export exactly (KL 4,756,376; MP 9,441,356; OD 9,655,151; RJ 17,258,005; TN 16,454,999).
  - Window statuses: COMPLETE 74,153, SPLIT 72,705, REVIEW_REQUIRED 55 (TN 50, KL 5), CONFIRMED_EMPTY 807. Total pages 97,721, total records 67,658,887.
  - `PRAGMA integrity_check` returns `ok`.
- **WAL caution.** My first read used `immutable=1`, which skips the WAL. It returned 57,559,045 and an older status mix. The difference is **6,842 committed Kerala records that exist only in `rainfall.sqlite-wal`** (4.1 MB, 09:15:24). The main file alone is therefore *not* the checkpoint. See §D.
- **Staging folder.** The truncated `collection/partitions.__building__` was not treated as final.

### B.3 MPS correction
- **Regrouping.** I regrouped all MPS rows of MP, OD and RJ from the full export, using hashed identity `(agencyName, dataAcquisitionMode, stationCode, dataTime)` per state:

  | State | Raw rows | Accepted | Exact copies collapsed | Conflict groups (rows) |
  |---|---:|---:|---:|---|
  | MP | 956,796 | 956,671 | **117** | **4 (8)** |
  | OD | 511,019 | 511,019 | 0 | 0 |
  | RJ | 1,239,545 | 1,239,545 | 0 | 0 |
  | **Total** | 2,707,360 | **2,707,235** | 117 | 4 (8) |

  - The 2,707,360 total equals the earlier verifier's figure. The handoff's 2,707,354 is a typo, since its per-state figures sum to 2,707,360.
  - Every row is in mm, and there are no nulls.
- **Accepted export.** 21/21 partitions match on hash and rows (2,707,235). Every row is MPS, and every `raw_file` is under the WRIS `rainfall/` collection (no NWDP).
- **Quarantine.**
  - SHA-256 `9f6419bd…7d0f` matches the manifest.
  - **All 8 rows were checked against their raw page and row.** In every pair, every field is identical except `dataValue`: same `datatypeCode`, `description`, station, agency, mode and coordinates. These are genuine source conflicts, so quarantine without choosing a value is correct.
  - The same NCA page also repeats other dates, and the stray 5.4 also appears as 09-21. That suggests misdated rows in the NCA Aug–Sep 2021 telemetric feed beyond the 4 quarantined groups.
- **Identity.** It contains agency, acquisition mode, station and the exact timestamp. Product is implicit because the scan filters `datatypeCode = MPS`. Nothing else in the record separates rows. This is adequate.
- **Telemetric MPS.** The accepted export contains **1,084,178 Telemetric MPS rows** in the same partitions, distinguished only by the `acquisition_mode` field. NCA telemetric rows are described "MANUAL-Rainfall - SRG", which contradicts the mode. Step 4 must filter `Manual` explicitly.

### B.4 Coverage sensitivity
- **Reproduction.** I recomputed every cell of `mps_h12_coverage_sensitivity_80_90_95.csv` from the accepted export, and all match: 2025 at 90% gives **MP 102, OD 13, RJ 273**.
- **Thresholds.** They use real window lengths: 365, 365, 365 and **366** days, giving 293/330/348 for 2025.
- **Station coverage, not eligibility.** These are station counts. They are not BLOCK-level model eligibility, which remains **UNKNOWN** until Step 4 joins stations to Tier A polygons.

---

## C. Independently reproduced row counts

| Item | Claimed | Reproduced |
|---|---:|---:|
| Step 2 rows / eligible | 8,870 / 2,183 | 8,870 / 2,183 |
| Changed dates (all / eligible) | 4,408 / 881 | 4,408 / 881 |
| 2025 pool: cited + witness = total | 1,003 + 87 = 1,090 | 1,003 + 87 = 1,090 |
| BLOCK units / LGD districts | 546 / 98 | 546 / 98 (MP 52, OD 29, RJ 17) |
| Safe / Semi-Critical / Critical / Over-Exploited | 776 / 105 / 22 / 187 | 776 / 105 / 22 / 187 |
| GWL rows | 28,207,703 | 28,207,703 |
| MS4 values above 500 m now accepted | 369,069 | 369,069 (but see §E.1) |
| Positive GGZ excluded | 774,821 | 774,821 |
| Odisha all-reversed stations / readings | 93 / 226,511 | 93 / 226,511 |
| RJ 2025 manual: ≥ 4 readings / 2-reading | 389 / 5,263 | 389 / 5,263 |
| Rainfall export rows / files | 57,565,887 / 35 | 57,565,887 / 35 |
| MPS accepted / copies / conflict groups (rows) | 2,707,235 / 117 / 4 (8) | 2,707,235 / 117 / 4 (8) |
| 2025 MPS ≥ 90% (MP / OD / RJ) | 102 / 13 / 273 | 102 / 13 / 273 |

**2025 fitting pool by state and class** (new; relevant to Step 4 class support):

| State | Safe | Semi-Critical | Critical | Over-Exploited |
|---|---:|---:|---:|---:|
| Madhya Pradesh | 358 | 86 | 8 | 44 |
| Odisha | 409 | 9 | **0** | **0** |
| Rajasthan | 9 | 10 | 14 | 143 |

State almost determines the class. Critical has only 22 rows across 2 states.

---

## D. Source-integrity findings

| Object | Evidence | Result |
|---|---|---|
| Step 2 inputs (7 files) | SHA-256 vs v2 summary | match |
| Label PDFs (25) | SHA-256 vs inventory | match |
| `m6_original_20261203` | `sha256sum -c` | 5/5 OK |
| Reconciled GWL export | 35 partitions vs Dec 9 manifest | 35/35 match |
| Rainfall export v2 | 35 files vs manifest | 35/35 match |
| MPS v2 export + quarantine | 21 files + quarantine vs manifest | match |
| `rainfall.sqlite` | SHA-256 `fb1a41c8…4740`, size 136,527,872, mtime 09:14:33 | Size and mtime equal `logs/step3_v2/checkpoints_before.txt` |
| `rainfall.sqlite-wal` | SHA-256 `959b59d4…6613`, 4,140,632 bytes, mtime 09:15:24 | **Not covered by the pre-run record** |
| `groundwater.sqlite` | SHA-256 `c78020b2…9b2e`, mtime 09:52:20 | Equal to the pre-run size and mtime. It differs from the Dec 9 manifest hash because of run 477 activity that morning, as the earlier verifier noted. |
| Run 477 | read-only query | Unchanged from Phase 0: RUNNING, `ended_utc` NULL; IN_PROGRESS 1, RETRY_PENDING 556, REVIEW_REQUIRED 4, VERIFIED_COMPLETE 24,311. The lock holds PID 16052, which is not running. |

Limits of the integrity evidence:
1. **No pre-run SHA-256 exists** for the checkpoints. Only size and mtime were recorded, so "unchanged during v2" rests on metadata. The hashes above are the first content fingerprints and can serve as the baseline from now on.
2. **The committed rainfall state lives partly in the WAL.** Any future integrity record must hash the main file and the WAL together. The WAL must never be deleted or moved separately.
3. `rainfall.sqlite-shm` changed at 13:46, from the implementation's `mode=ro` export reads. This is benign (WAL index only), but it shows that `mode=ro` is not write-free for WAL databases.
4. There is no whole-tree hash of `data/raw`. Raw archives were only sampled: the RJ-2023 PDF and the 8 MPS quarantine source pages.

---

## E. Scientific assumptions and unresolved restrictions

### E.1 GGZ sign and MS4 (new evidence)
- **No documentary support.** The source describes GGZ only as `"GPRS-Water Level", m` and HGZ as `"MANUAL-Water Level", m`. No datum or sign is stated, and no official field definition exists in the repository. (`config/m8_feature_config.json` cites only M2/M1 empirical observations.)
- **Physical test.** If a series is depth, its magnitude should be larger before the monsoon (Apr–May) than after it (Oct–Nov) of the same year. Station-years with both seasons:

  | Series | Station-years | \|pre\| > \|post\| |
  |---|---:|---:|
  | HGZ manual, all positive (reference depth) | 24,312 | 80.6% |
  | HGZ telemetric, all positive | 3,896 | 85.8% |
  | **GGZ telemetric, all negative** | 10,384 | **75.9%** |
  | GGZ telemetric, mixed | 7,641 | 68.8% |
  | **Odisha GW GGZ telemetric, all positive (the 93 reversed stations)** | 124 | **76.6%** |
  | Other all-positive GGZ (non-Odisha) | 55 | 38.2% |

  - **Conclusion.** Treating negative GGZ as depth below ground is *physically consistent* with recharge seasonality, but it remains **empirical**, not documented. The status `SIGN_CONVENTION_EMPIRICAL` is correct.
- **MS4 is derived from GGZ, not measured.** At all 388 stations that report both, `MS4 + GGZ` has a standard deviation of **exactly 0.0**. MS4 equals a constant minus GGZ, a transform that treats GGZ as positive-down depth.
  - For negative-GGZ stations this makes MS4 = C + |GGZ|. MS4 is then **higher pre-monsoon than post-monsoon in 93.5% of station-years**, the opposite of a real water-table elevation.
  - Example: MP station MPNHPGW0101 has C = 552.9 m, mean GGZ = -18.0 and mean MS4 = 570.9. That is 18 m above C.
  - **The 369,069 MS4 values accepted by v2 are therefore not valid AMSL water levels** for those stations, and they carry no information beyond GGZ.
  - The datum-specific range check is coded correctly, but its scientific premise (that MS4 is an independent AMSL measurement) is false.
- **MSL.** 9,055 of its 9,080 finite values are negative despite the "AMSL" label. It is unusable, as the handoff says.

### E.2 Seasonal gate (defect in v2 logic)
- **What the code does.** `season_bits` tests the **month only**. In the H12 window (1 April T-2 to 31 March T-1), "March–May" is therefore satisfied by a **March T-1** reading. That reading falls *after* the October–December T-2 post-monsoon reading and belongs to the next hydrological cycle.
- **What the test does.** `test_both_premonsoon_definitions_are_kept_separate` asserts this behaviour: March plus November passes regardless of order.
- **Stations that pass "March–May" only through March T-1:**

  | Target year, series | "March–May" (reported) | Of which via March T-1 only | Same-cycle Apr–May T-2 + Oct–Dec T-2 |
  |---|---:|---:|---:|
  | RJ 2025 telemetric | 434 | **263** | 171 |
  | MP 2025 telemetric | 1,194 | **214** | 980 |
  | MP 2023 telemetric | 296 | **246** | 50 |
  | OD 2023 telemetric | 332 | 129 | 203 |
  | Manual, all state-years | — | 0–4 | ≈ "March–May" |

- **"April–June" is almost the same-cycle definition**, since June adds little except for Odisha manual 2022 (404 vs 264).
- **Neither published definition violates the cutoff.** All their months lie inside the window. The defect is mixing hydrological cycles, not leakage.
- The ≥ 4 gate counts readings, not distinct days. This was checked and is **not** material: counts by distinct days are identical for every pilot cell.

### E.3 Rajasthan reading-count sensitivity
- **Two-reading stations.** All 5,263 stations in the 2025 two-reading population are genuine same-cycle pairs: an April–May T-2 reading plus an October–December T-2 reading, on distinct days, with none relying on March T-1.
- **Why they fail the primary gate.** Rajasthan manual wells are read twice a year. Of the manual stations in the 2025 window, 4,056 have exactly 2 readings and 1,475 have 3. The ≥ 4 gate excludes the network's own monitoring design.
- **What two readings support.** A pre/post pair supports pre-monsoon depth, post-monsoon depth and seasonal fluctuation. It does not support intra-annual dynamics.
- **Recommendation.** It is scientifically appropriate as a separately reported variant with a restricted feature set. It must **not** replace the approved ≥ 4 primary gate without operator approval.

### E.4 MPS daily semantics
MPS is not one product. Measured on accepted Manual MPS:

- **State agencies** (MP SW 179k readings at 08:00; RJ SW 657k at 08:00 and 79k at 08:30; Odisha 18k at 08:30 and 7.5k at 08:00):
  - One reading per day, consistent with a 24-hour SRG total. The source does not state this.
- **RJ SW reports both 08:00 and 08:30 on 63,694 station-days.**
  - 59,418 are equal. On rainy days, 7,831 of 12,107 (65%) are equal, so mostly one total is reported twice.
  - 4,276 differ, 2,337 of them with one value zero. These are unexplained.
  - Summing would double-count.
- **CWC mixes regimes on different days:**

  | Regime | Station-days (MP / OD / RJ) |
  |---|---|
  | 08:30 only | many |
  | Full 3-hourly at synoptic hours (02:30–23:30) | 32,541 / 8,375 / 7,235 |
  | Hourly | |
  | 08:30 + 17:30 or 20:30 | |
  | 08:00 + 13:00 + 18:00 | |

  - **In 3-hourly windows, the values are interval amounts, not cumulative counters.**
    - Of 16,024 complete rainy 24-hour windows (11:30 previous day to 08:30), only 17% are non-decreasing.
    - 79% contain a drop larger than 1 mm, and the 08:30 value is the maximum in only 26%.
  - **The 08:30 value on 3-hourly days is a 3-hour interval, not a daily total.**
    - Example: CWC 004-NDBHP, window ending 2023-06-24 08:30, has 0 / 2.6 / 12.8 / 1.8 / 0 / 0 / 0 / **0.0**.
    - The handoff's example rule ("use only the 08:00 or 08:30 reading as the daily total") would record 0 mm for a 17.2 mm day.
    - CWC days with only an 08:30 reading are similar in size to complete 3-hourly daily sums (median 8.6 vs 12.0 mm). That is consistent with those days being 24-hour totals, but it is not proof.
- **Conclusion.** **Daily summation is not certified.**
  - Days-with-observation coverage, which v2 computes, is unaffected.
  - Any daily-total rule must be defined per agency and per station-day regime.

### E.5 Other restrictions
- **Earlier verdicts stand.** The 2017 polygon vintage and Tier A/B separation stand. ET stays `SCIENTIFIC_DEFINITION_UNVERIFIED`, with no v2 code path using it.
- **NWDP was not merged.** No v2 module or manifest references it, and all MPS provenance is WRIS.
- **The 55 TN/KL REVIEW_REQUIRED windows** are outside the pilot.

---

## F. Regression-test results (run by this session)

| Command | Result |
|---|---|
| `python -B -m unittest offline_followup.tests.test_step2_m6_m7 offline_followup.tests.test_step2_v2_publication -v` | **24 tests, OK** (exit 0) |
| `python -B -m unittest discover -s offline_followup/tests -t .` | **82 tests, OK** (exit 0) |
| `python -B -m unittest offline_followup.tests.test_step3_v2_corrections level2_rainfall.tests.test_rainfall_export_integrity` | **11 tests, OK** |
| `python -B -m unittest discover -s level2_rainfall/tests -t .` | **24 tests, 1 FAIL** (exit 1): `test_cli_refuses_without_approval_and_sends_nothing`, line 280 |
| Six-module set (step2 ×2, step3_v2, step3_env_qa, rainfall_export_integrity, rainfall_collector) | 55 tests, 1 FAIL (the same test). The handoff's "56" used an unrecorded module list. |

**The stale test is obsolete.**
- `config/rainfall_four_state_queue.json` records `approved: true`, `approved_on 2026-12-04T05:38:42Z`, via the operator command.
- The test contains **two** obsolete assertions:
  - `q["live_collection_approval"]["approved"]` is false, against the **live** config.
  - The **real** `data/checkpoints/rainfall.sqlite` does not exist.
- The approval record must not change. The test needs a targeted correction (H5).

**Step 3 test gaps:**
- No test of the cross-cycle season ordering, of H12 boundary dates, of MS4/GGZ derivation, of MSL's negative majority, or of `step3_v2_station_sign.py`.
- A stale comment says "HGZ positive → verified".

---

## G. Remaining operator decisions (decision register)

| # | Item | Current evidence | Risks | Recommended option | Operator approval? | Blocks Step 4? |
|---|---|---|---|---|---|---|
| 1 | **GGZ sign policy** | No official definition. The seasonal test supports negative = below ground (75.9% vs 80.6% for the HGZ benchmark). | The convention is still undocumented; mixed stations are weaker (68.8%). | Accept negative GGZ as depth, labelled EMPIRICAL, only for stations classed "all expected" or "≥ 90% expected". Keep mixed-unstable stations out. Record the empirical basis in Step 4 outputs. | Yes | Yes, until decided |
| 2 | **Odisha 93 reversed stations** | All readings positive; seasonal behaviour matches depth (76.6%). | Flipping without a source definition; 124 station-years of evidence only. | Keep them excluded from the primary series. Offer them as a separately flagged sign-flipped sensitivity variant. Do **not** flip the 55 non-Odisha all-positive station-years (38.2%). | Yes | No (default: excluded) |
| 3 | **Pre-monsoon definition** | Month-only "March–May" admits cross-cycle March T-1 readings (§E.2). | Pre/post pairs from different monsoons; inflated telemetric counts. | **Same-cycle pre-monsoon = 1 April–31 May T-2**, post = 1 October–31 December T-2, pre before post. Optionally record June T-2 as a flagged pre-monsoon for Odisha and Rajasthan, where onset is mid-June to early July. Keep March T-1 as a separate end-of-window "recession" reading, never as the pair's pre-monsoon value. It is cutoff-compatible for all three states. | Yes | **Yes** (the gate needs H2) |
| 4 | **≥ 4 vs ≥ 2 readings** | The RJ 2-reading population is genuine same-cycle pairs (5,263 vs 389 in 2025). | Fewer within-year observations; not comparable to the ≥ 4 variant. | Keep ≥ 4 as primary. Approve ≥ 2 same-cycle manual as a **separately reported** variant limited to pre, post and fluctuation features. | Yes | No (primary unchanged) |
| 5 | **Rainfall observed-day completeness** | 80/90/95% reproduced; 80 vs 90% adds few stations (MP +4, OD +1, RJ 0 in 2025). | Odisha manual MPS has only 13–19 stations in 2023–2025. | Adopt ≥ 90% as primary, ≥ 80% as sensitivity. Never zero-fill. Report Odisha rainfall coverage as the main weakness. | Yes | Yes (threshold must be fixed) |
| 6 | **MPS daily aggregation** | Mixed regimes; CWC 3-hourly values are intervals; RJ SW 08:00/08:30 mostly duplicates (§E.4). | Undercounting (08:30-only rule) or double-counting (naive sum). | Do not build daily sums yet. For Step 4 v1, use day-count features or single-reading-regime stations only (state SW agencies, one reading per date). Define a CWC rule (sum of a complete 8-interval window) and an RJ SW rule (equal pair → one value; unequal pair → quarantine) in a later reviewed change. | Yes | Blocks rainfall-*amount* features, not day coverage |
| 7 | **Groundwater run 477** | RUNNING, no owner; 556 RETRY_PENDING; 7 recovered RJ windows not in the export. | A resumed collector during Step 4 would change inputs. | Option C (abandon now; offline re-export later), or B. Do not resume during Step 4. | Yes | No, if Step 4 pins `reconciled_five_state_v1_20261209_v1` |
| 8 | **Stale approval test** | Two obsolete assertions (§F). | A permanently red suite hides real failures. | Targeted test fix (H5). Do not change approval records. | Implementation fix only | No |
| 9 | **Historical polygon vintage** | 2017 Bharat Maps polygons applied to 2022–2025. | Boundary drift for unchanged names. | Keep `polygon_vintage = 2017` on every row and report it as a limitation. | Already restricted | No |
| 10 | **Historical environmental availability** | The 2025 pool's training targets (2022, 2023) use the sparsest GWL years. MP manual ≥ 4: 19 (2022), 2 (2023); MP telemetric 2022: 0; MP telemetric 2023 same-cycle: 50. | Most MP fitting rows may abstain; feature-matched counts are unknown. | Step 4 must report block-level abstention per state and year **before** training, and pause if class support is inadequate. Critical has 22 rows and Odisha has 0 Critical or Over-Exploited. | No (reporting) | Not to begin; yes to train |

---

## H. Exact corrections still required (implementation; none made by this session)

1. **H1 — Block MS4 (and keep MSL blocked) in the primary feature set.** Treat MS4 as a GGZ-derived quantity:
   - status `DERIVED_FROM_GGZ_NOT_INDEPENDENT`;
   - withdraw the "369,069 newly valid" claim;
   - record the MS4 + GGZ = constant evidence (§E.1) in the Step 3 audit.
2. **H2 — Fix the seasonal gate in `step3_env_qa_v2.py`** (and `feature_eligibility.py` where shared):
   - Test pre-monsoon on the same-cycle months (April–May, optionally June, of the window's first year) using **year-aware** dates.
   - Require pre before post within the window.
   - Report March T-1 separately.
   - Replace the order-agnostic test with ordering tests.
   - Recompute `gwl_h12_station_coverage_by_season_definition.csv` as a new version.
3. **H3 — Remove the "08:00/08:30 reading as daily total" suggestion** from the handoff and decision text. Add the regime evidence (§E.4). Mark MPS daily totals `INTERVAL_SEMANTICS_REGIME_DEPENDENT` until a per-agency rule is reviewed.
4. **H4 — Checkpoint integrity records must hash the database and its `-wal` together** (and report the `-shm` change). Adopt the §D hashes as the baseline.
5. **H5 — Correct `test_cli_refuses_without_approval_and_sends_nothing`.** Build an unapproved queue fixture inside the sandbox, and assert that no checkpoint appears **in the sandbox**. Leave `config/rainfall_four_state_queue.json` untouched.
6. **H6 — Documentation fixes.**
   - The handoff total "2,707,354" should read 2,707,360.
   - Record the six test modules used.
   - Correct the stale "HGZ → verified" test comment.
   - Add Step 2 fixture tests for witness district/LGD equality.

## I. May Step 4 begin?

**Step 4 dataset construction may begin only under the restricted policy below, after H1–H3 are applied and independently checked, and after the operator decides items 1, 3 and 5.** Model training stays blocked until the Step 4 class-support and abstention report is reviewed.

Restricted feature policy:
- **Labels.** `step2_v2_20261210` Tier A BLOCK candidates only, under ADR-0017 availability rules, with `polygon_vintage = 2017` carried on every row. The 1,090 rows are *candidates*. Count them per class, state and year after environmental matching.
- **Groundwater.** GGZ (negative, EMPIRICAL) plus HGZ (positive) depth only, from stations classed "all expected" or "≥ 90% expected".
  - Manual and Telemetric kept in separate variants.
  - The 627 RJ conflicts excluded.
  - Gate: ≥ 4 readings with a **same-cycle** pre/post pair.
  - The ≥ 2 Rajasthan variant reported separately if approved.
  - **No MS4 or MSL.** Odisha reversed stations only as a flagged sensitivity variant.
- **Rainfall.** Manual MPS only, filtered on `acquisition_mode = Manual`.
  - The observed-day completeness gate at the approved threshold; missing days never zero-filled.
  - **No daily-amount features** until the regime rule (item 6) is reviewed.
  - Conflict quarantine kept. GPC, GPR, MPM, IPC and MPA excluded.
- **Excluded inputs.** ET disabled; NWDP not merged; TN and KL outside the pilot.
- **Pinned versions.** Inputs are pinned to `reconciled_five_state_v1_20261209_v1`, `export_v2_20261210` and `step3_mps_v2_20261210`. No collector is resumed during Step 4.

## 2. Files created
| Path | Purpose |
|---|---|
| `docs/milestone_reports/AQUAVIZ_STEP2_STEP3_V2_INDEPENDENT_VERIFICATION.md` | This report (the only repository write) |

Working scripts and results stayed in the session scratchpad, outside the repository: `verify_step2.py`, `verify_gwl.py`, `verify_rain.py`, `verify_mps_semantics.py`, `verify_ggz_ms4.py`, `verify_ggz_season.py`, and their JSON results.

## 3. Files modified
None.

## 4. Files removed
None.

## 5. Commands executed (key)
```text
step2_v2_publication.build(<scratch copy of inputs>)                -> exit 0; 16/16 summary fields match incl. all SHA-256
verify_step2.py (independent)                                       -> exit 0; all counts in §A/§C
verify_gwl.py (stream 28,207,703 rows)                              -> exit 0; all counts in §B.1, §E.2
verify_rain.py (35 files + checkpoint)                              -> exit 0; 57,565,887 rows; 35/35 hash/rows/gzip
sqlite on scratch copy of rainfall.sqlite + -wal                    -> COMPLETE 57,565,887; integrity_check ok
verify_mps_semantics.py                                             -> exit 0; coverage 12/12 match; regimes §E.4
verify_ggz_ms4.py / verify_ggz_season.py                            -> exit 0; §E.1
unittest commands                                                   -> see §F
```
Not done:
- no collector or API call;
- no checkpoint write (rainfall read via a scratch copy, groundwater via `immutable=1` with no WAL present);
- no commit, no package installation, no training.

## 6. Blockers
- H1–H3 and operator items 1, 3 and 5 block the Step 4 *feature build*.
- Item 10 (class support and abstention) blocks *training*.

## 7. Pending tasks
- Implementation session: H1–H6.
- Operator: decisions 1–7.

## 8. Next recommended action
- Operator: decide items 1, 3, 5 and 7, then authorise an implementation session for H1–H6.
- A fresh verification session then checks H1–H3 before the Step 4 build.

## 9. Changes requiring independent review
- All H1–H6 changes, once made.
