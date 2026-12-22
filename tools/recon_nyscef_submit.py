"""Recon helper: submit a docket search on the CDP-connected Chrome session.

Usage: python tools/recon_nyscef_submit.py <docket>
Reads the page state; does NOT modify config or app code.
"""
import sys
import time

from playwright.sync_api import sync_playwright


def main() -> int:
    docket = sys.argv[1] if len(sys.argv) > 1 else "2026-06952"
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0]
        page = next(
            (pg for pg in ctx.pages if "nyscef" in pg.url), ctx.pages[0]
        )
        print("PAGE:", page.url, "|", page.title())

        if page.title().strip().lower() == "captcha":
            print("CAPTCHA_INTERSTITIAL: please solve it in the Chrome window")
            for _ in range(240):
                time.sleep(1)
                if page.title().strip().lower() != "captcha":
                    break
            else:
                print("TIMED_OUT_WAITING")
                return 2
            print("CAPTCHA_CLEARED. URL now:", page.url)

        box = page.locator("#txtCaseIdentifierNumber")
        box.wait_for(state="visible", timeout=15000)
        box.fill(docket)
        btn = page.locator(
            "button[name='btnSubmit'][aria-label='Search by case number search']"
        )
        btn.click()
        print("SUBMITTED:", docket)
        page.wait_for_load_state("domcontentloaded", timeout=30000)
        time.sleep(3)
        print("AFTER_TITLE:", page.title())
        print("AFTER_URL:", page.url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
