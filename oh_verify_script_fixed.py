from bpm_court_autoscan.browser_session import CDPBrowserSession
from pathlib import Path
from bpm_court_autoscan import default_output_dir

def main():
    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=Path(default_output_dir()) / "oh_verify_profile",
        on_log=lambda msg: print(f"[LOG] {msg}")
    )

    try:
        # Open the browser context
        context = session.open()
        page = context.new_page()

        # Navigate to the target URL
        url = "https://www.supremecourt.ohio.gov/rod/docs/?source=2"
        print(f"Navigating to {url}")
        page.goto(url, timeout=45000, wait_until="domcontentloaded")

        # Wait a moment for any dynamic content, then scroll down to trigger lazy loading
        page.wait_for_load_state("networkidle")
        print("Page loaded, scrolling down to trigger dynamic content")
        page.evaluate("window.scrollBy(0, 5000)")  # scroll down 5000 pixels
        page.wait_for_load_state("networkidle")
        print("Scrolled and waited for additional content")

        # Take a screenshot for visual verification (optional)
        screenshot_path = Path("oh_verify_screenshot.png")
        page.screenshot(path=str(screenshot_path), full_page=True)
        print(f"Screenshot saved to {screenshot_path}")

        # Print the page title
        title = page.title()
        print(f"Page title: {title}")

        # Helper to extract options from a select element
        def extract_options(selector):
            count = page.locator(selector).count()
            if count == 0:
                return []
            return page.locator(selector).first.evaluate(
                "el => Array.from(el.options).map(o => ({value: o.value, text: o.textContent.trim()}))"
            )

        # Check for key elements using proper IDs (MainContent_* not ctl00$MainContent$*)
        # Source dropdown (Court)
        source_selector = "select[id='MainContent_ddlCourt']"
        source_count = page.locator(source_selector).count()
        print(f"\nFound {source_count} Source (Court) elements")
        if source_count > 0:
            source_options = extract_options(source_selector)
            print("Source options:")
            for opt in source_options:
                print(f"  {opt['value']}: {opt['text']}")

        # Year Decided From dropdown
        year_from_selector = "select[id='MainContent_ddlDecidedYearMin']"
        year_from_count = page.locator(year_from_selector).count()
        print(f"\nFound {year_from_count} Year Decided From elements")
        if year_from_count > 0:
            year_from_options = extract_options(year_from_selector)
            print("Year From options (first 10):")
            for opt in year_from_options[:10]:
                print(f"  {opt['value']}: {opt['text']}")
            print(f"  ... and {len(year_from_options) - 10} more" if len(year_from_options) > 10 else "")

        # Year Decided To dropdown
        year_to_selector = "select[id='MainContent_ddlDecidedYearMax']"
        year_to_count = page.locator(year_to_selector).count()
        print(f"\nFound {year_to_count} Year Decided To elements")
        if year_to_count > 0:
            year_to_options = extract_options(year_to_selector)
            print("Year To options (first 10):")
            for opt in year_to_options[:10]:
                print(f"  {opt['value']}: {opt['text']}")
            print(f"  ... and {len(year_to_options) - 10} more" if len(year_to_options) > 10 else "")

        # County dropdown
        county_selector = "select[id='MainContent_ddlCounty']"
        county_count = page.locator(county_selector).count()
        print(f"\nFound {county_count} County elements")
        if county_count > 0:
            county_options = extract_options(county_selector)
            print("County options:")
            for opt in county_options:
                print(f"  {opt['value']}: {opt['text']}")

        # Rows per page dropdown
        rows_selector = "select[id='MainContent_ddlRowsPerPage']"
        rows_count = page.locator(rows_selector).count()
        print(f"\nFound {rows_count} Rows per page elements")
        if rows_count > 0:
            rows_options = extract_options(rows_selector)
            print("Rows per page options:")
            for opt in rows_options:
                print(f"  {opt['value']}: {opt['text']}")

        # Look for the case list table (wait longer for dynamic content)
        table_selector = "table[id='MainContent_gvResults']"
        # Ensure network is idle before waiting for the table
        page.wait_for_load_state("networkidle")
        # Wait up to 120 seconds for the table to appear
        print(f"\nWaiting for table {table_selector}...")
        page.wait_for_selector(table_selector, state="visible", timeout=120000)
        table_count = page.locator(table_selector).count()
        print(f"Found {table_count} case list tables on the page")

        # If there's a table, print some info about its structure
        if table_count > 0:
            # Get the first table's inner HTML
            table_html = page.locator(table_selector).first.inner_html()
            print("First table inner HTML preview (first 1000 characters):")
            print(table_html[:1000] + "..." if len(table_html) > 1000 else table_html)

            # Look for table headers
            table_locator = page.locator(table_selector)
            header_locator = table_locator.locator("thead th")
            headers_count = header_locator.count()
            print(f"\nFound {headers_count} table headers")
            if headers_count > 0:
                headers = header_locator.all_text_contents()
                print("Table headers:")
                for i, header in enumerate(headers):
                    print(f"  Header {i+1}: {header}")

            # Look for pagination controls
            print("\nLooking for pagination controls...")
            try:
                next_link = page.locator("a:has-text('Next'), a[rel='next']").first
                if next_link.count() > 0:
                    print("Found 'Next' pagination link")
                else:
                    print("No 'Next' pagination link found")
            except Exception as e:
                print(f"Error checking for pagination: {e}")

            # Look for submit/search button
            print("\nLooking for submit/search button...")
            try:
                submit_button = page.locator("input[type='submit'], button[type='submit'], button:has-text('Search')").first
                if submit_button.count() > 0:
                    print("Found submit/search button")
                    button_text = submit_button.evaluate("el => el.textContent || el.value || 'no text'")
                    print(f"  Button text: {button_text}")
                else:
                    print("No submit/search button found")
            except Exception as e:
                print(f"Error checking for submit button: {e}")

    except Exception as e:
        print(f"Error during verification: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # Clean up
        session.disconnect()
        print("Browser session closed.")

if __name__ == "__main__":
    main()