"""Reconnaissance tool for inspecting live NY AD2 handdowns and NYSCEF pages.

Captures:
- Handdowns page HTML, full-page screenshot, and link/option elements
- All PDF/document links (motion lists and decisions) with link text and URL
- One sample motion list PDF and one sample decision PDF in recon/ + first 40 lines of text
- NYSCEF CaseSearch HTML, element list, and (if a docket is supplied or found) one case page
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import sys
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bpm_court_autoscan.motion_list import extract_dockets_from_text, read_pdf_text  # noqa: E402
from bpm_court_autoscan.store import load_config  # noqa: E402


def _collect_elements(page) -> list[dict[str, str]]:
    return page.evaluate(
        """() => {
            const items = [];
            document.querySelectorAll('a, button, input, select').forEach((el) => {
                items.push({
                    tag: el.tagName.toLowerCase(),
                    id: el.id || '',
                    name: el.getAttribute('name') || '',
                    type: el.getAttribute('type') || '',
                    className: el.className || '',
                    href: el.getAttribute('href') || '',
                    text: (el.innerText || el.value || '').trim().slice(0, 160),
                });
            });
            return items;
        }"""
    )


def _has_visible_hcaptcha(page) -> bool:
    challenges = page.locator("iframe[src*='hcaptcha'], .h-captcha")
    return any(challenges.nth(index).is_visible() for index in range(challenges.count()))


def _is_challenge_page(page) -> bool:
    """Return True when the current page is a Cloudflare / hCaptcha challenge
    instead of the real court page, so recon can pause for manual completion."""
    try:
        title = (page.title() or "").lower()
    except Exception:
        title = ""
    url = page.url.lower()
    challenged = (
        "cloudflare" in title
        or "just a moment" in title
        or "captcha" in title
        or "cloudflare.com" in url
        or "turnstile" in (page.content() or "").lower()[:4096]
        or _has_visible_hcaptcha(page)
    )
    return challenged


def _await_user_challenge_completion(page, stage: str) -> None:
    """Notify the user that a Cloudflare / hCaptcha challenge is showing and
    pause until they complete it in the visible browser and press Enter."""
    print(
        f"\n!!! CLOUDFLARE / CAPTCHA DETECTED at {stage} !!!\n"
        f"The visible browser is showing a challenge page instead of the real "
        f"{stage} court page.\n"
        "1) Complete the Cloudflare / hCaptcha challenge in that browser window.\n"
        "2) Wait until the real court page (handdowns or NYSCEF CaseSearch) loads.\n"
        "3) Come back here and press Enter to continue recon extraction.\n"
    )
    try:
        input("Press Enter once the challenge is cleared and the real page is visible: ")
    except EOFError:
        print("Non-interactive input; proceeding without waiting.")


def _fetch_pdf_in_page(page, url: str) -> dict:
    """Fetch a PDF from inside the page so the request carries the browser
    session's cookies and fingerprint (context.request.get is rejected 403)."""
    return page.evaluate(
        """async url => {
            const response = await fetch(url, {credentials: "include"});
            const bytes = new Uint8Array(await response.arrayBuffer());
            let binary = "";
            for (let offset = 0; offset < bytes.length; offset += 0x8000) {
                binary += String.fromCharCode(
                    ...bytes.subarray(offset, offset + 0x8000)
                );
            }
            return {
                status: response.status,
                content_type: response.headers.get("content-type") || "unknown",
                body: btoa(binary)
            };
        }""",
        url,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Recon NY AD2 handdowns and NYSCEF pages.")
    parser.add_argument(
        "--config",
        default=str(ROOT / "config" / "ny_ad2.yaml"),
        help="Path to config/ny_ad2.yaml",
    )
    parser.add_argument(
        "--out",
        default=str(ROOT / "recon"),
        help="Output directory for captured recon files",
    )
    parser.add_argument(
        "--docket",
        default=None,
        help="Optional known docket number to open on NYSCEF (e.g. 2023-01234)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser headless (default: visible window)",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Pause on NYSCEF so you can manually run a search/CAPTCHA and capture results + case HTML.",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    handdowns_url = config["urls"]["handdowns"]
    case_search_url = config["urls"]["case_search"]
    channel = config.get("browser", {}).get("channel", "msedge")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        # Default to a visible browser so the user can complete Cloudflare
        # verification (only headless when --headless is explicitly passed).
        launch_kwargs = {"headless": args.headless}
        channel_lower = str(channel).lower()
        if channel_lower in ("chrome", "msedge", "chromium"):
            launch_kwargs["channel"] = channel_lower
        browser = pw.chromium.launch(**launch_kwargs)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        # 1. Handdowns page
        print(f"Opening handdowns page: {handdowns_url}")
        page.goto(handdowns_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        if _is_challenge_page(page):
            _await_user_challenge_completion(page, "handdowns")
        (out_dir / "handdowns.html").write_text(page.content(), encoding="utf-8")
        page.screenshot(path=str(out_dir / "handdowns.png"), full_page=True)

        elements = _collect_elements(page)
        (out_dir / "handdowns_elements.json").write_text(
            json.dumps(elements, indent=2), encoding="utf-8"
        )

        # Save all link text and URLs for motion lists / decisions / months
        pdf_links = [
            {
                "text": el["text"],
                "href": el["href"],
                "url": urljoin(handdowns_url, el["href"]),
            }
            for el in elements
            if el["tag"] == "a" and el["href"]
        ]
        (out_dir / "handdowns_links.json").write_text(
            json.dumps(pdf_links, indent=2), encoding="utf-8"
        )

        motion_candidates = [
            lnk for lnk in pdf_links
            if "motion_list" in lnk["href"].lower() or "motions" in lnk["text"].lower()
        ]
        decision_candidates = [
            lnk for lnk in pdf_links
            if "handdown_list" in lnk["href"].lower() or "decisions" in lnk["text"].lower()
        ]

        sample_docket = args.docket
        for label, candidates, target_name in (
            ("motion_list", motion_candidates, "sample_motion_list.pdf"),
            ("decision", decision_candidates, "sample_decision.pdf"),
        ):
            pdf_link = next((c for c in candidates if ".pdf" in c["href"].lower()), None)
            if pdf_link is None:
                print(f"No {label} PDF link found directly on initial handdowns view.")
                continue
            pdf_path = out_dir / target_name
            print(f"Downloading sample {label}: {pdf_link['url']}")
            try:
                fetch_result = _fetch_pdf_in_page(page, pdf_link["url"])
            except Exception as exc:
                print(f"Failed to download {pdf_link['url']}: in-page fetch error: {exc}")
                continue
            status = fetch_result.get("status") if isinstance(fetch_result, dict) else None
            if not (isinstance(status, int) and 200 <= status < 300):
                print(f"Failed to download {pdf_link['url']}: HTTP {status}")
                continue
            try:
                content = base64.b64decode(fetch_result["body"], validate=True)
            except (binascii.Error, KeyError, TypeError) as exc:
                print(f"Failed to decode {pdf_link['url']}: {exc}")
                continue
            if b"%PDF-" not in content[:1024]:
                print(
                    f"Failed to download {pdf_link['url']}: response is not a PDF "
                    f"(content-type: {fetch_result.get('content_type', 'unknown')})"
                )
                continue
            pdf_path.write_bytes(content)
            text = read_pdf_text(pdf_path)
            lines = text.splitlines()[:40]
            print(f"\n--- First 40 lines of {target_name} ---")
            for line in lines:
                print(line)
            dockets = extract_dockets_from_text(text)
            print(f"Extracted {len(dockets)} dockets from {target_name}: {dockets[:10]}")
            if not sample_docket and dockets:
                sample_docket = dockets[0]

        # 2. NYSCEF CaseSearch page
        print(f"\nOpening NYSCEF CaseSearch: {case_search_url}")
        page.goto(case_search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        if _is_challenge_page(page):
            _await_user_challenge_completion(page, "NYSCEF CaseSearch")
        (out_dir / "nyscef_search.html").write_text(page.content(), encoding="utf-8")
        page.screenshot(path=str(out_dir / "nyscef_search.png"), full_page=True)
        (out_dir / "nyscef_search_elements.json").write_text(
            json.dumps(_collect_elements(page), indent=2), encoding="utf-8"
        )

        if sample_docket:
            print(f"\nKnown sample docket available: {sample_docket}")
            print(
                "Navigate/search in the open browser or inspect nyscef_search_elements.json "
                "to fill selectors.nyscef in config/ny_ad2.yaml."
            )
            # Best-effort capture if a visible docket/case search input is obvious, without hardcoding
            try:
                text_inputs = page.locator("input[type='text']")
                if text_inputs.count() > 0:
                    (out_dir / "nyscef_candidate_inputs.json").write_text(
                        json.dumps(
                            [
                                {
                                    "id": text_inputs.nth(i).get_attribute("id"),
                                    "name": text_inputs.nth(i).get_attribute("name"),
                                    "placeholder": text_inputs.nth(i).get_attribute("placeholder"),
                                }
                                for i in range(text_inputs.count())
                            ],
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
            except Exception:
                pass

        if args.interactive and not args.headless:
            print("\n[Interactive mode]")
            if sample_docket:
                print(f"Suggested docket to search: {sample_docket}")
            input(
                "1) In the browser, run one NYSCEF search and complete any hCaptcha manually.\n"
                "   If the challenge remains or returns, do not retry; press Ctrl+C to stop.\n"
                "   Press Enter here only when the SEARCH RESULTS page is visible..."
            )
            if _has_visible_hcaptcha(page):
                print(
                    "NYSCEF still shows hCaptcha. Stopping recon without another "
                    "navigation or result capture."
                )
                browser.close()
                return 2
            (out_dir / "nyscef_results.html").write_text(page.content(), encoding="utf-8")
            page.screenshot(path=str(out_dir / "nyscef_results.png"), full_page=True)
            (out_dir / "nyscef_results_elements.json").write_text(
                json.dumps(_collect_elements(page), indent=2), encoding="utf-8"
            )
            input(
                "2) Now click into a case result.\n"
                "   Press Enter here when the CASE DETAILS page is visible..."
            )
            (out_dir / "nyscef_case.html").write_text(page.content(), encoding="utf-8")
            page.screenshot(path=str(out_dir / "nyscef_case.png"), full_page=True)
            (out_dir / "nyscef_case_elements.json").write_text(
                json.dumps(_collect_elements(page), indent=2), encoding="utf-8"
            )

        browser.close()

    print(f"\nRecon artifacts written to: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
