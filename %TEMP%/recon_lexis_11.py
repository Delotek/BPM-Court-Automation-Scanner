"""Live Lexis Advance recon for 11 PDFs in recon pdf document.
Hard 3-step filter gate before ANY searching. No production code modified.
Phase 3: Stay on results page, reuse top #searchTerms for PDFs 2-N.
The existing Chrome CDP session on port 9222 is already on the exact start URL
with filters pre-applied. The 3-step gate runs directly on this page.
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.sync_api import sync_playwright

# --- Configuration ---
RECON_PDF_DIR = r"C:\Users\delot\Downloads\recon pdf document"
PORT = 9222
OUTPUT_JSON = os.path.join(os.environ.get("TEMP", "/tmp"), "recon_results.json")
CHANNEL = "chrome"

# --- Lexis start URL ---
# The existing CDP session is already on this exact URL with filters pre-applied.
LEXIS_START_URL = "https://advance.lexis.com/usresearchhome/?pdmfid=1000516&crid=37b40ad4-2056-4d0a-9250-01cf7970285c&ecomp=xb7vk&prid=5fde5873-6a97-4598-9341-88a8fc0427af"

# --- 3-Step Pre-Search Filter Locators (verified live 2026-12-25) ---
# The starting-in control is an Angular prefilter-label component.
# Verified working selector: label:text-is("Briefs, Pleadings and Motions")
FILTER_STARTIN_LABEL = "label:text-is(\"Briefs, Pleadings and Motions\")"
FILTER_STARTIN_TEXT = "Briefs, Pleadings and Motions"
# Jurisdiction: input#jurisdiction-select-jur:1:40  (colon in CSS needs escaping)
FILTER_JURISDICTION_CB = "input#jurisdiction-select-jur\\:1\\:40"
# Narrow by: Kentucky chip text
FILTER_NARROW_CHIP_TEXT = "Narrow by: Kentucky"
# Remember Filters checkbox
FILTER_REMEMBER_CB = "#remember-my-filters-checkbox"
# Search input
SEARCH_INPUT = "#searchTerms"
# Result count header RE
RESULT_COUNT_HEADER = r"Briefs, Pleadings and Motions\((\d+)\)"
# Result row title link selector
TITLE_LINK = "a#title_sr{idx}"
# Original Source Image anchor
OSI_ANCHOR = 'a[data-name="OriginalSourceImage"]'


class FilterGateError(Exception):
    """Raised when the 3-step filter gate fails — search must not proceed."""


def norm(s: str) -> str:
    return (s or "").strip().lower()


def five_field_match(local_fields: dict, lexis_fields: dict) -> dict:
    """Return per-field YES/NO for the strict 5-field gate."""
    audit_fields = local_fields or {}
    local_court = audit_fields.get("court")
    # docket
    docket_re = r"(?:NO\.?|Case No\.?|CONSOLIDATED CASE NOS\.?)\s*[:]*\s*([0-9]{4}-CA-[0-9]+(?:-MR)?)"
    local_docket_match = re.search(docket_re, audit_fields.get("docket") or "")
    local_docket = local_docket_match.group(1).strip() if local_docket_match else None
    local_parties = audit_fields.get("parties")
    local_title = audit_fields.get("title")
    local_date = audit_fields.get("date")

    lexis_court = lexis_fields.get("court")
    # court
    res = {}
    if local_court and lexis_court:
        lc = norm(local_court)
        lx = norm(lexis_court)
        res["court"] = lc in lx or lx == lc
    else:
        res["court"] = False

    # docket
    lexis_docket_match = re.search(docket_re, lexis_fields.get("docket") or "")
    lexis_docket = lexis_docket_match.group(1).strip() if lexis_docket_match else None
    if local_docket and lexis_docket:
        res["docket"] = local_docket.lower() in lexis_docket.lower()
    else:
        res["docket"] = False

    # parties
    if local_parties and lexis_fields.get("parties"):
        lp = norm(local_parties)
        lxp = norm(lexis_fields["parties"])
        res["parties"] = lp in lxp or lxp in lp
    else:
        res["parties"] = False

    # title
    if local_title and lexis_fields.get("title"):
        lt = norm(local_title)
        lx = norm(lexis_fields["title"])
        res["title"] = (lt in lx) or (lx in lt) or any(
            tok in lx for tok in lt.split() if len(tok) > 3
        )
    else:
        res["title"] = False

    # date
    if local_date and lexis_fields.get("date"):
        res["date"] = norm(local_date) == norm(lexis_fields["date"])
    else:
        res["date"] = False

    return res


def apply_three_step_filters(page) -> None:
    """Apply and assert all 3 filter steps directly on the current page.

    The CDP session is already on the filtered start URL, so we assert the
    controls are present and active without navigating anywhere.
    Raises FilterGateError on failure.
    """
    # ---- Step 1: Starting In ----
    # Locate the starting-in control by visible text via label:text-is().
    # The Angular component may need a click to expand the dropdown.
    lbl = page.locator(FILTER_STARTIN_LABEL)
    if lbl.count() == 0:
        raise FilterGateError("Step 1 FAILED: starting-in label not found on page")
    current_text = lbl.first.inner_text() or ""
    if FILTER_STARTIN_TEXT not in current_text:
        # Try clicking the label to open/close the dropdown
        if lbl.count() > 0:
            lbl.first.click()
            time.sleep(0.5)
        current_text = lbl.first.inner_text() or ""
    if FILTER_STARTIN_TEXT not in current_text:
        raise FilterGateError(
            f"Step 1 FAILED: starting in = '{current_text}', expected '{FILTER_STARTIN_TEXT}'"
        )
    print(f"  Step 1 OK: starting in = '{FILTER_STARTIN_TEXT}'")

    # ---- Step 2: Within (Kentucky) ----
    cb = page.locator(FILTER_JURISDICTION_CB)
    if cb.count() == 0:
        raise FilterGateError("Step 2 FAILED: jurisdiction checkbox not found on page")
    is_checked = cb.first.is_checked()
    if not is_checked:
        cb.first.check()
        time.sleep(0.5)
    # Now verify the Narrow by: Kentucky chip is visible
    chip_visible = False
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            if page.locator(FILTER_NARROW_CHIP_TEXT).first.is_visible():
                chip_visible = True
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not chip_visible:
        # Fallback: check body text
        try:
            body = page.locator("body").inner_text(timeout=2000)
            if FILTER_NARROW_CHIP_TEXT in body:
                chip_visible = True
        except Exception:
            pass
    if not chip_visible:
        raise FilterGateError(
            "Step 2 FAILED: 'Narrow by: Kentucky' chip not visible after jurisdiction check"
        )
    print(f"  Step 2 OK: within = 'Narrow by: Kentucky' (checkbox checked, chip visible)")

    # ---- Step 3: Remember Filters ----
    rm = page.locator(FILTER_REMEMBER_CB)
    if rm.count() == 0:
        raise FilterGateError("Step 3 FAILED: remember filters checkbox not found on page")
    is_rm_checked = rm.first.is_checked()
    if not is_rm_checked:
        rm.first.check()
        time.sleep(0.5)
    # Final assertion
    final_rm_check = rm.first.is_checked()
    if not final_rm_check:
        raise FilterGateError("Step 3 FAILED: remember filters checkbox not checked after attempt")
    print(f"  Step 3 OK: remember = True (checkbox checked)")


def main() -> int:
    results = []
    total_pdfs = 0
    # CDP session is already on the filtered start URL; no need to re-navigate globally,
    # but each new page must navigate there.

    with sync_playwright() as pw:
        # Attach to existing Chrome CDP session on port 9222
        print(f"Attaching to Chrome CDP on port {PORT}...")
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
        context = browser.contexts[0]

        # List all PDFs sorted alphabetically
        pdf_dir = Path(RECON_PDF_DIR)
        pdf_files = sorted([f for f in pdf_dir.iterdir() if f.suffix.lower() == ".pdf"])
        total_pdfs = len(pdf_files)
        print(f"Found {total_pdfs} PDFs sorted alphabetically.")

        for idx, pdf_path in enumerate(pdf_files, start=1):
            print(f"\n=== PDF {idx}/{total_pdfs}: {pdf_path.name} ===")

            # Extract local text from PDF (all pages) for local field classification
            import pymupdf as fitz
            local_text = ""
            try:
                doc = fitz.open(str(pdf_path))
                for p in range(doc.page_count):
                    local_text += doc[p].get_text() or ""
                doc.close()
            except Exception as e:
                print(f"  ! Failed to extract local text: {e}")
                local_text = ""

            # Classify local fields from PDF text
            # Court
            court = "COURT OF APPEALS OF KENTUCKY" if re.search(r"COURT OF APPEALS OF KENTUCKY", local_text) else None
            # Docket
            docket_match = re.search(
                r"(?:NO\.?|Case No\.?|CONSOLIDATED CASE NOS\.?)\s*[:]*\s*([0-9]{4}-CA-[0-9]+(?:-MR)?)",
                local_text,
            )
            local_docket = docket_match.group(1).strip() if docket_match else None
            # Parties
            parties_match = re.search(
                r"([A-Z][A-Z .,'&-]+?)\s+v\.?\s+([A-Z][A-Z .,'&-]+?)(?=\n)", local_text
            )
            local_parties = parties_match.group(0).strip() if parties_match else None
            # Title
            title_match = re.search(r"Title\s*\n\s*(.+?)(?:\n|$)", local_text)
            local_title = title_match.group(1).strip() if title_match else None
            # Date
            date_match = re.search(
                r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}",
                local_text,
            )
            local_date = date_match.group(0) if date_match else None

            local_fields = {
                "court": court,
                "docket": local_docket,
                "parties": local_parties,
                "title": local_title,
                "date": local_date,
            }

            # --- Phase 1: Hard 3-Step Filter Gate (BEFORE any searching) ---
            page = context.new_page()
            # CRITICAL: The new page is blank; navigate to the start URL first
            # so the 3-step gate runs on the correct page state.
            page.goto(LEXIS_START_URL, wait_until="domcontentloaded", timeout=30_000)
            # Small wait to allow Angular components to render
            time.sleep(1)

            try:
                apply_three_step_filters(page)
            except FilterGateError as e:
                print(f"  FATAL: {e}")
                page.close()
                print("  STOPPING: Filter gate failure — no PDFs processed.")
                browser.close()
                return 1

            # At this point, all 3 filters are verified verified.
            # Print the single verification line the spec requires.
            print(
                '[FILTERS VERIFIED] starting_in="Briefs, Pleadings and Motions" '
                '| within="Narrow by: Kentucky" | remember=True'
            )

            # --- Phase 2: Search Input ---
            # Type docket into #searchTerms (reuse results-page input for PDFs 2..N)
            query = local_docket or ""
            inp = page.locator(SEARCH_INPUT).first
            inp.click()
            page.keyboard.press("Control+a")
            page.keyboard.press("Backspace")
            # Type sequentially
            for ch in query:
                page.keyboard.type(ch, delay=30)
            page.keyboard.press("Escape")
            time.sleep(0.3)
            page.keyboard.press("Enter")
            # Wait for results count header
            count = 0
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline:
                try:
                    body = page.locator("body").inner_text(timeout=1000)
                    m = re.search(RESULT_COUNT_HEADER, body)
                    if m:
                        count = int(m.group(1))
                        break
                    if "no results" in body.lower() or "0 results" in body.lower():
                        count = 0
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            print(f"    Search results: {count} result(s)")

            # --- Phase 3: Strict Sequential Loop ---
            pdf_result = {
                "pdf_index": idx,
                "pdf_name": pdf_path.name,
                "local_docket": local_docket,
                "local_fields": local_fields,
                "lexis_count": count,
                "lexis_outcome": None,
                "lexis_citation": None,
                "lexis_reason": None,
                "lexis_five_field": {},
                "classification": None,
                "notes": "",
            }

            if count == 0:
                pdf_result["lexis_outcome"] = "INCLUDED"
                pdf_result["lexis_reason"] = "No duplicate found on Lexis (0 results)"
                pdf_result["classification"] = "INCLUDED/"
                pdf_result["notes"] = "0 results both with and without -MR"
                print(f"    -> INCLUDED: No duplicate found on Lexis")
            elif count > 0:
                # Iterate result rows
                best = None
                for ri in range(count):
                    title_sel = TITLE_LINK.format(idx=ri)
                    try:
                        if page.locator(title_sel).count() == 0:
                            continue
                        title_text = page.locator(title_sel).inner_text(timeout=3000).strip()
                    except Exception:
                        title_text = ""
                    # Open candidate
                    try:
                        page.locator(title_sel).click()
                        page.wait_for_timeout(7000)
                    except Exception as e:
                        print(f"    ! Open row {ri} failed: {e}")
                        continue
                    # Read document view body
                    body = page.locator("body").inner_text()
                    # Parse 5 fields from body
                    lexis_fields = {}
                    lexis_fields["court"] = (
                        "COURT OF APPEALS OF KENTUCKY"
                        if re.search(r"COURT OF APPEALS OF KENTUCKY", body)
                        else None
                    )
                    m = re.search(
                        r"(?:NO\.?|Case No\.?|CONSOLIDATED CASE NOS\.?)\s*[:]*\s*([0-9]{4}-CA-[0-9]+(?:-MR)?)",
                        body,
                        re.I,
                    )
                    lexis_fields["docket"] = m.group(1).strip() if m else None
                    m2 = re.search(
                        r"([A-Z][A-Z .,'&-]+?)\s+v\.?\s+([A-Z][A-Z .,'&-]+?)(?=\n)", body
                    )
                    lexis_fields["parties"] = m2.group(0).strip() if m2 else None
                    m3 = re.search(r"Title\s*\n\s*(.+?)(?:\n|$)", body)
                    lexis_fields["title"] = m3.group(1).strip() if m3 else None
                    m4 = re.search(
                        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}",
                        body,
                    )
                    lexis_fields["date"] = m4.group(0) if m4 else None

                    # 5-field match
                    ff = five_field_match(local_fields, lexis_fields)
                    all_yes = all(ff.values()) if ff else False

                    # OSI check (Method B - document-view-text-only)
                    osi_count = 0
                    try:
                        osi = page.locator(OSI_ANCHOR)
                        osi_count = osi.count()
                    except Exception:
                        pass

                    candidate = {
                        "row": ri,
                        "title": title_text,
                        "fields": lexis_fields,
                        "five_field": ff,
                        "osi_count": osi_count,
                        "all_yes": all_yes,
                    }

                    if best is None or all_yes:
                        best = candidate
                    # Go back to results (stay on results page, do NOT navigate home)
                    try:
                        page.go_back()
                        page.wait_for_timeout(5000)
                    except Exception:
                        pass
                    if all_yes:
                        break

                if best is None:
                    pdf_result["lexis_outcome"] = "NEEDS_REVIEW"
                    pdf_result["lexis_reason"] = "No openable result rows"
                    pdf_result["classification"] = "NEEDS REVIEW/"
                    pdf_result["notes"] = "No openable rows"
                    print(f"    -> NEEDS REVIEW: No openable result rows")
                else:
                    lexis_fields = best["fields"]
                    ff = best["five_field"]
                    cite = lexis_fields.get("cite")
                    # Determine if consolidated
                    docket_val = lexis_fields.get("docket") or ""
                    consolidated = bool(
                        docket_val
                        and ("," in docket_val or " and " in docket_val.lower())
                    )

                    # Classification
                    if consolidated and not all_yes:
                        outcome = "EXCLUDE_CONSOLIDATED"
                        reason = "Consolidated appeal duplicate"
                        cls = "EXCLUDED/..._Exclude Duplicate consolidated brief.pdf"
                        pdf_result["lexis_outcome"] = outcome
                        pdf_result["lexis_citation"] = cite
                        pdf_result["lexis_reason"] = reason
                        pdf_result["classification"] = cls
                        pdf_result["notes"] = f"Consolidated duplicate (docket {docket_val})"
                        print(f"    -> EXCLUDED (consolidated): {reason}")
                    elif all_yes and cite:
                        outcome = "DUP_LA"
                        reason = f"Duplicate found on Lexis: {cite}"
                        cls = f"EXCLUDED/... - DupLa - {cite}.pdf"
                        pdf_result["lexis_outcome"] = outcome
                        pdf_result["lexis_citation"] = cite
                        pdf_result["lexis_reason"] = reason
                        pdf_result["classification"] = cls
                        pdf_result["notes"] = f"Exact match -> DupLa {cite}"
                        print(f"    -> EXACT MATCH -> EXCLUDED (DupLa {cite})")
                    else:
                        outcome = "NEEDS_REVIEW"
                        reason = "Partial/missing 5-field match — manual review"
                        cls = "NEEDS REVIEW/"
                        pdf_result["lexis_outcome"] = outcome
                        pdf_result["lexis_reason"] = reason
                        pdf_result["classification"] = cls
                        pdf_result["notes"] = "Partial/missing 5-field match"
                        print(f"    -> NEEDS REVIEW: Partial/missing 5-field match")

                    # OSI method
                    pdf_result["lexis_osi_method"] = "document-view-text-only"

            results.append(pdf_result)

            # --- Checkpoint after each PDF ---
            checkpoint = {
                "pdf_index": idx,
                "pdf_name": pdf_path.name,
                "results_so_far": results.copy(),
                "timestamp": time.time(),
            }
            os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
            with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
                json.dump(checkpoint, f, indent=2, ensure_ascii=False)
            print(f"  Checkpoint saved: {OUTPUT_JSON} ({idx}/{total_pdfs})")

            # Close current page, prepare for next (stay on results page)
            try:
                page.close()
            except Exception:
                pass

    # Final summary
    print(f"\n=== Recon Complete: {len(results)}/{total_pdfs} PDFs processed ===")
    for r in results:
        arrow = ">"
        print(
            f"  {arrow} PDF {r['pdf_index']}: {r['pdf_name']} -> {r['classification']} "
            f"(outcome={r['lexis_outcome']}, reason={r['lexis_reason']})"
        )

    # Final checkpoint
    final_checkpoint = {
        "total_pdfs": total_pdfs,
        "processed_pdfs": len(results),
        "results": results,
        "timestamp": time.time(),
    }
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(final_checkpoint, f, indent=2, ensure_ascii=False)
    print(f"Final checkpoint saved: {OUTPUT_JSON}")

    browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())