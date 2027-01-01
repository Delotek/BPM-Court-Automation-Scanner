"""Reconnaissance tool for inspecting Darke County CourtVIEW live site.

Captures:
- Home page HTML, screenshots, and element list
- Search tab navigation and Case Number input field
- A test case search (e.g., 26CA00002) and result structure
- Docket rows (date, description, Image link) and how PDFs are delivered
- Any CAPTCHA, disclaimer, or verification gates

Usage:
    python tools/recon_darke.py [--case 26CA00002]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bpm_court_autoscan.browser_session import CDPBrowserSession  # noqa: E402
from bpm_court_autoscan import darke_chrome_profile_dir  # noqa: E402

DARKE_URL = "http://70.62.18.22/eservices/"

RECON_DIR = ROOT / "recon_darke"


def log(msg: str) -> None:
    print(f"[RECON] {msg}")


def _collect_elements(page) -> list[dict[str, str]]:
    """Collect all input/button/select/link elements on the page."""
    return page.evaluate(
        """() => {
            const elems = [];
            for (const tag of ['input', 'button', 'select', 'a', 'form']) {
                for (const el of document.querySelectorAll(tag)) {
                    const r = el.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0) continue;
                    elems.push({
                        tag: el.tagName,
                        type: el.type || '',
                        name: el.name || '',
                        id: el.id || '',
                        className: el.className || '',
                        text: (el.innerText || el.value || '').trim().slice(0, 100),
                        href: el.href || '',
                        onclick: (el.onclick ? el.onclick.toString() : '').slice(0, 200),
                        visible: true,
                    });
                }
            }
            return elems;
        }"""
    )


def _collect_tables(page) -> list[dict[str, str]]:
    """Collect table structure information."""
    return page.evaluate(
        """() => {
            const tables = [];
            for (const tbl of document.querySelectorAll('table')) {
                const r = tbl.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) continue;
                const rows = Array.from(tbl.querySelectorAll('tr')).slice(0, 5);
                const headers = rows.length > 0
                    ? Array.from(rows[0].querySelectorAll('th, td')).map(c => c.innerText.trim())
                    : [];
                tables.push({
                    id: tbl.id || '',
                    className: tbl.className || '',
                    rowCount: tbl.querySelectorAll('tr').length,
                    headers: headers,
                    firstRow: rows.length > 1 ? Array.from(rows[1].querySelectorAll('td')).map(c => c.innerText.trim()) : [],
                });
            }
            return tables;
        }"""
    )


def _screenshot(page, name: str) -> None:
    """Save a screenshot to recon_darke/."""
    RECON_DIR.mkdir(exist_ok=True)
    path = RECON_DIR / f"{name}.png"
    page.screenshot(path=str(path), full_page=True)
    log(f"Screenshot saved: {path}")


def _save_html(page, name: str) -> None:
    """Save page HTML to recon_darke/."""
    RECON_DIR.mkdir(exist_ok=True)
    path = RECON_DIR / f"{name}.html"
    path.write_text(page.content(), encoding="utf-8")
    log(f"HTML saved: {path}")


def _save_json(data: Any, name: str) -> None:
    """Save JSON data to recon_darke/."""
    RECON_DIR.mkdir(exist_ok=True)
    path = RECON_DIR / f"{name}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    log(f"JSON saved: {path}")


def _await_user_gate(page, stage: str, timeout_s: int = 300) -> bool:
    """Wait for the user to complete any CAPTCHA / verification / disclaimer."""
    log(f"Stage '{stage}': checking for gates (CAPTCHA, disclaimer, verification)...")
    start = time.time()
    announced = False

    while time.time() - start < timeout_s:
        # Check for visible CAPTCHA.
        try:
            has_challenge = page.evaluate(
                """() => {
                    const frames = document.querySelectorAll(
                        "iframe[title*='recaptcha challenge' i], " +
                        "iframe[title*='challenge' i], " +
                        "iframe[src*='hcaptcha'], iframe[src*='turnstile']"
                    );
                    for (const f of frames) {
                        const r = f.getBoundingClientRect();
                        if (r.width > 4 && r.height > 4 &&
                            r.bottom > 0 && r.right > 0 &&
                            r.top < innerHeight && r.left < innerWidth) {
                            return true;
                        }
                    }
                    const body = document.body ? document.body.innerText.toLowerCase() : '';
                    return body.includes('verify you are human') ||
                           body.includes('unusual traffic') ||
                           body.includes('checking your browser');
                }"""
            )
            if has_challenge:
                if not announced:
                    log(
                        f"⚠ GATE DETECTED in stage '{stage}': "
                        "please complete any CAPTCHA / verification in the browser window..."
                    )
                    announced = True
                time.sleep(1.0)
                continue
        except Exception:  # noqa: BLE001
            pass

        if announced:
            log("Gate cleared — continuing...")
        return True

    log(f"Gate wait timed out in stage '{stage}' — continuing anyway")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Recon Darke County CourtVIEW site")
    parser.add_argument(
        "--case",
        default="26CA00002",
        help="Case number to test search with (default: 26CA00002)",
    )
    parser.add_argument(
        "--url",
        default=DARKE_URL,
        help="Starting URL (default: root redirect flow)",
    )
    args = parser.parse_args()
    start_url = args.url

    log(f"Darke County CourtVIEW Recon")
    log(f"Target: {start_url}")
    log(f"Test case: {args.case}")
    log(f"Profile: {darke_chrome_profile_dir()}")

    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=darke_chrome_profile_dir(),
        headless=False,  # Real headed Chrome so the user can solve CAPTCHAs.
        on_log=log,
    )

    try:
        log("Launching Google Chrome...")
        context = session.open()
        page = context.pages[0] if context.pages else context.new_page()
        log("Google Chrome window opened.")

        # Stage 1: Home page.
        log("Stage 1: Navigating to Darke County CourtVIEW home page...")
        page.goto(start_url, timeout=60000, wait_until="domcontentloaded")
        time.sleep(2.0)
        _await_user_gate(page, "home page")

        _save_html(page, "01_home")
        _screenshot(page, "01_home")
        _save_json(_collect_elements(page), "01_home_elements")
        _save_json(_collect_tables(page), "01_home_tables")

        # Look for Search tab / Case Number input.
        log("Stage 2: Looking for Search tab and Case Number input...")
        try:
            # Try clicking a Search tab or link.
            search_tab = page.locator(
                "a:has-text('Search'), button:has-text('Search'), "
                "[role='tab']:has-text('Search')"
            ).first
            if search_tab.count() > 0 and search_tab.is_visible():
                log("Found Search tab — clicking...")
                search_tab.click()
                time.sleep(1.5)
                _screenshot(page, "02_search_tab")
        except Exception as exc:  # noqa: BLE001
            log(f"Search tab not found or click failed: {exc}")

        _save_json(_collect_elements(page), "02_search_elements")

        # Look for Case Number input.
        case_input = None
        for sel in [
            "input[name*='case' i]",
            "input[id*='case' i]",
            "input[placeholder*='case' i]",
            "input[type='text']",
        ]:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    case_input = loc
                    log(f"Found case input: {sel}")
                    break
            except Exception:  # noqa: BLE001
                continue

        if case_input is None:
            log("⚠ No case number input found — check recon_darke/02_search_elements.json")
        else:
            # Stage 3: Search for the test case.
            log(f"Stage 3: Searching for case '{args.case}'...")
            case_input.click()
            case_input.fill(args.case)
            time.sleep(0.5)

            # Find and click the Search button.
            search_btn = None
            for sel in [
                "button:has-text('Search')",
                "input[type='submit']",
                "button[type='submit']",
            ]:
                try:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        search_btn = loc
                        log(f"Found search button: {sel}")
                        break
                except Exception:  # noqa: BLE001
                    continue

            if search_btn is None:
                log("⚠ No search button found — trying Enter key")
                case_input.press("Enter")
            else:
                search_btn.click()

            time.sleep(3.0)
            _await_user_gate(page, "after search")
            _screenshot(page, "03_search_results")
            _save_html(page, "03_search_results")
            _save_json(_collect_tables(page), "03_search_results_tables")

            # Stage 4: Look for docket rows / Image links.
            log("Stage 4: Looking for docket rows and Image links...")
            image_links = page.locator(
                "a:has-text('Image'), a:has-text('PDF'), img[alt*='image' i]"
            ).all()
            log(f"Found {len(image_links)} potential Image/PDF links")

            # Try clicking the first one if any.
            if len(image_links) > 0:
                log("Clicking first Image link to see how PDF is delivered...")
                # Listen for new pages (popups).
                new_page_holder = []

                def on_new_page(p):
                    new_page_holder.append(p)
                    log(f"New page opened: {p.url}")

                context.on("page", on_new_page)

                try:
                    image_links[0].click()
                    time.sleep(3.0)
                    _await_user_gate(page, "after Image click")

                    if new_page_holder:
                        log(f"PDF opened in new tab: {new_page_holder[0].url}")
                        _screenshot(new_page_holder[0], "04_pdf_new_tab")
                    else:
                        log("PDF may have opened in same tab or downloaded directly")
                        _screenshot(page, "04_after_image_click")
                except Exception as exc:  # noqa: BLE001
                    log(f"Image link click failed: {exc}")

        log("Recon complete — check recon_darke/ for screenshots, HTML, and element dumps.")
        log("Browser will stay open for manual inspection. Press Ctrl+C to exit.")

        # Keep the browser open for manual inspection.
        while True:
            time.sleep(5)

    except KeyboardInterrupt:
        log("Stopped by user (Ctrl+C)")
    except Exception as exc:  # noqa: BLE001
        log(f"Recon failed: {exc}")
        import traceback
        traceback.print_exc()
    finally:
        try:
            session.disconnect()
        except Exception:  # noqa: BLE001
            pass

    return 0


if __name__ == "__main__":
    sys.exit(main())