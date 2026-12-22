"""Recon helper: open the case DocumentList page and dump its DOM structure."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    page = next(pg for pg in browser.contexts[0].pages if "nyscef" in pg.url)
    link = page.locator("table.NewSearchResults tbody a").first
    print("CLICKING:", link.inner_text())
    with page.expect_navigation(timeout=30000):
        link.click()
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(2000)
    print("TITLE:", page.title())
    print("URL:", page.url)
    dump = page.evaluate(
        """() => {
        const out = {};
        const cap = document.querySelector('caption, .caseCaption, #caseCaption, h2, h3');
        out.captionCandidates = [...document.querySelectorAll('caption, .caseCaption, [id*="aption"], h2, h3')].map(e => ({
            tag: e.tagName, id: e.id || null, cls: e.className || null,
            text: (e.innerText || '').trim().slice(0, 120)
        }));
        const tables = [...document.querySelectorAll('table')];
        out.tables = tables.map((t, i) => ({index: i, rows: t.rows.length,
            summary: t.getAttribute('summary'), cls: t.className || null,
            head: t.rows.length ? [...t.rows[0].cells].map(c => (c.innerText||'').trim().replace(/\\n/g,' ')).slice(0,8) : []}));
        const big = tables.find(t => t.innerText.toLowerCase().includes('brief') || t.innerText.toLowerCase().includes('document'));
        if (big) out.docTableHTML = big.outerHTML.slice(0, 6000);
        return out;
    }"""
    )
    print("== CAPTION CANDIDATES ==")
    for c in dump["captionCandidates"][:10]:
        print(c)
    print("== TABLES ==")
    for t in dump["tables"]:
        print(t)
    print("== DOC TABLE HTML (first 6000) ==")
    print(dump.get("docTableHTML", "(none)"))
