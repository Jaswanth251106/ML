# AquaViz Model 3: targeted OCR plan for scanned official assessment documents

- **Date:** 2026-12-06.
- **Session:** Claude Code implementation session.
- **Status:** REVIEW PENDING. OCR was **not** run and **nothing was installed**.
- **Before OCR can run:** the operator must approve it (`config/ocr_approval.json`, not created), and it must not run while the collectors are short of RAM.

**Code:**
- `offline_followup/ocr_plan.py` — page inventory.
- `offline_followup/ocr_workflow.py` — enrichment, priority order, commands, TSV parsing, candidate extraction and comparison.
- `offline_followup/run_ocr.py` — the gated executor; `--dry-run` only lists jobs.

**Outputs, in `data/audit/offline_followup/`:**
- `ocr_execution_plan.csv` — one row per document, with the scanned page ranges.
- `ocr_priority_manifest.csv` — ranked and enriched.
- `followup_summary.json` → `ocr`, `ocr_manifest`

## 1. Existing OCR output

**None exists.** The search was targeted rather than a whole-drive scan:
- the project's code, config and docs, and the text caches under `data/interim/`;
- the legacy roots documented in `config/m1_legacy_sources.json` (`E:\Aqua`, `E:\MODEL`, `D:\ML_data`), searched to depth 5 for `*ocr*`, `*.hocr` and `*tesseract*`;
- the legacy GEC work in `D:\ML_data\AquaViz_ML`, searched by content. Its Tamil Nadu tables are manual transcriptions, not OCR.

The M6 and nationwide label handoffs all state that no OCR was done. On the tools side, Tesseract, ocrmypdf, pdftoppm, ImageMagick and Ghostscript are absent. Only `pdftotext` 4.00 (xpdf, bundled with Git) is installed.

## 2. Scanned document inventory (from existing page-level text caches; no page was rendered)

**Rule:** a page needs OCR if its cached `pdftotext -table` text has fewer than 20 non-blank characters. This uses the per-page cache from the M6 and nationwide extraction, one file per page, for all 75 documents.

| | Documents | Pages needing OCR |
|---|---:|---:|
| Partly scanned | 73 | – |
| No text layer at all (CGWB-NAT-2020-APX, CGWB-NAT-2022-APX) | 2 | 453 |
| **Total** | **75** | **1,542** |

For each document, `ocr_priority_manifest.csv` gives:
- state, year, file path and SHA-256;
- total pages and pages with a text layer;
- the exact scanned page ranges;
- the pages from which text-layer records were already extracted;
- **scanned pages next to already-extracted table pages**, within ±3 pages (likely continuation pages of a table);
- records already extracted;
- units in the national list for that state and year;
- "potentially missing" records.

Other scanned pages are marked `UNKNOWN (not assumed to contain labels)`. Many are covers, maps or figures: for example the alternating odd pages in the national reports.

**"Potentially missing" needs careful reading.** It counts units in the national list for that state and year that have **no record from that state document**. Their **category is already known** from the national list. What is missing is the state table's printed stage and resource figures, which allow independent recomputation and corroboration. It does not mean labels are missing from the project.

## 3. Priority order (demonstrated gaps first, then source importance, then the pilot states)

| Class | Documents | Scanned pages | Meaning |
|---|---:|---:|---|
| P1 | 46 | 432 (198 targeted pages) | Demonstrated gap: either no unit table could be found in the text layer while units are expected, or scanned pages sit next to extracted table pages |
| P2 | 12 | 968 | No unit table extracted, but no demonstrated unit-label gap. National appendices 2020/2022/2023 (district tables) and national reports |
| P3 | 17 | 142 | Unit table already fully extracted. Scanned pages are covers, maps or annexures, for cross-checks only |

**The 198 targeted P1 pages** are taken from the dry run, `run_ocr --dry-run --priorities P1`:
- for a document with adjacent pages, only those pages;
- for a document with no unit table at all, all of its scanned pages.

**Four pilot states:**

| Rank | Document | Scanned pages | Why |
|---|---|---|---|
| 1 | **OD-2025** (Odisha 2025 state report) | 3, 6–8, **140–162**, 171 | No unit table in the text layer. 314 units have no state-report figures, so the unit annexure is probably in pp.140–162. **The highest-value OCR target.** |
| 15 | RJ-2025 | 138, 141–143 | p.138 is next to the extracted unit annexure (cross-check) |
| 16 | TN-2025 | 76 (+ 3, 6–7, 118–127, 129) | p.76 is next to the firka table |
| 17 | TN-2024 | 72 (+ 2, 4–7, 10, 14, 114–124, 126) | p.72 is next to the firka table |
| 59–64 | MP-2023/24/25, RJ-2023, OD-2023, OD-2024 | 2–28 each | Fully extracted (317 / 309 / 314 records); P3 |

Other states' P1 documents include:
- state reports with no unit table found: Telangana 2024 (620 units), Tripura 2023, Arunachal Pradesh 2025, Nagaland 2025, Meghalaya 2024 and 2025, Goa, Puducherry, Andaman and Nicobar Islands, Lakshadweep, Chandigarh and Uttarakhand 2025;
- partial extractions: Maharashtra 2025 (2 records extracted vs 359 units), Assam 2025, Gujarat 2025 and Haryana 2025.

## 4. Workflow (implemented; offline logic tested)

1. **Select pages** from `ocr_priority_manifest.csv` by priority class (`run_ocr.jobs`).
2. **Render** a page with `pdftoppm -f N -l N -r 300 -gray -png` (`ocr_workflow.render_command`). The temporary image goes in `data/interim/ocr/` and is discarded after OCR.
3. **OCR** with `tesseract <img> <out> -l eng --psm 6 tsv` (`ocr_command`). The raw TSV is kept as `data/interim/ocr/<doc_id>/page_NNNN.tsv` for review, which preserves the original OCR text and word confidences.
4. **Assemble lines** (`parse_tsv`): words are grouped by block, paragraph and line, and each line keeps its mean and minimum confidence.
5. **Extract candidate rows** (`extract_candidates`): a candidate is a line ending in a category token (Safe, Semi-Critical, Critical, Over-Exploited, or codes such as SC and OE) after a number. Each candidate keeps:
   - document ID, page, line number, source SHA-256, state and year;
   - the district and unit name as OCR read them, the category, and the stage as both raw token and value;
   - confidences, the full OCR line, and `extraction_method = "OCR:tesseract <version>"`.
6. **Flag uncertain values:**
   - `CONFUSABLE_CHARACTERS_IN_STAGE` (O/l/I/S/B/Z read inside a number);
   - `LOW_CONFIDENCE_STAGE` or `LOW_CONFIDENCE_CATEGORY` (confidence below 80);
   - `STAGE_IMPLIES_<CLASS>`, using the official boundaries (≤70, >70–≤90, >90–≤100, >100);
   - `STAGE_NOT_NUMERIC`.
7. **Compare with the M6 labels** (`compare_with_labels`), matching on letters-only state, year, district and unit:
   - `MATCHES_EXISTING_LABEL_REJECTED` (never inserted twice);
   - `DUPLICATE_WITHIN_OCR_REJECTED`;
   - `CONFLICTS_WITH_EXISTING_LABEL_REVIEW`;
   - `NEW_CANDIDATE_REVIEW`.
8. **Review queue:** every candidate has `review_status = OCR_CANDIDATE_PENDING_MANUAL_VERIFICATION` and `approved_label = NO`.
   - An OCR candidate can enter M6 only after a person checks it against the page image, it passes the M6 validators, and a separate session verifies it.
   - `offline_preparation.labels.evidence` already marks any `extraction_method` containing "OCR" as `OCR_SOURCED` (REVIEW).

**Tests:** 5 in `offline_followup/tests/test_urban_ocr_forecast.py::OcrWorkflow`, covering:
- inventory and adjacency logic;
- candidate provenance and uncertainty flags;
- duplicate rejection and conflict flagging;
- the executor refusing without approval, without tools inside `tools/ocr/`, or with low RAM;
- commands being built, not run.

Plus 2 tests in `test_offline_followup.py::OcrPlan`.

## 5. Tool recommendation

| Tool | Verdict | Dependencies | Size | RAM | Speed | Tables |
|---|---|---|---|---|---|---|
| **Tesseract 5.x (UB Mannheim Windows build) + xpdf `pdftoppm`** | **Recommended** | Two standalone executables plus `eng.traineddata`; **no Python package**; called through `subprocess` | ~70–100 MB | ~250–450 MB per page, one worker | ~4–15 s per page at 300 dpi | Fair: TSV word boxes and confidences allow rows to be rebuilt; columns are checked against M6 |
| OCRmyPDF | Alternative | Python package + Tesseract + Ghostscript (its installer writes outside the project) | ~150–250 MB | ~300–600 MB | Similar | Same engine. Advantage: adds a text layer that the existing `pdftotext -table` parsers could reuse |
| PaddleOCR (PP-Structure) | Not now | paddlepaddle, opencv; likely conflicts with numpy 2.x in `.venv` | ~1–2 GB | 1.5–3 GB | ~2–6 s per page | Good table structure |
| EasyOCR | Not recommended | PyTorch | ~2 GB | 1.5–2.5 GB | Slow on CPU | None |

All figures are **estimates**; nothing could be measured, because no OCR tool is installed. CPU: any x64 machine; no GPU needed.

## 6. Installation plan (commands for the operator; **not executed**)

The tools go in `E:\classification\tools\ocr\`, with no PATH change and no change to `.venv`:

```powershell
# 1. xpdf tools (pdftoppm). Check the current version at https://www.xpdfreader.com/download.html
New-Item -ItemType Directory -Force E:\classification\tools\ocr | Out-Null
# download xpdf-tools-win-<version>.zip from that page into E:\classification\tools\ocr\, then:
Expand-Archive E:\classification\tools\ocr\xpdf-tools-win-<version>.zip -DestinationPath E:\classification\tools\ocr\xpdf
Get-FileHash E:\classification\tools\ocr\xpdf-tools-win-<version>.zip -Algorithm SHA256

# 2. Tesseract 5.x. Take the installer named on https://github.com/UB-Mannheim/tesseract/wiki
Get-FileHash .\tesseract-ocr-w64-setup-<version>.exe -Algorithm SHA256
.\tesseract-ocr-w64-setup-<version>.exe /S /D=E:\classification\tools\ocr\tesseract
#   Note: this NSIS installer may write an uninstall registry entry and a Start-menu item OUTSIDE the project.
#   That needs explicit operator approval (CLAUDE.md: nothing outside E:\classification).
#   Alternative without registry writes: extract the installer with 7-Zip into the same folder.
E:\classification\tools\ocr\tesseract\tesseract.exe --version
E:\classification\tools\ocr\tesseract\tesseract.exe --list-langs      # must include eng
```

**Approval file:** the operator writes `config/ocr_approval.json`. The executor refuses to run without it.

```json
{"approved": true, "approved_by": "<operator>", "approved_utc": "<time>", "scope": "P1",
 "tesseract": "E:/classification/tools/ocr/tesseract/tesseract.exe", "tesseract_version": "<x>",
 "pdftoppm": "E:/classification/tools/ocr/xpdf/bin64/pdftoppm.exe"}
```

## 7. Resource plan

- **Workers:** one page at a time.
- **RAM:** the executor requires **≥ 3 GiB free** before starting and before every page, and pauses itself below that. The rainfall collector stops itself below 1 GiB, and current free RAM is often 1.4–2.2 GiB, so **OCR should run only when the collectors are idle or RAM is clearly higher**.
- **Time:** the 198 targeted P1 pages take about 15–50 min. All 1,542 scanned pages take about 2–6.5 h.
- **Disk:** about 0.05–0.2 MB of TSV per page is kept, under 0.5 GB in total. Temporary images are 1–3 MB each and deleted page by page.
- **Resumable:** an existing `page_NNNN.tsv` is not OCR'd again.

## 8. Expected outputs

- `data/interim/ocr/<doc_id>/page_NNNN.tsv` — the raw OCR, kept as evidence.
- `data/audit/offline_followup/ocr_candidates.csv` — candidates with provenance, flags, comparison status and review status.
- **No change** to M6 label files. Accepted candidates would enter only through a reviewed M6 extraction step.

## 9. Awaiting operator approval

1. Install the two tools inside `tools/ocr/` (including the registry question for the Tesseract installer).
2. Write `config/ocr_approval.json` with the scope (P1 first; OD-2025 pp.140–162 is the most valuable single target).
3. Choose a time window when RAM is clearly above 3 GiB.
4. Decide whether the 2020/2022 national appendices (453 pages, district tables, P2) are worth OCR. They would add district-level cross-checks, not unit labels.
