# Handoff Report — Level 8B: Tamil Nadu Firka Boundaries

## 1. Summary
- **Milestone / Task:** Level 8B — Tamil Nadu firka boundaries (Requirement 1 source search gate)
- **Responsible session:** Claude Code implementation session (Google Antigravity)
- **Role:** Implementation
- **Date and time (local, with UTC offset):** 2026-12-11 19:20+05:30
- **Resulting milestone status:** **BLOCKED** (stopped cleanly at **Requirement 1** — no legally downloadable official Tamil Nadu village or firka boundary layer was found across the authorized sources, and `https://www.cra.tn.gov.in/tn_gvillages.pdf` returned HTTP 404)

Because Requirement 1 explicitly directs *"If none can be downloaded legally, stop and report"*, Steps 2–6 (CRA PDF parsing, village-to-CRA join, village-to-firka dissolve, TN GEC label geometry matching, and Step 4/7B GWL+IMD gate counts) were **not executed**. No ML training was run, and the legacy village shapefile in `E:\Aqua` was not read or used.

---

## 2. Requirement 1 — Official Source Search Results

Every remote probe used paced HTTPS requests (`min_interval_seconds = 3.0`) strictly restricted to the allowlisted hosts (`mapservice.gov.in`, `tngis.tn.gov.in`, `www.cra.tn.gov.in`, plus cached `letsencrypt.org` TLS chain `root-yr-by-x1.pem`). All responses were archived unchanged with `.meta.json` and SHA-256 digests under `data/raw/geography/tamil_nadu/`.

| Source & Host | Candidate Layers / Tables | Provider | Vintage | Licence / Terms | Download Method & Verification Result | Usable Legally Without Bypass? |
|---|---|---|---|---|---|---|
| **Bharat Maps NIC**<br>(`mapservice.gov.in`) | `BharatMapService/Admin_Boundary_District` (layers `0` State, `1` District);<br>`Panchayat/AdminGPHierarchy` (layers `0` State, `1` District, `2` Block `BM_BLOCK_2017`, `3` `Gram Panchayat` — `14,456` TN features);<br>`PMAYG/PMAYG_N` (State/District/Block/GP);<br>`Matribhoomi/Matribhoomi` (`160` layers, `0` TN layers);<br>`VibrantVillage` (VVP border states);<br>`swaas/admin17new` (point HQs/habitations) | NIC / Ministry of Panchayati Raj / Govt. of India | `AdminGPHierarchy` updated till Oct 2017 (`1:50,000` SOI topomaps + LGD 2017) | Open ArcGIS REST query endpoint reused across M7 | Public ArcGIS REST `MapServer` (`f=json` / `query`). **No Tamil Nadu Revenue Village, Revenue Taluk, or Revenue Firka polygon layer exists** anywhere across `gismapservice` or `mapserviceserv176`. `Gram Panchayat` (`14,456` polygons in TN) represents rural local-body panchayats, not the `16,744`–`17,164` revenue villages (`1,197` firkas), and excludes urban revenue divisions/corporations such as Chennai. | **No** (no village/firka/taluk boundary layer present) |
| **TNGIS**<br>(`tngis.tn.gov.in`) | Public catalog (`case=getdownloadData`) lists **128** vector layers including `Revenue_Villages_Boundary` (ID `1008`, `.zip`/`.kml`), `Taluk` (ID `1011`), `Panchayat_Village` (ID `1014`), `Block_Boundary` (ID `1013`), `Districts` (`1002`), `Corporations` (`1075`), `Municipality` (`1079`), `Town_Panchayat_Boundary` (`1085`), `Urban_Local_Body_Boundary` (`1262`), `Revenue_Sub_Division_RDO_Jurisdiction` (`1004`).<br>**`0` Firka polygon layers** exist in the 128 downloadable layers (`firka_master.xlsx` with `1,155` firkas and `revenue_village.xlsx` with `17,164` villages exist only in `getAdminCount`). | Tamil Nadu e-Governance Agency (TNeGA), Govt. of Tamil Nadu (collated from Revenue & other TN depts) | Copyright 2023 on translation bundle; per-layer vintage not exposed in `api_results.php` catalog | `assets/lang/translation.js` & `downloads.js` **Terms of Use**: *"GIS based data available in TNGIS should be used for informational purpose only and Not for legal use/not to be shared / published in the public media in any form or in the social media without any prior approval / permission from TNGIS/TNeGA."* Commercial use also prohibited without TNeGA approval. **Disclaimer**: *"There are possibilities of wrong mapping as the data is not yet verified and approved by authorised departments."* | 1. `/geoserver/ows?service=WFS&request=GetCapabilities` returns **HTTP 404**.<br>2. Every shapefile download link in `downloads.html` is gated by `check_download_auth(...)` (`tngis_main.js` L89–141), checking cookie `tngis_user_info` and opening a **Login/Register modal requiring CAPTCHA + OTP**. Per `AGENTS.md` and safety rules, authentication/CAPTCHA/OTP controls were not bypassed and restricted `.zip` files were not fetched. | **No** (login/CAPTCHA/OTP gate + Terms forbid publication/redistribution without TNeGA permission + no Firka polygon layer) |
| **TN Commissionerate of Revenue Administration**<br>(`www.cra.tn.gov.in`) | Official URL `https://www.cra.tn.gov.in/tn_gvillages.pdf` (plus homepage `cra_home.html` and `cra_index_php.html`) | Commissionerate of Revenue Administration & Disaster Management (CRA), Govt. of Tamil Nadu | Homepage copyright 2021; live homepage lists `38` districts, `94` divisions, `317` taluks, **`1,197` firkas**, **`16,744` villages** | Govt. of Tamil Nadu / NIC hosted public portal | `https://www.cra.tn.gov.in/tn_gvillages.pdf` returns **HTTP 404** (`146` bytes nginx error, SHA-256 `55f7d9e99b8e2d4e0e193b2f0275501e6d9c1ebd29cadbea6a0da48a8587e3e0`). Live homepage PDF anchors for districts/divisions/taluks/firkas (`1197 குறுவட்டங்கள்`)/villages (`16744 கிராமங்கள்`) are all `href="#"` placeholders, and `English Version` link is commented out. `firka_adm_t.php`, `village_admn_t.php`, `taluk_level_t.php` contain zero PDF links. | **No** (`tn_gvillages.pdf` HTTP 404; no downloadable hierarchy table) |

---

## 3. Offline Tamil Nadu Label Context Waiting on Boundaries (Read-Only Check)

From `data/processed/groundwater_labels/official_labels_corrected.csv` (recorded in `data/audit/level8b_tn_firkas/source_search_inventory.json`, **4,509** total Tamil Nadu rows across `2022–2025`):

| Year | `assessment_unit_type` in CSV | Scale / Notes | Critical | Over-Exploited | Safe | Saline | Semi-Critical | Total Rows |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `2022` | `UNSPECIFIED` (blank) | Firka-scale (`~1,166`) | 78 | 360 | 463 | 34 | 231 | **1,166** |
| `2023` | `UNSPECIFIED` (blank) | Taluk-scale (`~313`) | 27 | 100 | 125 | 5 | 56 | **313** |
| `2024` | `UNSPECIFIED` (blank) | Taluk-scale (`~313`) | 20 | 106 | 127 | 5 | 55 | **313** |
| `2024` | `FIRKA` | Explicit Firka rows (`34` Saline) | 56 | 392 | 481 | 34 | 239 | **1,202** |
| `2025` | `UNSPECIFIED` (blank) | Taluk-scale (`~313`) | 23 | 103 | 121 | 5 | 61 | **313** |
| `2025` | `FIRKA` | Explicit Firka rows (`34` Saline) | 62 | 386 | 476 | 34 | 244 | **1,202** |
| **Total (`2022–2025`)** | — | — | **266** | **1,447** | **1,793** | **117** | **886** | **4,509** |

Note also the slight official firka count divergence across state registries: `1,195` (Revenue Dept 2021-22 policy note), `1,197` (live `cra.tn.gov.in` homepage), `1,155` (`tngis` `firka_master.xlsx` metadata), and `1,202` (`2024`/`2025` CGWB `FIRKA` label rows). Reconciling these requires both an official boundary polygon source and an official village-to-firka hierarchy file.

---

## 3b. Read-Only Inspection of Public TNGIS Master Excel Tables (Operator Follow-Up)

Per operator confirmation, the public unauthenticated Excel master links exposed on the TNGIS homepage carousel (`#admin_owl`, `tngis_main.js` L1390–1398 — no `check_download_auth` gate) were archived under `data/raw/geography/tamil_nadu/tngis_tables/` and inspected read-only via [tngis_tables.py](file:///e:/classification/level8b_tn_firkas/tngis_tables.py) into `data/audit/level8b_tn_firkas/tngis_master_tables_summary.json` (kept strictly local/offline; no raw tables exported or pushed):

| File | SHA-256 | Data Rows & Scope | Key Schema & Observations | Geometry Included? |
|---|---|---|---|---|
| `firka_master.xlsx` | `be7dd163f1855a96366542973ba47d9ad07025e5aab535f7002f939c16be6cb0` | `17,312` rows on sheet `firkha_master202402210743` (`38` districts, `302` taluks, **`1,155` firkas**, `17,276` unique village LGD codes, `0` empty firka rows) | Maps District (Rev + LGD + Name) → Taluk (Rev + LGD + Name) → Village (Rev + LGD + Name) → Firka (Rev + Name) → Zone → Division. Explains why CRA `tn_gvillages.pdf` (`404`) was partially superseded by TNGIS tabular data, **but** omits `14` LGD taluk entries vs `Taluk.xlsx`: `11` urban Chennai taluks (`AMBATTUR`, `AMINJIKARAI`, `AYANAVARAM`, `EGMORE`, `GUINDY`, `MAMBALAM`, `MYLAPORE`, `PERAMBUR`, `PURASAIVAKKAM`, `TONDIARPET`, `VELACHERI`), `COIMBATORE SOUTH`, `VALPARAI` (`5900`), and `THIRUCHIRAPALLI - WEST` (accounting for the `1,155` vs `1,195`/`1,197` firka gap), while using temporary taluk codes `9997`–`9999` for `VALPARAI`, `MUTHPETTAI`, and `VANAPURAM`. | **No** |
| `Taluk.xlsx` | `92d82001797d641c218c692ceba6d117f7f47f24b34ec3d7f61b8ea78ea8d382` | `315` rows on `Sheet1` | Official District & Taluk Revenue + LGD codes and English/Tamil names. | **No** |
| `revenue_village.xlsx` | `ac849099da992214f6b8d6ce323621f3d5fc50f577e8f4efc7e624a232f4ad35` | `17,277` rows on `Sheet1` + `25` updated-code rows on `Sheet2` | District, Taluk, Village Revenue + LGD codes and English/Tamil names (no firka column; `firka_master.xlsx` holds the firka hierarchy). | **No** |

**Baseline exact uppercase string overlap `(district, unit_name)` against TN GEC labels (before normalization):**
- `2024 FIRKA` (`1,202` rows): `986` match `firka_master.xlsx` firka names within district (`82.0%`) before spelling/Chennai-zone normalization.
- `2025 FIRKA` (`1,202` rows): `993` match `firka_master.xlsx` firka names within district (`82.6%`).
- `2022 UNSPECIFIED` (`1,166` rows): `633` match `firka_master.xlsx` firkas (`54.3%`).
- `2023` / `2024` / `2025 UNSPECIFIED` (`313` rows each): `224` of `313` (`71.6%`) match `Taluk.xlsx` taluk names within district before normalization.

Because none of these spreadsheets contain polygon geometries and `Revenue_Villages_Boundary.zip` / `Taluk.zip` remain login-gated and TNeGA-restricted, the Requirement 1 **BLOCKED** stop gate remains unchanged.

---

## 3c. Inspection of Operator-Supplied `wrd_e_15_2023.pdf` (Tamil Nadu WRD G.O.(Ms) No. 15, Dated 28.03.2023)

The operator provided `https://cms.tn.gov.in/cms_migrated/document/GO/wrd_e_15_2023.pdf`, which was archived unchanged (`1,957,945` bytes, SHA-256 `dc6ebd47d2f38b518797cc7ab9ae7db1ec1807c81b15a3fbc4f717537d0cca14`) under `data/raw/geography/tamil_nadu/cms_go/wrd_e_15_2023.pdf` via `--phase cms_go`.

- **Format:** `28`-page scanned image-based PDF (`pdftotext -table` yields empty text across all `28` pages; inspected visually page by page).
- **Document subject:** *Water Resources (R1) Department — G.O.(Ms.) No. 15, Dated 28.03.2023*: Dynamic Ground Water Resources Assessment for Tamil Nadu as on March 2022 (`GEC-2015` / `IN-GRES`, National Compilation released `10.11.2022`, SG&SWRDC letters dated `21.11.2022` and `04.01.2023`).
- **Totals & Category Breakdown (Page 4, Page 7 Abstract, Page 28 Total):** Assesses **1,166** Revenue Firkas (based on 2017 revenue records) across `37` districts (`360` Over Exploited, `78` Critical, `231` Semi-Critical, `463` Safe, `34` Saline / Poor Quality; **`1,166` total**), including `30` Chennai firkas across inner & outer Chennai taluks.
- **Exact match to `2022` Tamil Nadu GEC labels:** Its category totals (`360 / 78 / 231 / 463 / 34 = 1,166`) match the `1,166` Tamil Nadu `2022` (`assessment_unit_type` blank/`UNSPECIFIED`) rows in `official_labels_corrected.csv` identically, providing official proof that all `1,166` `2022` rows are Revenue Firkas, their parent `District -> Taluk -> Firka` hierarchy (pages `9–28`), and the formal state G.O. approval date (`28.03.2023`).
- **Why it does NOT finish Level 8B firka boundary collection:** `wrd_e_15_2023.pdf` is a scanned G.O. assessment table (District → Taluk → Firka → GEC category). It contains **no GIS polygon boundaries** and **no village-to-firka mappings**. Level 8B remains **BLOCKED** at Requirement 1 waiting on legally downloadable official Tamil Nadu village/firka polygon boundaries (and a complete village-to-firka table covering the urban Chennai/Coimbatore/Trichy taluks missing from `firka_master.xlsx`).

---

## 4. Files Created

### Committed code & handoff docs
| Path | Purpose |
|---|---|
| [__init__.py](file:///e:/classification/level8b_tn_firkas/__init__.py) | Package marker for Level 8B source search and audit tooling |
| [source_search.py](file:///e:/classification/level8b_tn_firkas/source_search.py) | Paced HTTPS source search strictly allowlisted to `mapservice.gov.in`, `tngis.tn.gov.in`, `www.cra.tn.gov.in`, `letsencrypt.org`, `cms.tn.gov.in`; non-overwriting raw archival with SHA-256 + `.meta.json` |
| [audit_summary.py](file:///e:/classification/level8b_tn_firkas/audit_summary.py) | Offline deterministic audit summary builder producing `source_search_inventory.json` from archived probe responses and `official_labels_corrected.csv` |
| [tngis_tables.py](file:///e:/classification/level8b_tn_firkas/tngis_tables.py) | Read-only stdlib `.xlsx` parser inspecting TNGIS `firka_master.xlsx`, `Taluk.xlsx`, and `revenue_village.xlsx` into `tngis_master_tables_summary.json` |
| [test_level8b.py](file:///e:/classification/level8b_tn_firkas/tests/test_level8b.py) | Unit tests for host allowlist enforcement, non-overwrite guarantees, archived source search inventory, and TNGIS Excel master-table metrics |
| [LEVEL8B_TAMIL_NADU_FIRKAS.md](file:///e:/classification/docs/handoffs/LEVEL8B_TAMIL_NADU_FIRKAS.md) | This Level 8B handoff report |

### Local raw archives & audit artifacts (not committed if gitignored/local data)
- `data/checkpoints/level8b_tn_firkas.sqlite` — separate Level 8B `GeoRegistry` SQLite checkpoint tracking probe statuses and request ledger
- `data/raw/geography/tamil_nadu/cra/` — archived `tn_gvillages.pdf.http_404.bin`, `cra_home.html`, `cra_index_php.html`, `firka_adm_t.html`, `village_admn_t.html`, `taluk_level_t.html` + `.meta.json`
- `data/raw/geography/tamil_nadu/source_search/` — archived Bharat Maps REST catalog/layer JSONs (`gismapservice`, `mapserviceserv176`, `AdminGPHierarchy/3` TN count, `Matribhoomi`, etc.) and TNGIS HTML/JS/catalog JSON responses + `.meta.json`
- `data/raw/geography/tamil_nadu/tngis_tables/` — archived `firka_master.xlsx`, `Taluk.xlsx`, `revenue_village.xlsx` + `.meta.json`
- `data/raw/geography/tamil_nadu/cms_go/` — archived `wrd_e_15_2023.pdf` + `.meta.json`
- `data/audit/level8b_tn_firkas/` — `source_search_probes*.json`, `source_search_inventory.json`, and `tngis_master_tables_summary.json`

## 5. Files Modified
- None outside `level8b_tn_firkas/` and `docs/handoffs/LEVEL8B_TAMIL_NADU_FIRKAS.md`. Existing `MILESTONES.md`, `config/project.json`, checkpoints, environmental exports, `E:\Aqua`, and parallel workspace folders (`level7b_more_data/`, `level7c_features/`, etc.) were left untouched.

## 6. Commands Executed
```text
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py                       ->  exit 0 (CRA PDF HTTP_404; BM & TNGIS home archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase followups     ->  exit 0 (CRA home, TNGIS terms/downloads/api HTML, BM Panchayat/Folders archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase inspect2      ->  exit 0 (TNGIS JS scripts, CRA PHP pages, Matribhoomi/JalShakti/Svamitva JSONs archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase inspect3      ->  exit 0 (TNGIS download/API catalog p0, CRA index.php, remaining BM serv176 folders archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase inspect4      ->  exit 0 (TNGIS catalog p20..p120 + swaas/PMAYG/VibrantVillage/REC JSONs archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase inspect5      ->  exit 0 (TNGIS dataView/AdminCount + BM GP TN count=14456 archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase admin_tables  ->  exit 0 (TNGIS firka_master.xlsx, revenue_village.xlsx, Taluk.xlsx archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\source_search.py --phase cms_go        ->  exit 0 (wrd_e_15_2023.pdf 1957945 bytes archived)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\audit_summary.py                       ->  exit 0 (GATE: STOPPED_AT_STEP_1_NO_LEGAL_DOWNLOADABLE_VILLAGE_OR_FIRKA_LAYER; Offline TN rows: 4509)
.\.venv\Scripts\python.exe -B level8b_tn_firkas\tngis_tables.py                        ->  exit 0 (firka_master: rows=17312 dists=38 taluks=302 firkas=1155 villages=17276; Taluk.xlsx rows=315, missing_in_fm=14)
.\.venv\Scripts\python.exe -m unittest level8b_tn_firkas.tests.test_level8b -v        ->  exit 0 (Ran 4 tests, OK)
```

## 7. Tests Performed and Actual Results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| Level 8B unit suite (`4` tests: allowlist enforcement, non-overwrite guard, archived source-search inventory, TNGIS Excel summary) | `.\.venv\Scripts\python.exe -m unittest level8b_tn_firkas.tests.test_level8b -v` | **PASS** | `4` passed, `0` failed, `0` skipped (`18.269s`) |
| Offline audit inventory & TNGIS table rebuild | `.\.venv\Scripts\python.exe -B level8b_tn_firkas\audit_summary.py` and `tngis_tables.py` | **PASS** | Emitted `source_search_inventory.json` and `tngis_master_tables_summary.json` deterministically |

## 8. Blockers
1. **No legally downloadable official Tamil Nadu village or firka polygon layer:**
   - **Bharat Maps NIC (`mapservice.gov.in`)** stops at `Gram Panchayat` (Oct 2017, `14,456` TN polygons) and has no TN Revenue Village, Taluk, or Firka polygon layers.
   - **TNGIS (`tngis.tn.gov.in`)** has no `Firka` polygon layer (`0` of `128`), returns `HTTP 404` on `/geoserver/ows`, gates `Revenue_Villages_Boundary.zip` and `Taluk.zip` behind authenticated Login/Register + CAPTCHA + OTP (`check_download_auth`), and restricts redistribution/legal/commercial use without prior TNeGA permission.
2. **CRA village-to-firka PDF unavailable (`HTTP 404`):**
   - `https://www.cra.tn.gov.in/tn_gvillages.pdf` returned `HTTP 404`, and `cra.tn.gov.in` homepage summary PDF buttons are `href="#"` placeholders.

## 9. Pending Tasks (Blocked at Gate 1)
- Task 2: Parse CRA village-to-firka hierarchy table and compare against `1,195` (policy note) / `1,197` (CRA homepage).
- Task 3: Join village polygons to official village-to-firka lookup table.
- Task 4: Dissolve villages into firka polygons and run geometry validity / gap / overlap / `BM_DISTRICT_CURRENT` nesting checks.
- Task 5: Exact-match TN GEC labels (`2022–2025`, `FIRKA` vs `TALUK` separate) to certified boundaries.
- Task 6: Run certified TN units through Step 4 GWL gates and Level 7B IMD rainfall (`class x year` counts only).

## 10. Next Recommended Action (For Operator)
To unblock Level 8B cleanly without violating portal access controls or terms:
1. **Option A (TNeGA permission + operator-supplied files):** Obtain written TNeGA permission and download `Revenue_Villages_Boundary.zip`, `Taluk.zip`, and `firka_master.xlsx` / `revenue_village.xlsx` via an authorized user login on `tngis.tn.gov.in`, placing them in `data/raw/geography/tamil_nadu/` (with an updated CRA/Revenue village-to-firka mapping table if available).
2. **Option B (Authorized open/official source):** Authorize another official source (e.g., an approved Survey of India / IN-GRES / DataMeet open release or operator-held official Revenue GIS extract — excluding `E:\Aqua` unless explicitly cleared).
3. Request an independent verification session to review this **BLOCKED** finding before proceeding.
