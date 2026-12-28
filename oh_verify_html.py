from bpm_court_autoscan.browser_session import CDPBrowserSession
from pathlib import Path

def main():
    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=Path("D:/Projects/bpm_court_autoscan/oh_verify_profile"),
        on_log=lambda msg: print(f"[LOG] {msg}")
    )

    try:
        context = session.open()
        page = context.new_page()

        url = "https://www.supremecourt.ohio.gov/rod/docs/?source=2"
        print(f"Navigating to {url}")
        page.goto(url, timeout=45000, wait_until="domcontentloaded")
        page.wait_for_load_state("networkidle")

        # Get full page content
        html = page.content()
        html_path = Path("page_source.html")
        html_path.write_text(html, encoding="utf-8")
        print(f"Saved page source to {html_path}")

        # Simple search for form field names
        import re
        def find_names(pattern):
            matches = re.findall(r'name\s*=\s*["\']([^"\']+)["\']', html)
            print(f"Found {len(matches)} names matching '{pattern}':")
            for m in matches:
                print(f"  - {m}")

        find_names(r'source')
        find_names(r'year[Ff]rom')
        find_names(r'year[Tt]o')
        find_names(r'county')
        find_names(r'rows')
        find_names(r'perPage')

        # Show some tables
        table_matches = re.findall(r'<table[^>]*>.*?</table>', html, re.DOTALL | re.IGNORECASE)
        print(f"Found {len(table_matches)} tables")
        for i, t in enumerate(table_matches[:3]):
            print(f"Table {i+1} snippet (first 500 chars):")
            print(t[:500] + ("..." if len(t) > 500 else ""))

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        session.disconnect()
        print("Browser session closed.")

if __name__ == "__main__":
    main()