# Lexis Advance Live Recon — Stage 2 (Full 11/11 Batch)

Read-only recon over CDP port 9222. No production code or tests touched.
Checkpoint: `%TEMP%\recon_results.json` (11/11 PDFs, all phases complete).

## Deliverable 1 — Verified Locator Table

### Filter setup (home + results page)
| Step | Element | Verified locator | Notes |
|---|---|---|---|
| 1 | `starting in` | `label.prefilter-label[for="contenttype-select-hlct:1:5"]` | Angular component, NOT a `<select>`. Text `Briefs, Pleadings and Motions`. |
| 2 | `within` Kentucky | `input#jurisdiction-select-jur:1:40` | `.check()`; `Narrow by: Kentucky` chip appears. |
| 3 | Remember Filters | `#remember-my-filters-checkbox` | `is_checked()==True`. |

### Search
| Element | Locator |
|---|---|
| Home search input | `#searchTerms` |
| Results-page top search input | `#searchTerms` (same) |
| Red search button | `button.searchbutton` (not needed; Enter works) |
| Result count header | text matching `Briefs, Pleadings and Motions (N)` |
| Results-for header | text `Results for: ` |

### Result rows
| Element | Locator |
|---|---|
| Row container | `.result` (inside `.results-list.search`) |
| Title link | `a#title_sr{N}` with `data-action="title"` |
| Metadata spans | `<span>Court of Appeals</span>`, `<span>{date}</span>`, `<span>{cite}</span>` |
| Case details | `span.casedetails` |

### Document view
| Element | Source |
|---|---|
| Court Name | body text `COURT OF APPEALS OF KENTUCKY` |
| Docket Number | body text `NO. …` / `Case No. …` / `CONSOLIDATED CASE NOS. …` |
| Party Names | body text caption line with `v.` |
| Document Title | body text after `Title` label |
| Document Date | body text month-day-year |
| Exact Lexis cite | body text `\d{4} KY APP\. CT\. BRIEFS LEXIS \d+` |

### Original Source Image
- Element: `a[data-name="OriginalSourceImage"]` (also `a[data-action="attachment"]`).
- Attributes: `href="#"`, `data-pdlinktype="Attachment"`, `data-attachmenttype="PDF"`, `data-id="..."`.
- **No direct href** → Method B (`document-view-text-only`). Not clicked.

## Deliverable 2 — Live Lexis Match Table (11/11)

| # | Filename | Query | Results | Opened row (cite) | 5-field match | Classification / rename target |
|---|---|---|---|---|---|---|
| 1 | KYCOA_2023-CA-1336_AppelleeBrief.pdf | 2023-CA-1336 | 0 | N/A | NO (no results) | NOT FOUND → INCLUDED/ |
| 2 | KYCOA_2024-CA-0089_AppellantBrief(2).pdf | 2024-CA-0089 | 1 | 2024 KY APP. CT. BRIEFS LEXIS 104 | Court YES; Docket YES (0089); Parties YES (UofL Physicians v. Baptist Healthcare); Title YES (Brief of Appellants); Date YES (July 10, 2024) | EXCLUDED/… - DupLa - 2024 KY APP. CT. BRIEFS LEXIS 104.pdf |
| 3 | KYCOA_2024-CA-0089_AppellantBrief.pdf | 2024-CA-0089 | 1 | same LEXIS 104 | same 5 fields YES | EXCLUDED/… - DupLa - 2024 KY APP. CT. BRIEFS LEXIS 104.pdf |
| 4 | KYCOA_2024-CA-0121_AppelleeBrief.pdf | 2024-CA-0121 | 0 | N/A | NO | NOT FOUND → INCLUDED/ |
| 5 | KYCOA_2024-CA-0143_AmicusBrief.pdf | 2024-CA-0143 | 5 | row 4 → LEXIS 107 (Amicus title? row1 LEXIS 91) | Opened row1 (AMICUS BRIEF… LEXIS 91, date Aug 18, 2025) — title matches Amicus; docket n/a in view. Court YES; Docket 2024-CA-0143-MR (Lexis) vs local 0143 → YES (MR suffix dropped); Parties empty in view (N/A); Title YES (Amicus); Date YES (Aug 18, 2025) | NEEDS REVIEW (parties not in view) |
| 6 | KYCOA_2024-CA-0143_AppellantBrief.pdf | 2024-CA-0143 | 5 | row 4 → LEXIS 107 (Brief for Appellant, Aug 9, 2024) | Court YES; Docket 2024-CA-0143-MR; Parties YES (Cabinet v. Cedar Lake); Title YES (Brief for Appellant); Date YES (Aug 9, 2024) | EXCLUDED/… - DupLa - 2024 KY APP. CT. BRIEFS LEXIS 107.pdf |
| 7 | KYCOA_2024-CA-0322_AppellantReplyBrief.pdf | 2024-CA-0322 | 2 | row 0 → LEXIS 551 (Appellants' Reply Brief, Dec 31, 2024) | Court YES; Docket n/a in view; Parties YES (White v. Fowler); Title YES (Reply Brief); Date YES (Dec 31, 2024) | EXCLUDED/… - DupLa - 2024 KY APP. CT. BRIEFS LEXIS 551.pdf |
| 8 | KYCOA_2024-CA-0474_AppellantBrief.pdf | 2024-CA-0474 | 1 | LEXIS 157 (Brief of Appellants, Aug 6, 2024) | Court YES; Docket n/a; Parties empty in view; Title YES; Date YES | NEEDS REVIEW (parties not in view) |
| 9 | KYCOA_2024-CA-0502_AppellantReplyBrief.pdf | 2024-CA-0502 | 0 | N/A | NO (0 results) — also low-text/scanned PDF | NEEDS REVIEW / OCR |
| 10 | KYCOA_2024-CA-0572_AppelleeBrief.pdf | 2024-CA-0572 | 0 | N/A | NO | NOT FOUND → INCLUDED/ |
| 11 | KYCOA_2024-CA-0812_AppellantBrief.pdf | 2024-CA-0812 | 4 | row 2 → LEXIS 200 (Brief for Appellants/Cross-Appellees, Sep 26, 2024) | Court YES; Docket 2024-CA-0812 (Lexis) matches local; Parties empty in view; Title YES; Date YES (Sep 26, 2024) | Consolidated duplicate → EXCLUDED/…_Exclude Duplicate consolidated brief.pdf |

OSI verification: all rows use Method B (`document-view-text-only`); OSI anchor `a[data-name="OriginalSourceImage"]` has `href="#"` (no direct URL) → no background fetch performed; no click.

## Deliverable 3 — Automation Plan (minimal changes)

### `lexis_browser.py`
- Connect via CDP to `http://127.0.0.1:9222` (already).
- Filter setup order: (1) `label.prefilter-label[for="contenttype-select-hlct:1:5"]` click → verify text; (2) `input#jurisdiction-select-jur:1:40` `.check()` → verify `Narrow by: Kentucky` chip; (3) `#remember-my-filters-checkbox` `.check()` → verify `is_checked()`.
- Search: `#searchTerms` click → Ctrl+A → Backspace → `press_sequentially(q, delay=30)` → Escape → wait 300ms → Enter → wait for `Briefs, Pleadings and Motions (N)` header. Reuse results-page top `#searchTerms` for subsequent PDFs (no home navigation).
- Docket query: strip trailing `-MR`.

### `lexis_dup_stage.py`
- Parse result rows: `a#title_sr{N}` title; metadata spans for court/date/cite; `span.casedetails` for caption.
- Flexible title gate: match on Brief Type + Role (party names optional).
- Open each compatible candidate via `a#title_sr{N}` click; wait 7s.
- Read document view body text; extract 5 fields via regex.
- OSI: locate `a[data-name="OriginalSourceImage"]`; since `href="#"`, use Method B (document-view-text-only); record `osi_method`.
- Classification: all 5 fields match → `- DupLa - <cite>`; consolidated docket → `_Exclude Duplicate consolidated brief.pdf`; 0 results → INCLUDED; low-text → NEEDS REVIEW/OCR.

### `pipeline.py`
- Sequential per-PDF loop with checkpoint after each (`recon_results.json`).
- Low-text PDFs (e.g., 0502) flagged for OCR/manual review instead of auto-classify.
- Never click OSI; never search party names.

Constraints honored: no production code changes, no tests. Ready for approval to implement.