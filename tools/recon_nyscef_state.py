"""Recon helper: report the current NYSCEF page state over CDP."""
import time

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    page = next(pg for pg in browser.contexts[0].pages if "nyscef" in pg.url)
    print("TITLE:", page.title())
    print("URL:", page.url)
    html_snippet = page.content()
    print("LEN:", len(html_snippet))
    low = html_snippet.lower()
    for marker in ("captcha", "case search", "case details", "no cases were found", "search results", "index"):
        print(f"contains '{marker}':", marker in low)
    print("---- first 1500 chars of visible text ----")
    print(page.evaluate("() => document.body ? document.body.innerText.slice(0, 1500) : '(no body)'"))
