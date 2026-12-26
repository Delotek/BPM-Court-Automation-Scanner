# Lexis Advance Duplicate (DupLa) Checking Rules

**Source of Truth:** This document is the single source of truth for all Lexis Advance duplicate-checking logic, filter gates, search sequences, 5-field matching, and naming conventions. No production code should hardcode behavior not described here.

---

## 1. Environment & Enumeration

- **Attach read-only to Chrome CDP** on `http://127.0.0.1:9222` (signed in to `advance.lexis.com/usresearchhome/` with 3-step filters applied).
- **Session readiness (`ensure_lexis_ready`):** Treat the Lexis Home page, **Search Results page** (`#searchTerms`, `.resultlistheader`, or `Results for:` visible), and **Document view page** (`Document: ...`) as **`READY`**. Only return **`SIGNED_OUT`** when an actual sign-in form or login/signin URL is present.
- **Single First-Pass Ordering:** `run_lexis_dup_stage` must execute **exactly once** as the first Auto-Process pass (immediately after metadata enumeration, **before** any copy, move, or rename into `EXCLUDED/`, `INCLUDED/`, or `NEEDS REVIEW/`). Do **not** leave or run a duplicate second pass after copying.
- **Dynamically list every `.pdf` file** in the target folder (case-insensitive `*.pdf`, sorted alphabetically). Never rely on a hardcoded count.
- **Read all pages** of each PDF locally before searching. If a PDF is low-text/scanned, **still search its filename-extracted Docket Number** and flag it for OCR/manual review.
- **Never silently skip any PDF** or stop at `HAS RESULTS`.
- **Scope note on manual collection rules:** `config/ny_ad2.yaml` selectors and "never rename downloaded briefs" apply **only** to manual NY AD2 collection — Lexis Advance `DupLa` Auto-Process uses verified Lexis selectors and **does** rename `DupLa` / consolidated duplicates per Section 7.
- **Never guess page elements.** Any `UNVERIFIED` selector must raise `SelectorNotVerified` before that stage's browser action.
- **Never overwrite.** Collisions are logged as `COLLISION`, never overwritten.

---

## 2. Mandatory 3-Step Pre-Search Filter Gate

Before running **any** docket search, confirm all 3 filters are active **in order** (re-run only on PDF #1, when the jurisdiction changes, or if a filter chip disappears):

1. **`starting in` → `Briefs, Pleadings and Motions`**
   - Locator: `label.prefilter-label[for="contenttype-select-hlct:1:5"]`
   - Action: Click the label to open/close the Angular dropdown.
   - Assertion: The control visibly displays **`Briefs, Pleadings and Motions`**.
   - Print the exact selector + confirmed text.

2. **`within` (`All Jurisdictions`) → dynamically detected target state** (e.g., **`Kentucky`**)
   - **Dynamic Jurisdiction Detection:** Before searching each PDF, detect its state/jurisdiction from the **court name**, **filename prefix**, or **Page 1 header** (e.g., `KYCOA`, `Kentucky Court of Appeals`, `Supreme Court of Kentucky` → `"Kentucky"`). Store it on the audit object and log:
     `[LEXIS i/N] Jurisdiction detected: <State> (from <source>)`
     If no state can be determined, default to the UI's selected court dropdown and log a warning.
   - **Apply & Verify:** Open the `within` / `All Jurisdictions` dropdown, expand `States & Territories` if collapsed, and call `.check()` on `input#jurisdiction-select-jur:1:40` (or the matching state checkbox dynamically by state label/name).
   - **Re-apply Rule:** Re-run `apply_lexis_filters(page, jurisdiction)` only on PDF #1, when the current PDF's jurisdiction differs from the previous PDF's jurisdiction, or if the **`Narrow by: <State>`** chip is no longer visible.
   - **Assertion:** The checkbox `is_checked() == True` **AND** the **`Narrow by: <State>`** chip is visible on the page.
   - Print the exact selector + confirmed chip text.

3. **`#remember-my-filters-checkbox` → `is_checked() == True`**
   - If `not is_checked()`, call `.check()`.
   - **Assertion:** `#remember-my-filters-checkbox` has `is_checked() == True`.
   - Print the exact selector + confirmed boolean.

4. **Hard Gate Before Searching**
   - Print a single verification line:
     `[FILTERS VERIFIED] starting_in="Briefs, Pleadings and Motions" | within="Narrow by: <State>" | remember=True`
   - **Raise an exception, log `[LEXIS FILTER ERROR: <reason>]`, and STOP immediately** if any of those 3 assertions fails. Do **NOT** type into `#searchTerms` until that exact line has printed.

---

## 3. Search Input Sequence & Top-Bar Reuse

**Fast & Reliable Browser Automation Priority (strict fallback order):**

1. **Check state first (zero clicks):** If `#searchTerms` already contains the query text matching, skip typing entirely and proceed to search.
2. **Direct DOM / JS state trigger:** If the input is mounted but collapsed/hidden, trigger it cleanly via JS before opening dropdowns:
   `el.click()` + `dispatchEvent(new Event('change', { bubbles: true }))` on the target element (e.g., a checkbox).
3. **Instant paste over slow typing:** On `#searchTerms`, always execute:
   `click → Control+a → Backspace → page.keyboard.insert_text(query) → Escape (dismiss "Legal Phrases") → wait 300ms → Enter (or click button.searchbutton)`.
   Fall back to `press_sequentially(query, delay=0)` only if the app rejects `insert_text`.
4. **Reuse live pages & background fetch:** Stay on the current results page and reuse the top `#searchTerms` bar for PDFs `2–N`. For linked documents/PDFs (`OriginalSourceImage`, etc.), never open new tabs/popups — fetch silently via `context.request.get(url)` reusing browser cookies when a direct URL exists; otherwise verify directly from the rendered Document view text.
5. **Hard assertion before continuing:** Never skip verification. Log the exact verified state (`[FILTERS VERIFIED]`, `Results for: <query>`, `osi_method`, etc.) and stop immediately with a real error if any gate fails.
6. **Respect safety/compliance:** Never bypass CAPTCHAs/auth, never modify cookies, never close the user's Chrome session, and never mock/fake pages.

- **Wait for `Results for: <query>`** to load.
- **Docket query:** Strip trailing `-MR` from the docket number (e.g., `2024-CA-0089-MR` → `2024-CA-0089`).
- **Never include** `-MR`, Role, Filing Date, Document Type, or **Party Name fallbacks** in the search query.

---

## 4. Docket-Only Search Rule

- **Search ONLY the Docket / Case Number without trailing `-MR`** (e.g., `2024-CA-0089-MR` → `2024-CA-0089`).
- **Never include** `-MR`, Role, Filing Date, Document Type, or **Party Name fallbacks**.
- If `0` results are returned → immediately record `NOT FOUND` (`INCLUDED/`, or `NEEDS REVIEW / OCR` if low-text/scanned) and advance to the next PDF.
- If `≥ 1` result is returned → proceed to the Sequential Check & Flexible Title Open Gate (Section 5).

---

## 5. Sequential Check & Flexible Title Open Gate

- **Process one PDF at a time** to full completion and checkpoint after each PDF.
- When `≥ 1` result is returned, **click open** every compatible candidate (`a#title_sr{N}`) matching the Docket Number and a compatible Document Title (Brief Type + Role; do not reject solely because Party Name(s) or Role are appended or omitted).
- **Rank multiple candidates** by matching elements and open sequentially until verified. Do not open unrelated results.
- **Do not stop at the results list** — open candidate rows one at a time, read the Document view body, then go back to results before opening the next candidate.

---

## 6. Non-Click `Original Source Image` Check

- **NEVER click or open** `a[data-name="OriginalSourceImage"]` (no new tab, popup, or viewer navigation).
- **Method A (`background-fetch`):** If a direct `href`/`data-*` URL exists, fetch silently via `context.request.get(url)` reusing Lexis cookies, extract text in memory (never rely on `SHA-256` alone), and verify all 5 fields.
- **Method B (`document-view-text-only`):** If JS-only (`href="#"`), do not click; verify all 5 fields directly against the rendered **Document view** header + body text.
- **OSI method logging:** Record `osi_method = "background-fetch"` when Method A runs, and `osi_method = "document-view-text-only"` when Method B runs. Never open the OSI anchor.

---

## 7. Mandatory 5-Field Exact Match Gate & Naming

Before classifying/renaming any PDF as `- DupLa -`, verify **all 5 fields match identically** between the local PDF, the Lexis Document view, and the `Original Source Image` content:

| Field | Description |
|-------|-------------|
| **Court Name** | Must match exactly (case-insensitive substring match allowed) |
| **Docket Number** | Must match exactly (strip `-MR` suffix before comparing) |
| **Party Names** | Must match (order may vary; both directions checked) |
| **Document Title** | Must match (Brief Type + Role; party names optional) |
| **Document Date** | Must match exactly (normalized) |

### Classification & Naming Matrix

| Outcome | Condition | Folder / Naming |
|---------|-----------|-----------------|
| **All 5 fields = `YES`** | Court YES + Docket YES + Parties YES + Title YES + Date YES | `EXCLUDED/<stem> - DupLa - <Exact Cite Lexis>.pdf` *(strip sticky notes)* |
| **Consolidated duplicate** | Docket contains `,` or ` and `, AND not all 5 fields YES | Keep 1 primary; companions → `EXCLUDED/<stem>_Exclude Duplicate consolidated brief.pdf` |
| **0 results (readable PDF)** | Search returned 0 results | `INCLUDED/<original_filename>.pdf` |
| **Any of the 5 fields `NO` or missing** | After exhausting all candidates | `NEEDS REVIEW/<original_filename>.pdf` *(never rename to `- DupLa -`)* |
| **Low-text / scanned PDF** | PDF has insufficient text content (e.g., < 500 chars page 1) | `NEEDS REVIEW / OCR/<original_filename>.pdf` |

**Key constraints:**
- `DUP_LA` name format: `EXCLUDED/<stem> - DupLa - <cite>.pdf` (e.g., `EXCLUDED/2024-CA-0089 - DupLa - 2024 KY APP. CT. BRIEFS LEXIS 104.pdf`)
- **Never** hardcode production credentials, API keys, passwords, or private tokens.
- **Never** expose secrets in source code, logs, documentation, or generated reports.
- **Low-text flagging:** If PDF has < 500 chars of page-1 text **or** the PDF is identified as scanned/imaged, flag for OCR/manual review regardless of Lexis search results.

---

## 8. Output & Verification

1. **Save** this document to `docs/LEXIS_DUPLA_RULES.md`.
2. **Confirm** these rules match the live code:
   - `[LEXIS i/N] Jurisdiction detected: <State> (from <source>)` logged per PDF
   - `[FILTERS VERIFIED]` line printed after 3-step gate (once before PDF #1, or when re-applied)
   - `[LEXIS i/N] Searching docket: <docket_no> -> <count> result(s)` logging format
   - `Opened sr{ri}: <cite> | 5-field: C/D/P/T/Dt=<Y/N>` per-row logging
   - `Result -> <DUP_LA | EXCLUDE_CONSOLIDATED | NEEDS_REVIEW | INCLUDED | NEEDS_REVIEW_OCR>` final classification log
3. **Run** `python -m compileall -q .` (no tests / `pytest`) and confirm the document path and any code gaps found.
4. **Do NOT** close Chrome, do NOT modify cookies/auth, do NOT bypass CAPTCHAs.
5. **Do NOT** create new test files, `_FakeAdapter` stubs, mock scripts, or temporary harnesses unless explicitly asked.
6. **Do NOT** invoke TDD (`superpowers:test-driven-development`) or `superpowers:subagent-driven-development` for live checks, debugging runs, or quick fixes.

---

## Change Log

| Date | Version | Change |
|------|---------|--------|
| 2026-12-26 | v1.0 | Initial release — all 8 sections |
| 2026-12-26 | v1.1 | Added hard filter-gate assertion line (Section 2.4) |
| 2026-12-26 | v1.2 | Clarified low-text / scanned PDF handling (Section 7) |
| 2026-12-26 | v1.3 | Added `ensure_lexis_ready` page-state rule and single first-pass ordering (Section 1), scoped NY AD2 collection rules, added dynamic per-PDF jurisdiction detection (Section 2.2), and aligned `osi_method` logging for Method A/B (Section 6) |