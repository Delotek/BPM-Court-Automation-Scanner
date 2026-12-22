"""Recon helper: confirm uniqueness of candidate selectors on live pages."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = browser.contexts[0]
    doc_page = next(pg for pg in ctx.pages if "DocumentList" in pg.url)
    res_page = next((pg for pg in ctx.pages if "CaseSearchResults" in pg.url), None)

    checks = doc_page.evaluate(
        """() => ({
        captionText_count: document.querySelectorAll('span.captionText').length,
        caption_text: (document.querySelector('span.captionText')||{}).textContent || null,
        parent_html: (() => { const e = document.querySelector('span.captionText'); return e ? e.parentElement.outerHTML.slice(0, 300) : null; })(),
        doc_table_count: document.querySelectorAll('table[summary="all documents for case"]').length,
        doc_links: document.querySelectorAll('table[summary="all documents for case"] a[href^="ViewDocument?docIndex="]').length,
        doc_rows: document.querySelectorAll('table[summary="all documents for case"] tbody tr').length,
      })"""
    )
    print("DocumentList:", checks)

    if res_page:
        res = res_page.evaluate(
            """() => ({
        res_table_count: document.querySelectorAll('table[summary="all the cases found for the selected criteria"]').length,
        res_links: [...document.querySelectorAll('table[summary="all the cases found for the selected criteria"] tbody td a')].map(a => ({text: a.textContent.trim(), href: a.getAttribute('href')})),
      })"""
        )
        print("CaseSearchResults:", res)
