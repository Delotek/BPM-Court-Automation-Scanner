"""Live DOM verification for ohio.gov/rod/docs/?source=2.

Verification-only script (per project rules: no mocks, real browser,
real site). Opens the page via CDPBrowserSession (normal Google Chrome),
confirms Source, extracts all filter options, prints report.
"""
import sys
from pathlib import Path

from bpm_court_autoscan.browser_session import CDPBrowserSession

URL = "https://www.supremecourt.ohio.gov/rod/docs/?source=2"

session = CDPBrowserSession(
    channel="chrome",
    profile_dir=Path(__file__).resolve().parent / "oh_verify_profile",
)
try:
    ctx = session.open()
    page = ctx.new_page()
    page.goto(URL, timeout=45000, wait_until="domcontentloaded")

    print("=== Step 1: confirm Source ===")
    sel_info = page.eval_on_selector_all(
        "select",
        "els => els.map(e => ({name: e.name, id: e.id, "
        "first_opts: Array.from(e.options).slice(0,3).map(o=>o.value), "
        "count: e.options.length}))",
    )
    for s in sel_info:
        print(s)

    print()
    print("=== Step 2: find the Source select & current value ===")
    source_val = page.evaluate(
        "() => { const s = document.querySelector('select[name=source],select#source'); "
        "return s ? {value: s.value, text: s.options[s.selectedIndex].textContent.trim()} : null; }"
    )
    print(source_val)

    print()
    print("=== Step 3: filter dropdown options ===")

    def dump(label, selector):
        opts = page.eval_on_selector_all(
            selector,
            "els => els.map(e => ({value: e.value, label: e.textContent.trim()}))",
        )
        print(f"--- {label} ({selector}) count={len(opts)} ---")
        for o in opts:
            print(f"  {o['value']!r:10} -> {o['label']!r}")

    dump("Year Decided From", "select[name=yearFrom],select#yearFrom,select[name=fromYear],select#fromYear")
    dump("Year Decided To", "select[name=yearTo],select#yearTo,select[name=toYear],select#toYear")
    dump("County", "select[name=county],select#county")
    dump("Rows per page", "select[name=rows],select#rows,select[name=perPage],select#perPage")

    print()
    print("=== Step 4: result table structure ===")
    table_info = page.evaluate(
        "() => { const t = document.querySelector('table'); "
        "if (!t) return null; "
        "const heads = Array.from(t.querySelectorAll('th')).map(h=>h.textContent.trim()); "
        "const firstRow = t.querySelector('tbody tr, tr:not(:first-child)'); "
        "const cells = firstRow ? Array.from(firstRow.cells).map(c=>c.textContent.trim()) : []; "
        "return {heads, cellCount: cells.length, cells}; }"
    )
    print(table_info)

    print()
    print("=== Step 5: pagination controls ===")
    pag = page.evaluate(
        "() => { const links = Array.from(document.querySelectorAll('a,button')).map(a=>a.textContent.trim()).filter(t=>/next|page|»|›/i.test(t)); return links.slice(0,20); }"
    )
    print(pag)

    page.close()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
finally:
    session.shutdown_client()