# Release status of the official 2026 assessment at the freeze — prospective test, target year 2026

- **Freeze:** `reports/prospective_2026/predictions_2026.csv` and `manifest.json`, generated 2026-12-12T12:42:46Z (UTC).
  The predictions SHA-256 is `30539510867b918de0bb050a989a32264e243b930e291f19372c03bc90f8edf3`. Both files are committed and pushed together with this file.
- **Recorded by:** the ALL-INDIA Level 5 implementation session, 2026-12-12, from web searches plus a page read of the
  sources below. The operator confirmed on 2026-12-12 that the official 2026 assessment is **not published**.

## (a) No official 2026 national assessment found

- I found no PIB release and no CGWB publication of the 2026 national Dynamic Ground Water Resources assessment as of
  the freeze time.
- The CGWB publications repository (https://cgwb.gov.in/cgwbpnm/) lists no 2026 Dynamic Ground Water Resources title.
  Its newest titles in that series are the state-level "Dynamic Ground Water Resources of …, 2025" reports, posted
  7 May 2026. I read part of the page verbatim and the rest only as an extracted summary.

## (b) Unverified Pareeksha claim, 19 October 2026

- https://pareeksha.in/news/2026/10/19/ministry-of-jal-shakti-releases-national-dynamic-ground-water-assessment-report-2026-showing-rising-aquifer-recharge
  says that the Ministry of Jal Shakti and CGWB released a "Dynamic Ground Water Resource Assessment Report 2026" on
  Monday 19 October 2026.
- It gives these figures: recharge 449.08 BCM, extractable 407.21 BCM, withdrawal 241.34 BCM.
- **There is no PIB or CGWB link**, only a generic "Source: Ministry of Jal Shakti / CGWB" footer. Pareeksha is an
  exam-preparation aggregator. The claim is **unverified**.

## (c) Kashmir Images, 18 October 2026, contradicts (b)

- https://thekashmirimages.com/2026/10/18/jk-to-assess-groundwater-resources-across-149-units-under-2026-exercise/
  reports a Union Territory coordination committee meeting on GWRA-2026. The meeting "reviewed the proposed
  assessment of dynamic groundwater resources across 149 assessment units" and discussed its methodology.
- J&K was therefore still starting its 2026 assessment on 18 October. State assessments come before the national
  compilation, so this contradicts a national release on 19 October.

## (d) Past national releases came November–January, through PIB

- **2025 assessment:** the earliest official evidence of its release is **PIB PRID 2206073**, posted 18 December 2025
  ("Findings of Dynamic Groundwater Resources Assessment"), which quotes the 2025 national figures
  (https://www.pib.gov.in/PressReleasePage.aspx?PRID=2206073).
- **PIB PRID 2220203** (29 January 2026) is a later Lok Sabha reply on the same assessment
  (https://www.pib.gov.in/PressReleasePage.aspx?PRID=2220203).
- Earlier: the 2022 assessment was released through PIB PRID 1874808 on 9 November 2022. This is the approved
  availability date recorded in ADR-0019 and `config/label_availability_approved.json`.
- The 2025 release date does **not** affect any cutoff used by the model: the 2026 predictions use only inputs
  observed or published on or before **C(2026) = 2025-03-31**. The 2025 labels (available 2026-01-02) are not inputs.

## Rule

If an official release of the 2026 assessment is later found dated **before the freeze timestamp above**, the 2026
score must be labelled **NOT PROSPECTIVE** in every report: the score file, the model card, FINAL_MODEL_REPORT.md,
the slide numbers and any handoff. `python -m allindia_l5.prospective score` also refuses to run if the predictions'
first commit is not earlier than the official publication date it is given.
