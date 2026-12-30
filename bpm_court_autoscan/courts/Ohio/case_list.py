from __future__ import annotations
from typing import Any, Callable
from pathlib import Path
import re
import time

from bpm_court_autoscan.browser_session import CDPBrowserSession
from bpm_court_autoscan import default_output_dir

OHIO_ROD_URL = "https://www.supremecourt.ohio.gov/rod/docs/?source=2"


# Verified selectors from live DOM inspection
SELECTORS = {
    "source": "select[id='MainContent_ddlCourt']",
    "year_from": "select[id='MainContent_ddlDecidedYearMin']",
    "year_to": "select[id='MainContent_ddlDecidedYearMax']",
    "county": "select[id='MainContent_ddlCounty']",
    "rows": "select[id='MainContent_ddlRowsPerPage']",
    "table": "table[id='MainContent_gvResults']",
}


def _read_options(page, selector: str) -> list[dict[str, str]]:
    # Read each <option> inside the <select> individually so labels/values
    # are never concatenated into a single entry.
    return page.eval_on_selector_all(
        f"{selector} option",
        "els => els.map(e => ({value: e.value, label: e.textContent.trim()}))",
    )


def _extract_total_count(page) -> int | None:
    """Best-effort parse of total matching rows displayed on the results page."""
    try:
        body_text = page.locator("body").inner_text(timeout=3000)
        for pattern in (
            r"This search returned\s+([\d,]+)\s+rows?",
            r"\d[\d,]*\s*(?:-|to|–)\s*\d[\d,]*\s+of\s+([\d,]+)",
            r"of\s+([\d,]+)\s+(?:results|records|cases|items|documents|opinions)",
            r"([\d,]+)\s+(?:results|records|cases|documents|opinions)\s+found",
            r"total\s*(?:results|records|cases)?\s*[:\-]\s*([\d,]+)",
        ):
            m = re.search(pattern, body_text, re.IGNORECASE)
            if m:
                return int(m.group(1).replace(",", ""))
    except Exception:
        pass
    return None


_ROWS_JS = """trs => {
    const allRows = Array.from(trs);
    const startIdx = (allRows.length > 0 && allRows[0].querySelector('td[colspan="8"]')) ? 1 : 0;
    return allRows.slice(startIdx).map(tr => {
        const tds = Array.from(tr.querySelectorAll('td'));
        if (!tds.length) return null;
        return tds.map(td => td.textContent.trim());
    }).filter(Boolean);
}"""


def _scrape_rows(page) -> list[list[str]]:
    """Scrape all data rows currently in the results table (order preserved)."""
    return page.eval_on_selector_all(f"{SELECTORS['table']} tr", _ROWS_JS)


def _first_row_signature(page) -> str | None:
    """Text of the first data row — used to detect that a page change landed."""
    try:
        sig = page.eval_on_selector(
            f"{SELECTORS['table']} tr",
            """trs => {
                const allRows = Array.from(trs);
                const startIdx = (allRows.length > 0 && allRows[0].querySelector('td[colspan="8"]')) ? 1 : 0;
                const tr = allRows[startIdx];
                return tr ? tr.textContent.trim() : null;
            }""",
        )
        return sig if isinstance(sig, str) else None
    except Exception:
        return None


def fetch_Ohio_filters(headless: bool = True) -> dict[str, Any]:
    start_time = time.time()

    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=Path(default_output_dir()) / "Ohio_headless",
        headless=headless,
    )
    try:
        context = session.open()
        page = context.pages[0] if context.pages else context.new_page()

        # Block static assets to speed up page load
        def block_static_assets(route):
            if route.request.resource_type in ["image", "media", "font"]:
                route.abort()
            else:
                route.continue_()

        page.route("**/*", block_static_assets)

        page.goto(OHIO_ROD_URL, timeout=30000, wait_until="domcontentloaded")
        page.wait_for_selector(SELECTORS["source"], state="visible", timeout=30000)

        filters = {
            "source": _read_options(page, SELECTORS["source"]),
            "year_from": _read_options(page, SELECTORS["year_from"]),
            "year_to": _read_options(page, SELECTORS["year_to"]),
            "county": _read_options(page, SELECTORS["county"]),
            "rows": _read_options(page, SELECTORS["rows"]),
        }

        session.disconnect()

        elapsed = time.time() - start_time
        print(f"[OHCOA] fetch_Ohio_filters completed in {elapsed:.2f}s")
        print(f"[OHCOA]   Years: {len(filters['year_from'])}, Counties: {len(filters['county'])}")

        return filters
    except Exception as exc:
        raise RuntimeError(
            "Could not reach supremecourt.ohio.gov. Verify VPN connectivity to supremecourt.ohio.gov."
        ) from exc


def fetch_Ohio_cases(
    source: str = "2",
    year_from: str = "",
    year_to: str | None = None,
    county_value: str | None = None,
    decided_date: str | None = None,
    headless: bool = True,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    should_stop=None,
) -> list[dict[str, str]]:
    start_time = time.time()
    results: list[dict[str, str]] = []
    total_count: int | None = None

    # Dedupe guard: keyed by (opinion_url or case_no, posted_date, case_caption).
    seen: set[tuple[str, str, str]] = set()

    def _add_row(r: list[str]) -> None:
        if len(r) < 4:
            return
        row_dict = {
            "case_caption": r[0] if len(r) > 0 else "",
            "case_no": r[1] if len(r) > 1 else "",
            "summary": r[2] if len(r) > 2 else "",
            "judge": r[3] if len(r) > 3 else "",
            "county": r[4] if len(r) > 4 else "",
            "posted_date": r[5] if len(r) > 5 else "",
            "opinion_url": "",
        }
        key = (
            row_dict["opinion_url"] or row_dict["case_no"],
            row_dict["posted_date"],
            row_dict["case_caption"],
        )
        if key in seen:
            return  # duplicate row (e.g. re-scraped page) — keep source order
        seen.add(key)
        results.append(row_dict)

    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=Path(default_output_dir()) / "Ohio_headless",
        headless=headless,
    )
    try:
        context = session.open()
        page = context.pages[0] if context.pages else context.new_page()

        # Block static assets to speed up page load
        def block_static_assets(route):
            if route.request.resource_type in ["image", "media", "font"]:
                route.abort()
            else:
                route.continue_()

        page.route("**/*", block_static_assets)

        page.goto(
            f"https://www.supremecourt.ohio.gov/rod/docs/?source={source}",
            timeout=30000,
            wait_until="domcontentloaded",
        )
        page.wait_for_selector(SELECTORS["source"], state="visible", timeout=30000)

        # Select the requested Source (defaults to Second District, value "2").
        try:
            page.select_option(SELECTORS["source"], value=source)
        except Exception:
            pass  # URL param already set it; option may not exist

        # Set year filters
        page.select_option(SELECTORS["year_from"], value=year_from)
        page.select_option(SELECTORS["year_to"], value=year_to)

        # Set county filter if provided (skip if "0" which means "All counties").
        restrict_site = bool(county_value and county_value != "0")
        if restrict_site:
            page.select_option(SELECTORS["county"], value=county_value)

        # Set rows per page to largest (200)
        page.select_option(SELECTORS["rows"], value="200")

        # Submit the search
        submit_button = page.locator(
            "input[type='submit'], button[type='submit'], button:has-text('Submit')"
        ).first
        if submit_button.count() > 0:
            submit_button.click()
            page.wait_for_load_state("domcontentloaded")

        # Wait for table to be visible
        page.wait_for_selector(SELECTORS["table"], state="visible", timeout=30000)

        # Parse total count if displayed on the page
        total_count = _extract_total_count(page)
        print(f"[OHCOA]   Detected total_count={total_count}")

        # Extract data rows (skip first row which is pagination controls)
        for r in _scrape_rows(page):
            _add_row(r)

        # Emit progress after first page
        if on_progress is not None:
            on_progress({"retrieved": len(results), "total": total_count})

        # Handle pagination: look for page number links in the first row
        current_page = 1
        max_pages = 1

        try:
            pagination_links = page.locator(
                f"{SELECTORS['table']} tr:first-child a"
            ).all_text_contents()
            page_numbers = [int(text) for text in pagination_links if text.isdigit()]
            if page_numbers:
                max_pages = max(page_numbers)
        except Exception:
            pass

        # Navigate through pages. Stop as soon as:
        #   - the site-reported total has been reached, OR
        #   - a page yields 0 new unique rows, OR
        #   - there is no next page.
        while current_page < max_pages:
            if should_stop is not None and should_stop():
                break
            if total_count is not None and len(results) >= total_count:
                break
            next_page = current_page + 1

            try:
                next_link = page.locator(
                    f"{SELECTORS['table']} tr:first-child a:text-is('{next_page}')"
                ).first

                if next_link.count() == 0:
                    break

                before_sig = _first_row_signature(page)
                next_link.click()
                page.wait_for_load_state("domcontentloaded")

                # Wait until the first data row actually changes (poll up to
                # 30s) instead of scraping a possibly stale table.
                deadline = time.time() + 30
                while time.time() < deadline:
                    if _first_row_signature(page) != before_sig:
                        break
                    page.wait_for_timeout(250)

                new_before = len(results)
                for r in _scrape_rows(page):
                    _add_row(r)

                if len(results) == new_before:
                    break  # page yielded 0 new unique rows

                # Emit progress after each page
                if on_progress is not None:
                    on_progress({"retrieved": len(results), "total": total_count})

                current_page = next_page

            except Exception:
                break

        # Final progress update (always fires, reaches 0 remaining)
        if on_progress is not None:
            on_progress({"retrieved": len(results), "total": len(results)})

        session.disconnect()

        elapsed = time.time() - start_time
        print(f"[OHCOA] fetch_Ohio_cases completed in {elapsed:.2f}s")
        print(f"[OHCOA]   Total cases: {len(results)}")

        return results

    except Exception as exc:
        raise RuntimeError(
            "Could not reach supremecourt.ohio.gov. Verify VPN connectivity to supremecourt.ohio.gov."
        ) from exc