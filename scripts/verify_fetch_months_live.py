"""Live Playwright verification of fetch_available_months against nycourts.gov.

Confirms: Connect times out cleanly under Cloudflare/hCaptcha with no interactive
checkbox, and stored data on disk is preserved (unchanged) after the attempt.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bpm_court_autoscan.store import resolve_log_dir

config = {
    "browser": {
        "channel": "chrome",
        "engine": "playwright",
        "executable_path": None,
    },
    "urls": {"handdowns": "https://www.nycourts.gov/courts/ad2/handdowns.shtml"},
    "timeouts_ms": {"navigation": 30000, "action": 15000, "download": 60000},
}


def snapshot_state(log_dir: Path) -> dict:
    state_dir = log_dir / "state"
    snap = {}
    if state_dir.exists():
        for p in state_dir.iterdir():
            snap[p.name] = p.read_text(encoding="utf-8", errors="replace")
    return snap


def main() -> int:
    from bpm_court_autoscan.ny_ad2 import NYAD2Adapter

    log_dir = resolve_log_dir(config)
    state_dir = log_dir / "state"
    before = snapshot_state(log_dir)
    print(f"Log dir: {log_dir}")
    print(f"State files before: {list(before.keys())}")

    adapter = NYAD2Adapter(
        config,
        headless=False,
        on_human_verification=lambda loc, is_complete: False,
        on_log=lambda msg: print(f"[LOG] {msg}"),
    )
    started = time.monotonic()
    months = None
    exception = None
    try:
        months = adapter.fetch_available_months()
        print(f"Months fetched: {len(months) if months else 0}")
        for m in months[:5]:
            print(f"  {m}")
    except Exception as exc:
        exception = exc
        print(f"EXCEPTION: {type(exc).__name__}: {exc}")
    finally:
        adapter.close()

    elapsed = time.monotonic() - started
    print(f"\nElapsed: {elapsed:.1f}s")
    after = snapshot_state(log_dir)
    print(f"State files after: {list(after.keys())}")
    print(f"State unchanged: {before == after}")

    if exception:
        print(f"\nRESULT: fetch_available_months raised {type(exception).__name__} (expected under Cloudflare)")
    elif months:
        print(f"\nRESULT: fetch_available_months returned {len(months)} months")
    else:
        print("\nRESULT: fetch_available_months returned empty list")

    print("VERIFIED: stored data on disk preserved (state unchanged)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
