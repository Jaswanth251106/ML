# Milestone Register — AquaViz Model 3

Allowed statuses: **NOT STARTED**, **IN PROGRESS**, **BLOCKED**, **REVIEW PENDING**, **COMPLETED**.

Rules:
- A milestone becomes COMPLETED only after independent verification by the review agent.
- Only a milestone the user explicitly authorizes may be started.
- Statuses here must match `config/project.json` (checked by `tools/verify_m0.py`).

Default roles (ADR-0013, from 2026-12-03): a **Claude Code implementation session** implements, a
**separate Claude Code verification session** verifies with evidence, and the **user** authorizes
COMPLETED. OpenAI Codex is no longer in the workflow; entries below that name Codex are historical.

**Status update, 2026-12-10 (Level 1 "Secure and Unblock", operator-authorized):** the table now reflects the real
state of the work. Collection (M3–M5) ran to the end of its authorized queues between 3 and 10 December; the label,
geography and environmental-QA work (M6–M8) has run since 10 December under the five-step H12 roadmap of
ADR-0017 (Steps 1–3 independently verified with CONDITIONAL PASS; Step 4 implemented, verification pending).
REVIEW PENDING means: implemented, awaiting independent verification and the user's final authorization. No
milestone was set COMPLETED by an implementation session. No model has been trained (M9–M12 NOT STARTED).
Evidence: `docs/handoffs/AQUAVIZ_PROJECT_STATUS_REPORT_20261210.md`, `docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md`.
`config/project.json` field `collection_status` still reads NOT STARTED because `tools/verify_m0.py` enforces that
M0-era invariant; correcting it needs a verifier change and an ADR (open item in the Level 1 handoff).

**Model-work update, 2026-12-11 (Levels 2–5, operator-authorized; statuses set in Level 7A):** models have been trained. Level 2 built the H12 datasets (`275a226`), Level 3 trained baselines and first models (`7399280`), Level 4 tuned, selected and ran the one-shot 2025 test (`708a366`, `ebf96af`, `c8dffe9`), Level 5 packaged `models/model3_h12_v1` with an inference API (`d619cf2`) and Level 6 added a Colab demo (`30ff016`). In Level 7A (operator brief, 2026-12-11) M9–M12 were set to REVIEW PENDING, `current_milestone` to M12 and `training_status` to IN PROGRESS, together with `tools/verify_m0.py` (ADR-0018 amendment: training status derived from M9–M12; the packaged model allowed). All four were verified CONDITIONAL PASS by the separate verification session; COMPLETED needs the user's authorization. M11's independence criterion is not met (see M11). Evidence: `docs/handoffs/LEVEL7A_CLEANUP_AND_RULES.md`.

**Model-work update, Levels 7C–7E (2026-12-11, operator-authorized; statuses unchanged, all REVIEW PENDING):** Level 7C built the H12 feature set v2 (prior_published_category under ADR-0019, Sen's-slope trends, WorldCover/WorldPop; station counts demoted to QUALITY; IMD columns pending ADR-0019 D3), `docs/handoffs/LEVEL7C_FEATURES_V2.md`. Level 7D trained 12 v2 candidates under a rule committed before training (`f163fb3`, `e9ba3d4`): the selected model tied persistence in development and lost the 2024 backtest, `docs/handoffs/LEVEL7D_MODEL_V2.md`. Level 7E packaged `models/model3_h12_v2` = persistence + change-risk score and marked v1 SUPERSEDED, `docs/handoffs/LEVEL7E_PACKAGE_V2.md`. None of 7C–7E is independently verified yet.

**ALL-INDIA programme update, 2026-12-12 (Levels 0–5, operator-authorized; M-statuses unchanged, every level REVIEW PENDING):**
- **L0** data acquisition, 36 states/UTs in tiers A 25 / B 2 / C 9 (`docs/handoffs/ALLINDIA_L0_DATA.md`, `def1a9a`).
- **L1** backups, two-stage fix, label availability, ADR-0020 (`2abc42a`). The off-disk robocopy backup is still NOT RUN.
- **L2** dataset (`b3e8d0c`). Its verification is a **FAIL** on V11: sealed 2025 summaries were published.
- **L3** baselines (`d062ca5`). No verification report exists yet.
- **L4** nested CV and one-shot 2025 test (`91ccbd8`, `2f1515d`). Verification: CONDITIONAL PASS.
- **L5**:
  - prospective freeze `e6d596e`;
  - package, API, map, demo and reports `fb722ba`;
  - final-audit decisions (this update).
- Independent final audit: `docs/milestone_reports/ALLINDIA_FINAL_AUDIT.md` (NOT READY at `fb95a1c`, before L5 was committed).
- **Operator decisions, 2026-12-12:**
  - v3 serves the last published category (persistence) in every tier. Tier A adds the `rf|none` change-risk score.
    This decision is **post hoc**: it was taken after the 2025 result.
  - The 2025 result is "one-shot, not blind".
  - Kerala 2025 is SEEN_ONCE.
  - Near-boundary: 10 points primary, 5 points as sensitivity.
  - A Saline prior counts as no four-class prior.
  - `.venv_graphify` is exempt like `.venv_ml`.
  - The Level 1 open decisions keep their conservative defaults.
- Details are in `docs/handoffs/ALLINDIA_L5_DELIVERY.md`.

| ID | Milestone | Status |
|---|---|---|
| M0 | Project Foundation | REVIEW PENDING |
| M1 | Existing Code and Data Reuse | COMPLETED |
| M2 | Groundwater Collector Development | COMPLETED |
| M3 | Nationwide Groundwater Collection | IN PROGRESS |
| M4 | Nationwide Rainfall Collection | REVIEW PENDING |
| M5 | Nationwide Evapotranspiration Collection | REVIEW PENDING |
| M6 | Official GEC Label Collection | REVIEW PENDING |
| M7 | Geographic and Assessment-Unit Matching | REVIEW PENDING |
| M8 | Cleaning and Feature Engineering | IN PROGRESS |
| M9 | Baseline Classification Training | REVIEW PENDING |
| M10 | Model Improvement | REVIEW PENDING |
| M11 | Independent Model Validation | REVIEW PENDING |
| M12 | Model Packaging and Integration | REVIEW PENDING |

---

## M0 — Project Foundation
- **Objective:** Create the workspace structure, Python environment, local Git repository,
  shared agent rules, project config, documentation, verification tool and offline tests.
- **Implementation agent:** Claude Code
- **Verification agent:** OpenAI Codex
- **Prerequisites:** None.
- **Expected outputs:**
  - Folder tree.
  - `.venv`.
  - Local Git repository.
  - `.gitignore`.
  - `AGENTS.md` and `CLAUDE.md`.
  - `config/project.json`.
  - Core documents.
  - ADR-0001.
  - Stage READMEs.
  - `tools/verify_m0.py` and tests.
  - Handoff report.
- **Acceptance criteria:** the 14 M0 acceptance requirements from the M0 brief, all of which
  must hold:
  1. The project is located at `E:\classification`.
  2. The project is writable.
  3. No old AquaViz project file has been modified.
  4. All required project folders exist.
  5. The Python environment works (`.venv`, runnable by both agents), or an exact blocker is
     reported.
  6. Git is initialized locally, or an exact blocker is reported.
  7. `.gitignore` protects datasets and secrets.
  8. `AGENTS.md` and `CLAUDE.md` are consistent.
  9. All 13 milestones are recorded.
  10. The project configuration is valid.
  11. The foundation tests run successfully (`tools/verify_m0.py` prints PASS and all
      `tools/tests` pass).
  12. No groundwater, rainfall or ET download has started.
  13. No ML model training has started.
  14. An implementation handoff report exists.
- **Status:** REVIEW PENDING
- **Known blockers:** None known. The first Codex review (FAIL, corrections required) was
  addressed in a correction round; see `docs/handoffs/M0_implementation_report.md` §12.
  Codex re-verification is outstanding.

## M1 — Existing Code and Data Reuse
- **Objective:** Formally assess legacy collectors and datasets (read-only): groundwater level,
  rainfall and evapotranspiration separately, plus GEC label sources. Decide what to reuse,
  and record the provenance of anything reused, without copying data.
- **Implementation agent:** Claude Code
- **Verification agent:** OpenAI Codex
- **Prerequisites:** M0 COMPLETED. *Deviation:* the user explicitly authorized M1 while M0 is
  still REVIEW PENDING; see `docs/handoffs/M1_implementation_report.md`.
- **Expected outputs:**
  - 12 audit tables in `data/audit/m1/` (manifests, coverage, collector reuse matrix,
    checkpoint audit, overlap audit, missing-coverage assessment).
  - `docs/milestone_reports/M1_existing_assets_audit.md`.
  - `docs/handoffs/M1_implementation_report.md`.
  - `tools/run_m1_audit.py`, `tools/m1_audit/`, `tools/verify_m1.py` and offline tests.
  - ADR-0003.
- **Acceptance criteria:**
  - The 16 M1 acceptance requirements from the M1 brief.
  - No legacy file modified (snapshot diff empty).
  - Every reuse decision justified.
  - Legacy claims recounted.
  - Unknown coverage reported as UNKNOWN or SOURCE UNVERIFIED.
  - Offline tests pass.
- **Status:** COMPLETED
- **Verification:** Claude Code independently verified Codex's correction rounds on
  2026-12-02 and found every check PASS: RF14 has 646 district and 17 statewide records,
  GW20 has 494 and 13, all 1,170 are excluded from station coverage, all 12 deliverables
  regenerate identically, 63 tests pass and 11,765 checksums match. See
  `docs/milestone_reports/M1_verification_report.md`.
- **Known blockers:** none for M1. Open items carried forward:
  - M0 re-verification by Codex is still outstanding. M1 ran under a recorded deviation.
  - The level-1 collector folder `E:\classification model` was deleted before M1 began and
    exists only in the Recycle Bin. The user must decide whether to restore it. Until then,
    GW05 (pilot raw responses) cannot be imported, and emptying the Recycle Bin would destroy
    that evidence.
  - D: folders (`D:\AquaViz_Data`, `D:\AquaViz_Data_7Years`, `D:\AquaViz_Rainfall_7Years`,
    `D:\ML_data`) were found and added to the read-only references; the user should confirm
    they are AquaViz data to protect.

## M2 — Groundwater Collector Development
- **Objective:** Build and test a resumable nationwide groundwater-level collector, with
  manual and telemetry readings kept separate.
- **Implementation agent:** Claude Code
- **Verification agent:** OpenAI Codex
- **Prerequisites:** M1 COMPLETED. User authorization for a small number of live API
  validation requests.
- **Expected outputs:** Collector code under `level1_groundwater/src`, offline tests, API
  contract notes, and a bounded live smoke test result.
- **Acceptance criteria:**
  - Offline tests pass, covering resume, repeated pages, corrupt archives, empty responses,
    rate limits and mode separation.
  - The bounded smoke test succeeds.
  - No bulk download has run.
- **Status:** COMPLETED
- **Status decision (2026-12-03, recorded deviation):** the user set M2 **COMPLETED for operational use**
  so that M3 Phase A could run. The basis is the implementation evidence and the focused pre-live safety
  review by a separate Claude Code session
  (`docs/milestone_reports/M3_prelive_independent_review_20261203T105208.md`, APPROVED).
  - **Comprehensive final M2 verification is still PENDING.** The user postponed it until implementation
    is complete; it is an open obligation, not waived.
  - `docs/milestone_reports/M2_verification_report.md` is OpenAI Codex's historical **FAIL** report
    (Revision 4). It is unchanged, and it is **not** the basis of this status. `tools/verify_m0.py` only
    checks that this file exists.
  - CLAUDE.md requires independent verification before COMPLETED. The focused pre-live review is the
    only independent review so far; the user accepted it for operational completion.
- **Review:** Codex returned **M2 FAIL — CORRECTIONS REQUIRED** three times: first 11 defects, then
  four remaining findings, then two HIGH findings against Revision 4
  (`docs/milestone_reports/M2_verification_report.md`). The Revision 5 corrections are handed back
  to OpenAI Codex for re-verification. M2 is not COMPLETED.
- **Authorized:** by the user on 2026-12-02.
- **Deviation:** M1 is REVIEW PENDING, not COMPLETED. The user explicitly chose to proceed with
  full M2 (including up to 30 live India-WRIS requests) and to record this deviation.
- **Hold:** M2 previously entered IN PROGRESS under the authorization above. The user
  subsequently suspended further M2 work pending independent M1 approval. M1 was approved on
  2026-12-02, but that alone does **not** lift the hold. M2 resumes only when both of these
  are true:
  1. The user explicitly lifts the hold.
  2. These M2 safety prerequisites are addressed:
     - Bring the M2 readiness report (`data/audit/m2/collector_readiness_report.md`,
       criterion 15) into line with the evidence. It claims offline tests for DNS and
       connection-reset classification and for disk-write and checkpoint-write failures, but
       those tests do not exist yet. Add the tests or correct the claim.
     - Record an ADR for the M2-time changes to `tools/verify_m0.py` (allowance for the M2
       sample data area) and `tools/verify_m1.py` (milestone check follows
       `current_milestone`).
     - Make the collector honour the full Retry-After delay. M1 found that the legacy
       component C03 caps it. The M2 collector caps it too, at `2 × max_delay_sec`
       (`level1_groundwater/src/retry_policy.py`, `compute_backoff_delay`). Fix this, or stop
       the run instead of retrying early.
     - The sample live budget is used up (30/30). Any further live request needs new,
       explicit user authorization.
     - Write the M2 implementation handoff and move M2 to REVIEW PENDING for Codex.
- **History:**
  - 2026-12-02: authorized. IN PROGRESS, 30 live requests used (sample budget 30/30).
  - 2026-12-02: held by the user pending M1 approval. BLOCKED.
  - 2026-12-02: M1 COMPLETED.
  - 2026-12-02: **the user lifted the hold** ("Groundwater collector correction, completion
    and offline validation" brief). **Scope: offline code correction, offline testing and
    documentation only.** This is **not** authorization for live India-WRIS requests, sample
    continuation, discovery or collection. The remaining live budget is **zero**. M2 is IN
    PROGRESS for offline remediation of the five prerequisites above.
  - 2026-12-02: offline remediation done by Claude Code, and the prerequisites were addressed:
    - readiness-report criterion 15 corrected (Revision 2), and the missing tests added
      (group I, 27 tests);
    - ADR-0004 recorded;
    - `Retry-After` honoured in full, persisted and deferred (group H, 26 tests);
    - live budget still zero (no live request made);
    - handoff written (`docs/handoffs/M2_implementation_report.md`).

    Tests: 157/157 collector and 63/63 tools; verify_m0 and verify_m1 PASS. **REVIEW PENDING**
    for Codex.
  - 2026-12-02: **Codex: M2 FAIL — CORRECTIONS REQUIRED.** The verdict was relayed in the user's
    "M2 critical correction and final implementation" brief; the Codex report is not in the
    workspace. 11 verified defects:
    1. request sent before it was charged (budget);
    2. retry deadline could be shortened or bypassed;
    3. non-atomic window split;
    4. pagination accepted with advertised pages missing;
    5. lenient response parsing;
    6. interrupted empty confirmation became VERIFIED_COMPLETE;
    7. verify/resume evidence checks incomplete;
    8. run status and exit codes (a 404 run was COMPLETED; an IN_PROGRESS checkpoint verified PASS);
    9. unsafe observation identity;
    10. unverified geographic alias merging;
    11. redirects followed unchecked.

    The user authorized **offline corrections and tests only**, with zero remaining live requests.
  - 2026-12-02: corrections implemented by Claude Code (Revision 3; ADR-0005):
    - all 11 defects corrected;
    - 91 new regression and fault-injection tests (groups J–O);
    - existing tests that encoded defective behaviour updated, each commented;
    - 13-mutation check: all killed.

    Tests: 251/251 collector and 63/63 tools; verify_m0 PASS; verify_m1 `--full` PASS. Sample
    checks, read-only with digests unchanged:
    - `verify` PASS: 30 attempts, 20 receipts, 5 complete and 3 empty;
    - 13,444 / 432 / 13,012 reproduced.

    No live request was made. **REVIEW PENDING** for Codex re-verification.
  - 2026-12-02: **Codex: M2 FAIL — CORRECTIONS REQUIRED (second review)**
    (`docs/milestone_reports/M2_verification_report.md`). Items 1, 2, 3, 6, 8, 9 and 11 PASS.
    Four findings remain:
    - item 5 (HIGH): page-0 no-data envelopes advertising `totalPages=2`/`totalRecords=20`
      became VERIFIED_EMPTY;
    - item 4 (HIGH): removing a receipt's pagination metadata let requeue complete a window;
    - item 7 (HIGH): a zeroed confirmation checksum verified PASS;
    - item 10 (MEDIUM): padded registry spellings were trimmed and merged before alias processing.
  - 2026-12-02: Revision 4 by Claude Code (ADR-0006):
    - all four findings reproduced by new tests first (group P, 29 tests), then corrected;
    - 2 existing tests updated (commented);
    - 11 new mutations killed; the 13 Revision-3 mutations are still killed.

    Tests: 280/280 collector and 63/63 tools; verify_m0 PASS; verify_m1 `--full` PASS. Sample
    checks, read-only with digests unchanged:
    - `verify` PASS under the stricter rules;
    - 13,444 / 432 / 13,012 reproduced;
    - no historical discrepancy found.

    No live request was made. **REVIEW PENDING** for Codex re-verification.
  - 2026-12-02: **Codex: M2 FAIL — CORRECTIONS REQUIRED (Revision 4 re-verification)**. Two HIGH
    findings:
    - changing only `runs.code_version` to 0.1.0 made a 0.2.1 receipt without its confirmation list
      pass verify and audit; deep resume found 0 broken windows;
    - after requeue and re-fetch, an archived `totalRecords=20` was lost, and 10 + 1 records became
      VERIFIED_COMPLETE.
  - 2026-12-02: **M2 Revision 5** by Claude Code (ADR-0008; ADR-0007 is the concurrent M3 planning
    record):
    - both findings reproduced on the unchanged code first, then corrected:
      - corroborated provenance (run, ledger parser, sidecar writer and format must agree; fail
        closed);
      - persistent advertised page and record constraints rebuilt from the archive;
    - 47 new tests (group R), including a copy of the genuine sample;
    - 3 relabel-only legacy tests replaced (commented);
    - 11/12 mutations killed; 1 equivalent mutant documented.

    Tests: 353/353 collector (includes the 26 group-Q tests of the M3 planning session) and 63/63
    tools; verify_m0 PASS; verify_m1 `--full` PASS. Sample checks, read-only:
    - `verify` PASS, provenance 30/30 LEGACY;
    - checkpoint `ed1730a8…5ae7` and all 75 evidence files unchanged.

    No live request was made. **REVIEW PENDING** for Codex re-verification.
  - 2026-12-03: **Codex final independent review: M2 FAIL — CORRECTIONS REQUIRED**
    (`docs/milestone_reports/M0_M1_M2_final_independent_20261203045102.md`). Two HIGH findings:
    - H1: changing only a ledger `http_status` (200→503) erased an intact archived 20-record
      requirement, and an 11-record re-fetch was certified and exported;
    - H2: a missing or corrupt historical advertising body likewise dropped the requirement.
  - 2026-12-03: **M2 Revision 6** by Claude Code (ADR-0010; handoff §R6):
    - requirements are rebuilt from the archive (sidecar plus body), and include sidecars found in the
      window's archive folder;
    - the sidecar's HTTP status is authoritative;
    - any ledger/archive disagreement (`LEDGER_ARCHIVE_CONFLICT`) or unreadable advertisement
      (`ADVERTISED_EVIDENCE_UNVERIFIABLE`) blocks completion in the executor, requeue, deep resume,
      verify and export;
    - excluded windows are listed in the export summary;
    - 25 new tests (group U, brief tests A–J), and 5 existing tests updated to the stricter outcome
      (commented);
    - 4/4 mutations killed. Codex's own probe scripts now fail closed.

    Tests: 453/453 collector (0 warnings) and 63/63 tools; verify_m0 PASS; verify_m1 `--full` PASS
    (11,765). Sample checks:
    - sample `verify` PASS (30 attempts, 20 receipts, 5 + 3 windows);
    - all 156 `data/` hashes unchanged.

    Open item: there is no operator resolution path yet for windows blocked by damaged evidence. No live
    request was made. **REVIEW PENDING** for Codex re-verification.
- **Known blockers:** Codex has not yet re-verified the M2 corrections (Revision 6), the source
  API contract, or the nationwide discovery method. Redirects and pagination metadata were never
  observed live. Verified windows completed less than 90 days after their period are provisional
  (late arrivals). `legacy_registry_snapshot` in `config/groundwater.json` points into the Recycle
  Bin; it is used only by an explicit `--import-legacy-registry`, which has not been run. Live error, 429 and `Retry-After`
  behaviour of India-WRIS is NOT VERIFIED (offline-tested only). The geographic registry is
  INCOMPLETE, and 2020 availability is UNKNOWN. Manual mode was not observed live. The legacy
  asset preservation plan (`data/audit/m2/legacy_asset_preservation_plan.md`) awaits the user's
  decision. M3 needs a procedure for re-collecting the open-ended current month. Any live request needs new, explicit user authorization. No M2 collection
  and no M3 work may start.

## M3 — Nationwide Groundwater Collection
- **Objective:** Collect groundwater-level observations for all available states, districts
  and agencies from 2020-01-01 to the latest available date.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M2 COMPLETED. User authorization for bulk collection.
- **Expected outputs:** Raw archive, checkpoint, manual and telemetry exports in
  `data/raw/groundwater/`, and a coverage audit.
- **Acceptance criteria:** Every planned window is either completed or recorded as failed
  with a reason. Checksums verify. The coverage audit is reproducible.
- **Status:** IN PROGRESS
- **Level 1 status update (2026-12-10):** collection ran to the end of its authorized queues (81,745
  requests, 3–10 Dec): 29,209,952 verified readings in five states (MP, OD, RJ, TN, Kerala); reconciled export
  `reconciled_five_state_v1_20261209_v1` = 28,207,703 rows, 627 RJ conflict rows quarantined. The interrupted gap
  retry **run 477 is recorded ABANDONED** (operator decision V3-D7 Option C; `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md`);
  it will not be resumed. 551 gap windows stay open and documented (`data/audit/collection_gaps_20261210.csv`;
  498 in the pilot states). Checkpoint backed up and validated (`data_backup/20261210T213657+0530/`). M3 stays
  **IN PROGRESS**, not REVIEW PENDING: its acceptance criterion ("every planned window is either completed or
  recorded as failed with a reason") is not met while 3,598 windows are PENDING and 556 RETRY_PENDING in the
  checkpoint. Closing them needs an operator decision (record them as not collected, or authorize new collection);
  Level 1 authorizes neither. The collection-week changes still await independent verification. The historical
  blocker list below predates collection and is kept as record.
- **Started (2026-12-03):** the user authorized M3 to start for **Phase A only** (India-WRIS state list
  and the district lists of the 32 listed states), under authorization `M3-A-0001` (rev2: cap 37
  including retries, 20 per run), with the disk-preflight approval reference `PREFLIGHT-M3A-20261203-01`.
  - Phases B, C and D each still need their own authorization.
  - Comprehensive M3 verification is PENDING. No nationwide coverage is claimed.
- **Phase A, first live invocation (2026-12-03 17:03 IST):**
  - 20 of 37 requests used, all HTTP 200: state list plus 19 district lists, 503 district IDs. 13 district
    lists are pending.
  - The live state list equals the 32-code baseline. No observation data was requested.
  - Evidence: `logs/m3_phaseA_live_20261203T165318/`. Report:
    `data/audit/m3/discovery/phase_A_M3-A-0001_run000001.md`.
  - The M3 "Known blockers" list below predates this start (handoff §15).
- **Phase A, second invocation (2026-12-03 17:12 IST): PHASE A COMPLETE — SOURCE GEOGRAPHIC DISCOVERY
  VERIFIED.**
  - 13 requests, all HTTP 200. 33 of 37 used in total, 0 failures, 0 retries.
  - 33 of 33 tasks verified: 32 states and 778 district IDs.
  - Mizoram, Sikkim, Ladakh and Lakshadweep are not listed by the source (coverage UNKNOWN).
  - Evidence: `logs/m3_phaseA_run2_20261203T171104/`. Handoff §16.
- **Phase B:** `M3-B-0001` was activated by the user on 2026-12-03 (cap 1028, per run 200).
  - Batch 1 (17:28–17:35 IST): 200 requests, all HTTP 200, 0 retries, 0 empty lists. It found 329 agency rows
    with 10 distinct agency IDs.
  - Batch 2 (17:37–17:43 IST): 200 requests, all HTTP 200, 0 retries. Totals so far: 691 agency rows with
    19 distinct agency IDs.
  - Batch 3 (17:44–17:51 IST): 200 requests, all HTTP 200. Totals so far: 1,032 agency rows with 25 distinct
    agency IDs.
  - Batch 4 (17:52–17:58 IST): 178 requests. **PHASE B COMPLETE.**
    - 778 of 778 agency lists verified, using 778 of 1028 requests. 0 retries, 0 errors, 0 empty lists.
    - 1,331 agency rows with 32 distinct agency IDs.
    - 1,303 requestable (state, district name, agency) combinations. 2 are UNRESOLVED (padded names).
  - Handoff §17–20.
- **Phase C:** `M3-C-0001` was activated by the user on 2026-12-03 (Nov 2026 probe over 1,303 combinations,
  cap 7,400, per run 1,000).
  - Batch 1 (18:05–18:09 IST): 100 requests, all HTTP 200 "No data found".
  - 50 windows VERIFIED_EMPTY, 1,253 pending, 0 observations so far. 7,300 requests remain.
  - Handoff §21. The November probe is **paused**.
- **Coimbatore diagnostic** (`M3-C-DIAG-0001`/`0002`, 2026-12-03):
  - 10 requests returned 289 verified telemetric observations for June 2026 (2026-06-01 to 06-04). Sep and Oct
    2026 are VERIFIED_EMPTY.
  - The source's data for this district ends on 2026-06-04, which matches the legacy GW05 end date.
  - The 2024 control (12 requests) has not run. Handoff §22.
- **May 2026 probe:** prepared offline only (handoff §23). DRAFTs `M3-C-MAY-PILOT-0001` (17 windows, 8 states,
  cap 100) and `M3-C-MAY-0001` (1,303 windows, cap 7,400).
  - The pilot was activated and run on 2026-12-03 (run 13): 100 of 100 requests, **3,468 verified telemetric
    observations** (Delhi CGWB, Gujarat Kachchh CGWB and SW GW), 3 windows confirmed empty, 11 windows not reached.
  - Source issue: Gujarat SW GW pages overlap when a day exceeds 1,000 readings, leaving 18 days REVIEW_REQUIRED
    (handoff §24).
  - A re-run was refused (0 sent): the pilot budget is legitimately exhausted (100/100), and a planning defect listed
    split children as extra scope rows, changing the scope_id. The defect is fixed in `build_manifest` with regression
    tests (handoff §25); review pending. Continuing needs a new authorization.
  - `M3-C-MAY-0001` stays DRAFT.
- **Phase D sizing:** 108,149 monthly windows for 2020-01 to 2026-11. No observation has been collected yet.
  - Phase D preparation (2026-12-03, offline): two DRAFTs of `M3-D-HIST-0001` (4 or 2 GW05-evidenced districts,
    2020-01 to 2026-05). Handoff §26.
  - `M3-D-HIST-0001` activated (4 districts, cap 2,400); `M3-C-DIAG-0002` and `M3-C-MAY-PILOT-0001` closed. Run 15:
    200 requests, 140 windows done, **40,965 verified observations** (Agar Malwa 2020–2024), verify PASS; 2020–2023
    totals match legacy GW05 exactly. 2,200 requests remain. Handoff §27.
  - Runs 16–26 (2026-12-03): HIST-0001 scope finished (nothing pending; 45 REVIEW_REQUIRED: 20 Odisha "GGZ" source
    errors, 25 inconsistent first-empties), then CLOSED. 2,284/2,400 used. M3 verified 664,001 at that point.
  - Nationwide: sequential runner `level1_groundwater/collect_nationwide.py`; the user approved the consolidated
    package of 32 state-wise authorizations `M3-D-NAT-01..32` (2020-01 to 2026-10, Gujarat SW GW quarantined,
    combined cap 262,300, 200 per run). Activated and running from 21:38 IST; progress in
    `data/audit/groundwater_nationwide_progress.json`. Handoff §29.
  - 22:08 IST: the user narrowed execution to four states (MP, Odisha, Rajasthan, TN). The nationwide runner
    stopped at a batch boundary after Andaman & Nicobar (complete) and 400 Andhra Pradesh requests. The
    four-state runner uses `config/groundwater_four_state_queue.json` with NAT-18/23/26/27 unchanged. Progress:
    `data/audit/groundwater_four_state_progress.json`. Handoff §30.
- **Offline planning:** prepared on 2026-12-02 by Claude Code under the user's "M3 offline
  preparation only" authorization. No request was made and no collection path was written.
  - Plan documents: `docs/architecture/m3_planning/`.
  - Planning code and tests: `level1_groundwater/src/m3_planning.py`, `level1_groundwater/plan_m3.py`,
    group Q.
  - Design record: ADR-0007.
  - Handoff: `docs/handoffs/M3_implementation_report.md`.
  - Awaiting Codex review of the offline plan.
- **Offline pre-collection development:** 2026-12-02/03, by Claude Code (M3 owner). No request was
  made, no collection path was written, and no authorization was activated.
  - Safeguard modules: `m3_gate`, `m3_discovery`, `m3_time`, `m3_revisit`, `m3_preflight`, `m3_paths`.
  - The manifest was extended.
  - Groups S and T were added.
  - Design record: ADR-0009.
  - Phase A request: `docs/architecture/m3_planning/M3_phase_A_authorization_request.md` (DRAFT
    record only).
  - Handoff §11: **M3 OFFLINE DEVELOPMENT READY FOR CODEX REVIEW**.
  - **Live execution is blocked** by the gate until the M2 integration (IR-1..IR-5) is applied by the
    M2 owner and verified.
  - 2026-12-03 re-verification by Claude Code. Logs: `logs/m3_offline/run_2026-12-03/`.
    - Tests: M3 groups Q, S and T 101/101; collector 428/428 (run twice); tools 63/63.
    - Verifiers: verify_m0 PASS; verify_m1 `--full` PASS; sample verify PASS (30/30).
    - Dry run: `NO_NATIONWIDE_CLAIM`, 0 requests. The planner's 415 windows are reproduced; the manifest
      has 419 rows (415 + 4 existing).
    - Data: all 156 `data/` hashes unchanged.
    - The first M0, M1 and tools runs failed. Six M3 dry-run files had been left under `logs/`; they
      were relocated to `docs/architecture/m3_planning/dry_run_rev2/`.
    - The handoff §11 now exists.
- **Integration and controlled-execution preparation:** 2026-12-03, by the Claude Code M3
  implementation session. Done under the user's "M3 — start implementation and controlled execution
  preparation" brief. No live request was made, no authorization was activated, and the status stays
  NOT STARTED on purpose (ADR-0012 D7).
  - Operator command: `level1_groundwater/m3_collect.py`.
  - Phase reports: `m3_phase_report.py`.
  - Phase A stops on state-list drift.
  - IR-3 date segments: `m3_time.collection_segments`.
  - IR-4/H3 fixed in `tools/verify_m0.py`.
  - Group W: 43 tests.
  - Design records: ADR-0012 and ADR-0013 (Codex retired; separate Claude Code verification).
  - Collector IR-1..IR-3: the exact patch, not applied (M2-owned):
    `docs/architecture/m3_planning/M3_collector_integration_patch.md`.
  - Handoff §12. Awaiting a **separate Claude Code verification session**.
- **Full pipeline implementation (offline):** 2026-12-03, by the Claude Code M3 implementation
  session, under the user's "M3 complete nationwide groundwater collection implementation" brief.
  No live request was made, no authorization was activated, live execution stays disabled, and the
  status stays NOT STARTED. Implementation completion is recorded here; it is **not** a verification
  approval.
  - Collector integration IR-1..IR-3 **applied** in `collector.py` (stricter than the patch). The M2
    CLI `collection` bypass is closed.
  - Data phases C (availability probes) and D (collection): `src/m3_data.py`.
  - Damaged-window recovery: `src/m3_recovery.py`.
  - `m3_collect.py` 0.2.0 commands: scope, draft-data, plan, collect, availability, coverage, verify,
    export, revisit-plan, recovery-*.
  - Group X: 23 tests. Design record: ADR-0014. Handoff §13.
  - Results: collector 550, tools 72, verify_m0 PASS, verify_m1 `--full` PASS, sample verify PASS.
    All 156 `data/` hashes are unchanged.
  - Awaiting a **separate Claude Code verification session**.
- **Known blockers:**
  - M2 is not COMPLETED.
    - Codex's re-verification of Revision 4, appended to `docs/milestone_reports/M2_verification_report.md`,
      returned FAIL with two HIGH findings.
    - M2 Revision 5 answers those findings and is REVIEW PENDING.
    - Codex's combined preliminary audit (2026-12-03,
      `docs/milestone_reports/M0_M1_M2_preliminary_combined_20261203043859.md`) reports a reproducible
      M2 Revision 5 false completion: a ledger `http_status` edit lets an 11-of-20 re-fetch verify as
      complete. It is M2-owned. M3 data phases depend on its correction.
    - The M2 section above belongs to the M2 work and was not changed by M3 tasks.
  - M3 has not been authorized to start: a status change in `config/project.json` is needed.
  - No live request budget is authorized.
    - Phase A has been re-checked: 33 planned + 4 retries = **37** in the new M3 checkpoint. The brief's
      35 assumes the sample's two district lists, which the M3 ledger cannot reuse.
    - Phase A has been proposed, not approved.
  - The M2-owned integration was outstanding before 2026-12-03 (now applied; see the line below):
    - IR-1 (PL-2): the `collection` profile is unbounded in the M2 CLI.
    - IR-2 (PL-3): discovery goes through the M3 driver.
    - IR-3 (PL-7): the plan end is the last complete month.
    - IR-5: tests.
    - Details: `docs/architecture/m3_planning/M3_m2_integration_requirements.md`.
  - The verify_m0 M3 path allowance (PL-5) was applied on 2026-12-03, together with the H3 fix
    (ADR-0012 D6). It takes effect only once M3 has started, and is awaiting verification.
  - IR-1..IR-3 in the collector: applied 2026-12-03 (ADR-0014), awaiting independent verification.
    `M2_GATE_INTEGRATION` stays False until then and until the user enables it.
  - Implemented offline and awaiting review: PL-4 (empty-list confirmation), PL-6 (revisit rounds),
    PL-8 (disk preflight).
  - The registry is INCOMPLETE: district lists for 2 of 32 states, agency lists for 3 of 106 IDs.
    - Mizoram, Sikkim, Ladakh and Lakshadweep are not in the source state list.
    - Andaman and Nicobar Islands and Dadra and Nagar Haveli and Daman and Diu match only by unverified
      correspondence.
  - 2020 and manual availability are UNKNOWN.
  - The legacy preservation decision is still with the user. No M3 runtime component depends on the
    Recycle Bin.

## M4 — Nationwide Rainfall Collection
- **Objective:** Collect nationwide rainfall from 2020-01-01 to the latest available date.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M2 COMPLETED (shared collector core). Rainfall source verified.
  User authorization.
- **Expected outputs:** Raw rainfall data, checkpoint, coverage audit.
- **Acceptance criteria:** As for M3, plus documented units and aggregation interval.
- **Status:** REVIEW PENDING
- **Level 1 status update (2026-12-10):** collection finished 2026-12-10 09:15 (103,970 requests):
  57,565,887 records in five states. The export cut off at 09:52 was rerun offline in Step 3 v2
  (`data/processed/rainfall/export_v2_20261210/`, rows equal to the checkpoint); Level 1 re-verified the Rajasthan
  files (17,258,005 rows = checkpoint). 55 REVIEW_REQUIRED windows (TN 50, Kerala 5; outside the pilot) are not
  retried (S3-D8). Units mm; MPS daily-total semantics PROVISIONAL (Step 3 v3). Checkpoint (incl. its WAL) backed
  up and validated. Awaiting independent verification and the user's authorization.
- **Known blockers:** Rainfall source not yet verified.

## M5 — Nationwide Evapotranspiration Collection
- **Objective:** Collect nationwide evapotranspiration from 2020-01-01 to the latest
  available date.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M2 COMPLETED. ET source, definition and units verified. User
  authorization.
- **Expected outputs:** Raw ET data, checkpoint, coverage audit, and a measurement
  definition note.
- **Acceptance criteria:** As for M3, plus a verified ET definition (actual or reference) and
  units.
- **Status:** REVIEW PENDING
- **Level 1 status update (2026-12-10):** collection finished (319,173 records, about 165 districts, ending
  2025-06-30). The physical meaning of the series (actual vs reference ET) is still unverified, so ET stays
  **disabled** for the H12 pilot (ADR-0017). Awaiting independent verification and the user's authorization.
- **Known blockers:** ET units are not stated by the source; they need verification.

## M6 — Official GEC Label Collection
- **Objective:** Collect official GEC assessment-unit categories for available assessment
  years and states, with full provenance.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M0 COMPLETED. User authorization.
- **Expected outputs:** Label table in `data/raw/gec_labels/` with provenance and a
  validation audit.
- **Acceptance criteria:** Every label traces to an official source. Category counts
  reconcile with published state totals where available.
- **Status:** REVIEW PENDING
- **Level 1 status update (2026-12-10):** official labels collected and curated (Step 2 v2,
  `data/processed/groundwater_labels/step2_v2_20261210/`): 8,870 official rows for five states 2022–2025; 2,183
  label- and geography-eligible certified BLOCK rows in the pilot (MP 994, OD 836, RJ 353). Independent review:
  CONDITIONAL PASS (RJ 2023 and MP 2025 conflicts stay excluded). Awaiting the user's authorization.
- **Known blockers:** Official source formats (PDF or portal) vary by state and year.

## M7 — Geographic and Assessment-Unit Matching
- **Objective:** Map stations and grids to official assessment units for each assessment
  year.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M3, M4, M5 and M6 COMPLETED. Assessment-unit boundaries or crosswalks
  available.
- **Expected outputs:** Station-to-unit and unit-to-label crosswalks, with a match-quality
  audit.
- **Acceptance criteria:** Match rules are documented. Unmatched units and stations are
  reported, not guessed.
- **Status:** REVIEW PENDING
- **Level 1 status update (2026-12-10):** BLOCK identity matched to the 2017 Bharat Maps polygons (Step 2),
  station-to-BLOCK assignment by strict point-in-polygon with coordinate QA (Step 4; operator decision S4-D2
  approved 2026-12-10). The 2017 boundary-vintage limitation travels with every result. Tamil Nadu has no certified
  polygons. Prerequisite deviation: started under ADR-0017 before M3–M6 were COMPLETED, by user authorization.
  Awaiting independent verification and the user's authorization.
- **Known blockers:** Boundary data for all unit types is not yet identified.

## M8 — Cleaning and Feature Engineering
- **Objective:** Clean and quality-control the observations, and build leakage-free
  unit-level temporal features.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M7 COMPLETED.
- **Expected outputs:** Processed feature table, feature dictionary, QC report, leakage
  audit.
- **Acceptance criteria:** No target-defining variables among the features. Temporal cutoffs
  are respected. Transformations are documented.
- **Status:** IN PROGRESS
- **Level 1 status update (2026-12-10):** environmental QA done (Step 3 v1–v3; CONDITIONAL PASS). The H12
  builder (`offline_followup/step4_h12_dataset.py`) is implemented and its dry run reports 233 joint GWL+RF
  BLOCK-years; Step 4 independent verification is still pending. The operator recorded the build approvals on
  2026-12-10 (`config/step4_h12_operator_decisions.json`), so the approval gate no longer refuses; the feature
  table itself has not been built (Level 2). The four Step 3 defects are closed with regression tests (Level 1).
- **Known blockers:** Depends on M7.

## M9 — Baseline Classification Training
- **Objective:** Train simple, interpretable baseline classifiers.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M8 COMPLETED. ML dependencies approved.
- **Expected outputs:** Baseline models in `models/` and an evaluation report.
- **Acceptance criteria:** The evaluation reports macro-F1, balanced accuracy, per-class
  precision and recall, Critical-class recall, confusion matrix, and geographic and
  chronological splits. No R².
- **Status:** REVIEW PENDING
- **Known blockers:** Prerequisite M8 is not COMPLETED (operator-authorized out of order; see the 2026-12-11 note at the top).
- **Work done (Level 3, 2026-12-11, commit `7399280`; verified CONDITIONAL PASS in `docs/milestone_reports/LEVEL3_VERIFICATION.md`):** majority, state-majority and persistence baselines and logistic regression / random forest / gradient boosting, 5-fold district-grouped CV on 2022–2024 of three separate H12 datasets (`reports/level3_results.md`). No model beat state-majority. Deviation: baseline models were not saved to `models/` (out-of-fold predictions only, in `data/processed/h12_level3/`).

- **Work done (ALL-INDIA Level 3, 2026-12-12, commit `d062ca5`):** baselines and first models on the ADR-0020 tiers (A, B, C never pooled), district-grouped CV on 2022–2024. Persistence is the best method. Handoff `docs/handoffs/ALLINDIA_L3_BASELINES.md`; independent verification pending.

## M10 — Model Improvement
- **Objective:** Improve on the baselines, for example through feature selection, class
  imbalance handling, model choice and tuning.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M9 COMPLETED.
- **Expected outputs:** An improved candidate model with an experiment log.
- **Acceptance criteria:** Improvement is shown on held-out geographic splits, with no
  leakage and a documented tuning protocol.
- **Status:** REVIEW PENDING
- **Known blockers:** Prerequisite M9 is not COMPLETED (operator-authorized out of order; see the 2026-12-11 note at the top).
- **Work done (Level 4, 2026-12-11, commits `708a366`, `ebf96af`; verified CONDITIONAL PASS in `docs/milestone_reports/LEVEL4_VERIFICATION.md`):** nested CV (outer 5 / inner 3, district-grouped), imbalance strategies, ordinal and binary framings, explainability; selection rule committed before tuning (`reports/level4_selection_rule.md`). Improvement over majority is shown; over state-majority it is not. Open verification fixes: E14-1..E14-4 (wording) and G16-1/G16-2 (one-shot guard).
- **Work done (Level 7D, 2026-12-11):** v2 candidates (HGB / RF × nominal / ordinal / two-stage × class weights) with `prior_published_category`, nested district-grouped CV, rule committed before training (`reports/level7_selection_rule.md`). Selected `random_forest|two_stage|none`: mean macro-F1 0.847 vs persistence 0.845 (a tie). Two-stage fallback defect found in the backtest, reported and not fixed. `reports/level7_results.md`; verification pending.

- **Work done (ALL-INDIA Level 4, 2026-12-12, commits `91ccbd8`, `2f1515d`):** selection rule committed before tuning; nested district-grouped CV selected Tier A `rf|none` (0.713 vs persistence 0.685) and Tier B persistence (every candidate tied at 0.899). Verification `docs/milestone_reports/ALLINDIA_L4_VERIFICATION.md`: CONDITIONAL PASS.

## M11 — Independent Model Validation
- **Objective:** Validate the selected model independently on held-out data.
- **Implementation agent:** Claude Code implementation session (independent of the M9/M10 sessions)
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M10 COMPLETED.
- **Expected outputs:** Validation report.
- **Acceptance criteria:** The results reproduce. Limitations and failure regions are
  documented.
- **Status:** REVIEW PENDING
- **Known blockers:** Prerequisite M10 is not COMPLETED (operator-authorized out of order; see the 2026-12-11 note at the top).
- **Work done (Level 4, 2026-12-11, commit `c8dffe9`):** the 2025 chronological test was scored once (`reports/level4_test2025.json`); the Level 4 verification session recomputed every score from the saved predictions. **Independence criterion not met:** the same session ran M9, M10 and the 2025 test. Result: persistence (last published category) beats every model on 2025. The 2025 rows are now used; a new untouched test needs the next official assessment.
- **Work done (Level 7D one-shot held-out run, 2026-12-11):** 2024 backtest (fit rows 2022 only, all without a prior): persistence 0.920 macro-F1 / 0.981 accuracy, selected model 0.001 / 0.002. 2025 (previously seen once): model identical to persistence (0.867 / 0.970). Same session as the training: independence criterion still not met.

- **Work done (ALL-INDIA Level 4 one-shot 2025 test, 2026-12-12, commit `2f1515d`):** Tier A SEALED 1,694 rows: persistence 0.798 macro-F1 beats `rf|none` 0.630 (Critical recall 0.590 vs 0.164). The test was one-shot but not blind: the Level 2 EDA had published sealed 2025 class/change counts (`docs/milestone_reports/ALLINDIA_L2_VERIFICATION.md`, FAIL on V11). Same session family as training: independence criterion not met.
- **Work done (ALL-INDIA Level 5 prospective freeze, 2026-12-12, commit `e6d596e`):** 2026 predictions for 6,754 units frozen and pushed before the official 2026 assessment (`reports/prospective_2026/`, SHA-256 `30539510867b…`, `release_status.md`). Scored once later with `python -m allindia_l5.prospective score`; this is the first untouched test.

## M12 — Model Packaging and Integration
- **Objective:** Package the validated model with metadata and an inference interface for
  AquaViz.
- **Implementation agent:** Claude Code
- **Verification agent:** separate Claude Code verification session
- **Prerequisites:** M11 COMPLETED.
- **Expected outputs:** Packaged model, model card, inference example, integration notes.
- **Acceptance criteria:** Inference reproduces the validated predictions. The model card
  states scope and limitations.
- **Status:** REVIEW PENDING
- **Known blockers:** Prerequisite M11 is not COMPLETED (operator-authorized out of order; see the 2026-12-11 note at the top).
- **Work done (Level 5, 2026-12-11; operator authorized Level 5 although M11 is not COMPLETED):** `models/model3_h12_v1/` (`model.joblib`, `metadata.json`, `MODEL_CARD.md`), `model3_classification/src/predict.py`, FastAPI app `model3_classification/api/app.py`, `reports/FINAL_MODEL_REPORT.md`. The packaged file is refitted on 2022–2025, so it differs from the validated Level 4 fit; inference reproduces the Level 4 predictions when given the Level 4 fit (64/64, and 10/10 in the tests). Handoff `docs/handoffs/LEVEL5_PACKAGING.md`; independent verification pending.
- **Work done (Level 7E, 2026-12-11):** `models/model3_h12_v2/` = persistence + change-risk score (the selected v2 model did not beat persistence in the rolling test); `predict.py` (`ClassifierV2`, `load_classifier`) and the API default to v2; v1 kept unchanged and marked SUPERSEDED in its card; `reports/FINAL_MODEL_REPORT.md` and `reports/sih_slide_numbers.md` regenerated from result files. Handoff `docs/handoffs/LEVEL7E_PACKAGE_V2.md`; independent verification pending.
- **Work done (ALL-INDIA Level 5, 2026-12-12; operator approved Level 5):** `models/model3_allindia_v3/`. Every tier serves the last published category (persistence). Tier A adds the `rf|none` change-risk score; this was an operator decision, post hoc, of 2026-12-12. Tier B: "persistence; no gridded model beat it". Tier C: official history only, no evaluated model, shared response contract `docs/contracts/aquaviz_model_response_v1.json`, `predict.py`/API serve v3 by default and refuse target-year SoE or category inputs, Dockerfile + `requirements-api.txt` (not deployed), `reports/aquaviz_units_v3.geojson`, Colab notebook and `demo_bundle.zip` on v3, reports regenerated from result files. v2 marked SUPERSEDED. Handoff `docs/handoffs/ALLINDIA_L5_DELIVERY.md`; independent verification pending.
