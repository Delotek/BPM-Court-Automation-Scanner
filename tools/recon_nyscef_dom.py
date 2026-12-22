"""Recon helper: dump candidate link structure for selector verification."""
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    page = next(pg for pg in browser.contexts[0].pages if "nyscef" in pg.url)
    print("TITLE:", page.title())
    print("URL:", page.url)
    info = page.evaluate(
        """() => {
        const out = {links: [], tables: 0, mainTables: []};
        document.querySelectorAll('a').forEach(a => {
            out.links.push({
                text: (a.innerText || '').trim().slice(0, 80),
                href: a.href,
                id: a.id || null,
                cls: a.className || null,
                name: a.getAttribute('name'),
                title: a.getAttribute('title'),
            });
        });
        document.querySelectorAll('table').forEach((t, i) => {
            const rows = t.rows.length;
            if (rows > 0 && t.innerText.includes('2026-06952')) {
                out.mainTables.push({index: i, rows, html: t.outerHTML.slice(0, 4000)});
            }
        });
        return out;
    }"""
    )
    print("== LINKS (nyscef/doclinks/case) ==")
    for l in info["links"]:
        if any(k in (l["href"] or "").lower() for k in ("case", "doclink", "displaydocument")) or l["id"] or "Case #" in (l["text"] or ""):
            print(l)
    print("== TABLE CONTAINING DOCKET ==")
    for t in info["mainTables"]:
        print(t["html"])
