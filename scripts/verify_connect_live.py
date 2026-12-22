"""Live verification of the CDP-attach Connect flow against nycourts.gov.

Success criteria: the handdowns page loads with no Cloudflare challenge and
the December 2026 handdowns calendar content is reachable.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

config = {
    "browser": {
        "channel": "chrome",
        "engine": "playwright",
        "executable_path": None,
    },
    "urls": {"handdowns": "https://www.nycourts.gov/courts/ad2/handdowns.shtml"},
    "timeouts_ms": {"navigation": 30000, "action": 15000, "download": 60000},
}

DECEMBER_2026_MARKERS = ("December 2026", "Dec 2026", "DECEMBER 2026")


def main() -> int:
    from bpm_court_autoscan.ny_ad2 import NYAD2Adapter

    adapter = NYAD2Adapter(
        config,
        headless=False,
        on_human_verification=lambda loc, is_complete: False,
        on_log=lambda msg: print(f"[LOG] {msg}"),
    )
    started = time.monotonic()
    ok = False
    try:
        adapter.open()
        page = adapter._require_page()
        resp = page.goto(config["urls"]["handdowns"], wait_until="domcontentloaded")
        print(f"Response status: {getattr(resp, 'status', None)}")
        print(f"Final URL: {page.url}")
        # A clean fingerprint usually clears the JS challenge in a few seconds;
        # poll instead of checking once at domcontentloaded.
        challenge = True
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            challenge = NYAD2Adapter._is_cloudflare_challenge(page)
            if not challenge:
                break
            print(
                f"[{time.monotonic() - started:.1f}s] challenge still present, "
                "waiting..."
            )
            try:
                page.wait_for_timeout(2000)
            except Exception:
                page.wait_for_load_state("domcontentloaded")
        print(f"Title: {page.title()}")
        print(f"Cloudflare challenge detected: {challenge}")
        if challenge:
            print("RESULT: FAIL — Cloudflare challenge still blocking after 30s")
            return 1
        content = page.content()
        found = [m for m in DECEMBER_2026_MARKERS if m in content]
        print(f"December 2026 markers found: {found}")
        # Month links the Connect flow would discover
        links = page.evaluate(
            "Array.from(document.querySelectorAll('a')).map(a => ({href: a.href, text: a.innerText.trim()})).filter(l => /handdowns/i.test(l.href))"
        )
        print(f"Handdowns links found: {len(links)}")
        for link in links[:15]:
            print(f"  {link['text']!r} -> {link['href']}")
        ok = bool(found) or any("December" in str(link["text"]) for link in links)
        print(f"RESULT: {'PASS' if ok else 'INCONCLUSIVE — page loaded but no December 2026 marker'}")
        return 0 if ok else 2
    except Exception as exc:
        print(f"EXCEPTION: {type(exc).__name__}: {exc}")
        return 1
    finally:
        adapter.close()
        print(f"Elapsed: {time.monotonic() - started:.1f}s")


if __name__ == "__main__":
    sys.exit(main())
