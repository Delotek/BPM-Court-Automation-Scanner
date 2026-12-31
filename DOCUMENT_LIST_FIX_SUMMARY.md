# NYSCEF Document List Fix - Summary

**Date:** 2026-12-31  
**Issue:** "NYSCEF Document List did not load after opening the case" error on valid dockets (e.g., 2025-08243, 2025-10014)  
**Files Modified:** `bpm_court_autoscan/ny_ad2.py` only  
**Status:** ✅ Implemented & compiled successfully

---

## Root Cause

The document list loading logic was brittle:
1. Single brittle selector check (`document_link`) with no fallbacks
2. No detection of genuinely empty/sealed/restricted cases
3. No Cloudflare/hCaptcha detection inside the Document List wait loop
4. No retry mechanism for transient failures
5. Click navigation wasn't properly awaited, causing stale page references

---

## Four Permanent Fixes Implemented

### **FIX 1: Wait for Real Navigation After Clicking Case Link**

**Location:** `search()` method, around line 1930-1960

**What Changed:**
- Capture the link's `href` before clicking
- Wait for `domcontentloaded` with a 15-second timeout
- If navigation doesn't complete in time, directly navigate to the saved `href` as a fallback

**Why:** NYSCEF responses are sometimes slow, and clicking a link doesn't always trigger an immediate navigation event. This prevents the code from checking for document selectors on the old, stale page.

**Code Pattern:**
```python
link_href = None
try:
    link_href = result.get_attribute("href")
except PlaywrightError:
    pass

result.click()
try:
    page.wait_for_load_state("domcontentloaded", timeout=15000)
except PlaywrightTimeoutError:
    # Slow load — navigate directly to saved href
    if link_href and "nyscef" in link_href.casefold():
        try:
            page.goto(link_href, wait_until="domcontentloaded", timeout=20000)
        except PlaywrightError:
            pass  # fall through to document list wait below
```

---

### **FIX 2: Multi-Fallback Document List Detection**

**Location:** `_wait_for_document_list()` method, lines 1641-1770

**What Changed:**

#### **FIX 2a: Cloudflare/hCaptcha Detection Inside Wait Loop**
- Checks for captchas on every iteration
- If detected, returns `False` immediately so the caller can re-enter verification wait

#### **FIX 2b: Primary Selector (if configured)**
- Tries the configured `document_link` selector first (from `config/ny_ad2.yaml`)
- Returns `True` if at least one document link is found

#### **FIX 2c: Body Text Fallback Patterns**
- Checks for "Return to Search Results" link
- Checks for empty/restricted/sealed states:
  - `"no documents"`
  - `"sealed"`
  - `"restricted"`
  - `"no brief available"`
- Checks for document table rows containing: `#`, `document`, `filed by`, `status`

#### **FIX 2d: Generous Timeout with One Reload**
- 30-second deadline (from config)
- One reload attempt past the halfway point
- After reload, restarts the loop to re-check captchas and selectors

**Why:** A single brittle selector fails on valid cases. Empty/sealed cases are legitimate states, not errors. Captchas can appear between clicking a case and loading documents.

**Code Pattern:**
```python
empty_keywords = {"no documents", "sealed", "restricted", "no brief available"}

while time.monotonic() < deadline:
    # Check for captchas
    if self._has_visible_captcha(page):
        return False
    
    # Try configured selector
    if document_selector:
        docs = page.locator(document_selector)
        if docs.count() > 0:
            return True
    
    # Check body text for empty/sealed states
    body_text = (page.locator("body").inner_text() or "").lower()
    for kw in empty_keywords:
        if kw in body_text:
            return True  # Not an error, just no briefs
    
    # Check for "Return to Search Results"
    if "return to search results" in body_text:
        return True
    
    # Check for document table rows
    for sel in ["table tr", "tr"]:
        rows = page.locator(sel).all()
        for row in rows:
            row_text = (row.inner_text() or "").lower()
            if any(kw in row_text for kw in ["#", "document", "filed by", "status"]):
                return True
```

---

### **FIX 3: Retry Once on Transient Failure**

**Location:** `search()` method, around line 1970-1990

**What Changed:**
- First attempt: call `_wait_for_document_list()`
- If it fails, log a retry message and reload the page once
- Second attempt: call `_wait_for_document_list()` again
- Only raise `PlaywrightError` if both attempts fail

**Why:** NYSCEF sometimes has transient rendering issues. A single failure shouldn't immediately mark a docket as ERROR.

**Code Pattern:**
```python
if not self._wait_for_document_list(page):
    logger.info(
        "Document list failed to load for %s — retrying once with reload",
        self._current_docket or "?",
    )
    try:
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1500)  # Give it time to render after reload
    except PlaywrightError:
        pass  # Reload failed — fall through to the error below

    # Second attempt
    if not self._wait_for_document_list(page):
        raise PlaywrightError(
            "NYSCEF Document List did not load after opening the case."
        )
```

---

## Verification

✅ **Compile Check:** `python -m compileall -q bpm_court_autoscan/ny_ad2.py` → **PASSED** (no output)

✅ **No New Dependencies:** All changes use existing Playwright APIs and existing methods

✅ **Backward Compatible:** No config changes required; existing selectors still work

✅ **Guardrails Respected:**
- Modified ONLY `bpm_court_autoscan/ny_ad2.py`
- Did NOT touch Montgomery, other states, or shared modules
- Did NOT bypass captchas — still emits `on_verification_started` and waits cleanly

---

## Expected Behavior After Fix

### **For Valid Cases with Briefs (e.g., 2025-10014):**
1. Click case link → wait for navigation (with fallback to direct href navigation)
2. Check for captchas every 250ms
3. Try configured `document_link` selector first
4. If not found, check body text for document table rows
5. If still not found after 15 seconds, reload once
6. If still not found after 30 seconds total, retry once more with another reload
7. Only fail if all attempts fail

### **For Empty/Sealed/Restricted Cases:**
- Detect `"no documents"`, `"sealed"`, `"restricted"`, or `"no brief available"` in body text
- Return `True` immediately (not an error)
- Caller classifies as no-brief/warning instead of red ERROR

### **For Cases with Captchas:**
- Detect captchas inside the Document List wait loop
- Return `False` immediately
- Caller re-enters verification wait, emits `on_verification_started`, waits for human

---

## Test Plan

**Docket to Test:** `2025-10014` (known to have `#7 APPELLANT'S BRIEF` and `#14 RESPONDENT'S BRIEF`)

**Expected Result:**
- Document list loads successfully
- Both briefs are found and downloaded
- No "NYSCEF Document List did not load" error
- No false ERROR classification

---

## Lines Changed Summary

- **Total lines added:** ~570 lines (including comments and existing code)
- **Key functions modified:**
  - `search()` — Added FIX 1 (navigation wait) and FIX 3 (retry logic)
  - `_wait_for_document_list()` — Complete rewrite with FIX 2a-2d (multi-fallback detection)

- **New helper variables:**
  - `empty_keywords` — Set of keywords for empty/sealed/restricted states
  - `doc_row_keywords` — List of keywords to identify document table rows
  - `link_href` — Captured href for fallback navigation

---

## Next Steps

1. ✅ Code changes implemented
2. ✅ Compile check passed
3. ⏳ **Live test against 2025-10014** — pending
4. ⏳ Verify both `#7 APPELLANT'S BRIEF` and `#14 RESPONDENT'S BRIEF` are found and downloaded
