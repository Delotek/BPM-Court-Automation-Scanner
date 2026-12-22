"""Recon helper: find the case caption element on the DocumentList page."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    page = next(pg for pg in browser.contexts[0].pages if "nyscef" in pg.url)
    dump = page.evaluate(
        """() => {
        const wanted = '1900 CAPITAL TRUST';
        const hits = [];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT);
        let node;
        while ((node = walker.nextNode())) {
            const own = [...node.childNodes].filter(n => n.nodeType === 3)
                .map(n => n.textContent).join(' ').trim();
            if (own.toUpperCase().includes(wanted)) {
                hits.push({
                    tag: node.tagName, id: node.id || null,
                    cls: (typeof node.className === 'string' ? node.className : null),
                    text: own.slice(0, 150)
                });
            }
        }
        return hits;
    }"""
    )
    for h in dump:
        print(h)
    print("== elements with id containing 'case' ==")
    ids = page.evaluate(
        """() => [...document.querySelectorAll('[id]')].map(e => e.tagName + '#' + e.id).filter(s => s.toLowerCase().includes('case'))"""
    )
    print(ids)
