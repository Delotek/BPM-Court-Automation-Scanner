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

        # Wait a moment for any dynamic content
        page.wait_for_load_state("networkidle")

        # Take a screenshot for visual verification (optional)
        screenshot_path = Path("oh_verify_screenshot.png")
        page.route("**/*.png", lambda route: route.abort())
        page.screenshot(path=str(screenshot_path), full_page=True)
        print(f"Screenshot saved to {screenshot_path}")

        # Print the page title
        title = page.title()
        print(f"Page title: {title}")

        # Print the URL of the current page
        current_url = page.url
        print(f"Current URL: {current_url}")

        # Get the main content (HTML)
        html = page.content()
        print("Page content preview (first 500 characters):")
        print(html[:500] + "..." if len(html) > 500 else html)

        # Check for key elements
        # Look for the Source dropdown
        source_selector = "select[name=source], select#source"
        source_count = page.locator(source_selector).count()
        print(f"Found {source_count} Source elements")
        if source_count > 0:
            # Print the selected option
            selected = page.locator(source_selector).evaluate("el => el.selectedOptions[0].value")
            print(f"Selected Source value: {selected}")

        # Look for Year Decided From dropdown
        year_from_selector = "select[name=yearFrom], select#yearFrom, select[name=fromYear], select#fromYear"
        year_from_count = page.locator(year_from_selector).count()
        print(f"Found {year_from_count} Year Decided From elements")

        # Look for Year Decided To dropdown
        year_to_selector = "select[name=yearTo], select#yearTo, select[name=toYear], select#toYear"
        year_to_count = page.locator(year_to_selector).count()
        print(f"Found {year_to_count} Year Decided To elements")

        # Look for County dropdown
        county_selector = "select[name=county], select#county"
        county_count = page.locator(county_selector).count()
        print(f"Found {county_count} County elements")

        # Look for Rows per page dropdown
        rows_selector = "select[name=rows], select#rows, select[name=perPage], select#perPage"
        rows_count = page.locator(rows_selector).count()
        print(f"Found {rows_count} Rows per page elements")

        # Look for the case list table
        table_selector = "table"
        table_count = page.locator(table_selector).count()
        print(f"Found {table_count} tables on the page")

        # If there's a table, print some info about its structure
        if table_count > 0:
            # Get the first table's inner HTML
            table_html = page.locator(table_selector).first.inner_html()
            print("First table inner HTML preview (first 1000 characters):")
            print(table_html[:1000] + "..." if len(table_html) > 1000 else table_html)

            # Look for table headers
            header_selector = "thead th"
            headers_count = page.locator(header_selector).count()
            print(f"Found {headers_count} table headers")
            if headers_count > 0:
                headers = page.locator(header_selector).all_text_contents()
                print("Table headers:")
                for i, header in enumerate(headers):
                    print(f"  Header {i+1}: {header}")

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