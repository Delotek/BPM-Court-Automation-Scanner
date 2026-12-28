from __future__ import annotations

from typing import Any

OHIO_ROD_URL = "https://www.supremecourt.ohio.gov/rod/docs/?source=2"

FILTER_SELECTORS = {
    "year_from": "select[name*='yearFrom'], select[id*='yearFrom'], select[name*='fromYear']",
    "year_to": "select[name*='yearTo'], select[id*='yearTo'], select[name*='toYear']",
    "county": "select[name*='county'], select[id*='county']",
    "rows": "select[name*='rows'], select[id*='rows'], select[name*='perPage']",
}


def _playwright():
    from playwright.sync_api import sync_playwright

    return sync_playwright()


def _read_options(page, selector: str) -> list[dict[str, str]]:
    return page.eval_on_selector_all(
        selector,
        "els => els.map(e => ({value: e.value, label: e.textContent.trim()}))",
    )


def fetch_oh_2nd_filters(headless: bool = True) -> dict[str, Any]:
    try:
        with _playwright() as p:
            browser = p.chromium.launch(headless=headless)
            page = browser.new_page()
            page.goto(OHIO_ROD_URL, timeout=30000)
            page.wait_for_load_state("domcontentloaded")
            source_text = ""
            try:
                source_text = page.locator("select[name*='source'], select[id*='source']").first.inner_text()
            except Exception:
                pass
            filters = {
                "source_text": source_text,
                "year_from": _read_options(page, "select[name*='yearFrom'], select[id*='yearFrom'], select[name*='fromYear'], select[name*='year_from']"),
                "year_to": _read_options(page, "select[name*='yearTo'], select[id*='yearTo'], select[name*='toYear'], select[name*='year_to']"),
                "county": _read_options(page, "select[name*='county'], select[id*='county']"),
                "rows": _read_options(page, "select[name*='rows'], select[id*='rows'], select[name*='perPage'], select[name*='per_page']"),
            }
            browser.close()
            return filters
    except Exception as exc:
        raise RuntimeError(
            "Could not reach supremecourt.ohio.gov. Verify VPN connectivity to supremecourt.ohio.gov."
        ) from exc


def fetch_oh_2nd_cases(
    year_from: str,
    year_to: str,
    county_value: str | None = None,
    decided_date: str | None = None,
    headless: bool = True,
) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    try:
        with _playwright() as p:
            browser = p.chromium.launch(headless=headless)
            page = browser.new_page()
            page.goto(OHIO_ROD_URL, timeout=30000)
            page.wait_for_load_state("domcontentloaded")

            # best-effort selects
            try:
                page.select_option("select[name*='yearFrom'], select[id*='yearFrom'], select[name*='fromYear']", value=year_from)
            except Exception:
                pass
            try:
                page.select_option("select[name*='yearTo'], select[id*='yearTo'], select[name*='toYear']", value=year_to)
            except Exception:
                pass
            if county_value:
                try:
                    page.select_option("select[name*='county'], select[id*='county']", value=county_value)
                except Exception:
                    pass
            if decided_date:
                try:
                    page.fill("input[name*='decided'], input[id*='decided']", decided_date)
                except Exception:
                    pass

            # rows per page largest
            try:
                rows_sel = "select[name*='rows'], select[id*='rows'], select[name*='perPage'], select[name*='per_page']"
                opts = _read_options(page, rows_sel)
                if opts:
                    largest = max(opts, key=lambda o: int(o["value"]) if o["value"].isdigit() else 0)
                    page.select_option(rows_sel, value=largest["value"])
            except Exception:
                pass

            # submit
            try:
                page.click("input[type='submit'], button[type='submit'], button:has-text('Search')")
            except Exception:
                pass
            page.wait_for_load_state("domcontentloaded")

            visited = set()
            while True:
                url = page.url
                if url in visited:
                    break
                visited.add(url)
                rows = page.eval_on_selector_all(
                    "table tr",
                    """trs => trs.map(tr => {
                        const tds = Array.from(tr.querySelectorAll('td'));
                        if (!tds.length) return null;
                        return tds.map(td => td.textContent.trim());
                    }).filter(Boolean)""",
                )
                for r in rows:
                    if len(r) < 4:
                        continue
                    results.append({
                        "case_caption": r[0] if len(r) > 0 else "",
                        "case_no": r[1] if len(r) > 1 else "",
                        "county": r[2] if len(r) > 2 else "",
                        "decided": r[3] if len(r) > 3 else "",
                        "posted": r[4] if len(r) > 4 else "",
                        "webcite": r[5] if len(r) > 5 else "",
                        "opinion_url": "",
                    })
                # next page
                try:
                    nxt = page.locator("a:has-text('Next'), a[rel='next']").first
                    if nxt.count() == 0:
                        break
                    nxt.click()
                    page.wait_for_load_state("domcontentloaded")
                except Exception:
                    break
            browser.close()
            return results
    except Exception as exc:
        raise RuntimeError(
            "Could not reach supremecourt.ohio.gov. Verify VPN connectivity to supremecourt.ohio.gov."
        ) from exc