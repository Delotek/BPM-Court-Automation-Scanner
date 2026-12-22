# Live-Site Verification Procedure — NY AD2 (Work PC)

**Status: NOT YET EXECUTED.** No live-site verification has been performed. Nothing in
this document should be recorded as "verified" until the steps below have actually run
on the work PC and the evidence files exist.

**Where to run:** the work PC, where authorized access to the court websites is
available. This machine (dev PC) is not authorized/able to reach the sites.

**Scope:** confirm the selectors in `config/ny_ad2.yaml` against the live pages, and
discover real values for the three selectors currently marked `UNVERIFIED`.

**Sites:**
- Handdowns: https://www.nycourts.gov/courts/ad2/handdowns.shtml
- NYSCEF CaseSearch: https://iapps.courts.state.ny.us/nyscef/CaseSearch

---

## 0. Rules that apply during this procedure

1. **Never bypass a security challenge.** If a CAPTCHA, hCaptcha, or Cloudflare
   "Verify you are human" page appears, STOP and complete it manually in the visible
   browser window. No automation, no solver, no cookie replay, no fingerprint tricks.
2. **Never guess selectors.** A selector goes into `config/ny_ad2.yaml` only after it
   has been observed on the live page (DOM inspection or captured element dump).
3. **Do not run this on launch-critical paths.** The app itself must still make no
   network request on launch; this procedure is a separate, manual recon run.
4. Keep every artifact (HTML, JSON, screenshots) in the `recon/` output directory so
   the confirmation is auditable.

---

## 1. What is currently verified vs. UNVERIFIED

From `config/ny_ad2.yaml` (selectors section):

| Group | Key | Current value | Status |
|---|---|---|---|
| handdowns | `calendar_heading` | `#Handdown .fc-toolbar h2` | to confirm |
| handdowns | `decision_links` | `a[href*="HANDDOWN_LIST"]` | to confirm |
| handdowns | `month_links` | `a[href*="Handdowns/"]` | to confirm |
| handdowns | `motion_list_links` | `a[href*="MOTION_LIST"]` | to confirm |
| nyscef | `case_search_input` | `#txtCaseIdentifierNumber` | to confirm |
| nyscef | `case_search_submit` | `button[name='btnSubmit'][aria-label='Search by case number search']` | to confirm |
| nyscef | `caption` | `UNVERIFIED` | **must discover** |
| nyscef | `document_link` | `UNVERIFIED` | **must discover** |
| nyscef | `result_link` | `UNVERIFIED` | **must discover** |

Where each UNVERIFIED selector is consumed (all raise `SelectorNotVerified` today):

- `caption` — `ny_ad2.py` `case_caption()` (~line 719): the case title/caption text on
  the NYSCEF case-details page.
- `document_link` — `ny_ad2.py` `brief_documents()` (~line 736): the anchor for each
  document row in the case-details document list.
- `result_link` — `ny_ad2.py` search-result handling (~line 607): the anchor to the
  case-details page from the search-results list.

Until recon confirms them, Stages 4–5 (NYSCEF search, brief matching) correctly refuse
to run. That is expected behavior, not a bug.

---

## 2. Step-by-step procedure

### Option A — automated recon script (recommended first pass)

On the work PC, from the project root:

```powershell
python tools/recon_ny.py --interactive
```

This opens a **visible** Edge/Chrome window (never headless by default) and writes to
`recon/`:

- `handdowns.html`, `handdowns.png`, `handdowns_elements.json`, `handdowns_links.json`
- `sample_motion_list.pdf`, `sample_decision.pdf` (+ first 40 text lines and extracted
  dockets printed to console)
- `nyscef_search.html`, `nyscef_search.png`, `nyscef_search_elements.json`,
  `nyscef_candidate_inputs.json`
- In `--interactive` mode, after you complete each manual step:
  - `nyscef_results.html/png/elements.json` (search-results page)
  - `nyscef_case.html/png/elements.json` (case-details page)

**CAPTCHA handling:** when hCaptcha or Cloudflare appears, do nothing in the console —
complete the challenge in the visible browser window, then press Enter at the prompts.
The script waits for you. Do not rerun with `--headless` to "skip" a challenge.

### Option B — Playwright MCP (interactive inspection)

If Playwright MCP is available on the work PC, drive the browser interactively instead
of (or after) Option A. Per-site checks:

**Handdowns page:**

1. Navigate to the handdowns URL. If Cloudflare challenges, complete it manually and
   wait for the page to settle.
2. Snapshot the page. Confirm:
   - Calendar heading element matches `#Handdown .fc-toolbar h2` (the month title such
     as "December 2026").
   - Anchors whose `href` contains `MOTION_LIST` exist (motion lists).
   - Anchors whose `href` contains `HANDDOWN_LIST` exist (decisions).
   - Anchors whose `href` contains `Handdowns/` exist (per-month calendar pages).
3. If any pattern does not match, record the actual `id`/`class`/`href` shape of the
   real elements from the snapshot — do not edit the config from memory.

**NYSCEF CaseSearch:**

1. Navigate to the CaseSearch URL. If hCaptcha appears, complete it manually.
2. Confirm `#txtCaseIdentifierNumber` (text input) and the case-number search submit
   button (`button[name='btnSubmit']` with aria-label "Search by case number search").
3. Enter one known docket number (e.g. from a downloaded decision PDF) and submit.
4. On the **search-results page**, inspect the anchor that leads to the case details.
   Candidate selectors to evaluate (in order of robustness):
   - `a[href*="CaseDetail"]` / `a[href*="CaseSearch?casenum"]` — pick the actual
     href shape observed, not a guess.
   - Record the chosen selector as the proposed `result_link`.
5. Click through to the **case-details page**. Record:
   - The element holding the case caption (usually a heading or bold label near the
     top; note its tag, id, and class) → proposed `caption`.
   - The anchor(s) in the document/filing list table → proposed `document_link`
     (note: there may be several; the adapter expects a locator that matches the
     brief-document rows).
6. Capture `document.querySelector(...)` results or an accessibility snapshot as
   evidence for each proposed selector.

### Option C — end-to-end smoke through the app/CLI (after Options A/B)

Only after the three UNVERIFIED selectors are filled in:

```powershell
python -m bpm_court_autoscan.cli connect
python -m bpm_court_autoscan.cli documents --month YYYY-MM
```

Then a single-docket GUI run to exercise Stage 4–5. Any `SelectorNotVerified` error
means a selector is still `UNVERIFIED` — fix the config first.

---

## 3. Recording results in config

For each confirmed selector, edit `config/ny_ad2.yaml` **only with the observed
value**, replacing the `UNVERIFIED` string, e.g.:

```yaml
  nyscef:
    caption: "<observed selector>"
    document_link: "<observed selector>"
    result_link: "<observed selector>"
```

If a live element contradicts a currently verified selector (e.g. the handdowns
calendar markup changed), update it to the observed value and note the change in
`docs/PROJECT_STATUS.md` with the date of the recon run.

---

## 4. Acceptance checklist (all must be true before "live-verified" is claimed)

- [ ] `recon/handdowns_elements.json` captured from the live page
- [ ] `recon/nyscef_search_elements.json` captured from the live page
- [ ] `recon/nyscef_results_elements.json` captured (search results, after manual CAPTCHA)
- [ ] `recon/nyscef_case_elements.json` captured (case details)
- [ ] `calendar_heading`, `decision_links`, `month_links`, `motion_list_links`
      confirmed or corrected against live DOM
- [ ] `case_search_input`, `case_search_submit` confirmed or corrected
- [ ] `caption`, `document_link`, `result_link` discovered and written into config
- [ ] One real docket searched end-to-end (Stage 4) with a Hit-List produced (Stage 5)
- [ ] `docs/PROJECT_STATUS.md` updated with the recon date and results
- [ ] Any `TODO(verify):` markers covering these selectors updated/removed per the
      confirmed recon data

Only after every box is checked may the project state "live-site selectors verified
on YYYY-MM-DD." Any box unchecked = not verified.
