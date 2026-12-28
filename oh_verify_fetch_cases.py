from bpm_court_autoscan.courts.oh_2nd.case_list import fetch_oh_2nd_cases

def main():
    print("Fetching OH 2nd District cases for year 2026 (no county filter)...")
    try:
        cases = fetch_oh_2nd_cases(
            year_from="2026",
            year_to="2026",
            county_value=None,
            decided_date=None,
            headless=True
        )
        print(f"\nTotal cases retrieved: {len(cases)}")

        if cases:
            print("\nFirst 5 cases:")
            for i, case in enumerate(cases[:5], 1):
                print(f"\nCase {i}:")
                for key, value in case.items():
                    print(f"  {key}: {value}")
        else:
            print("No cases found for 2026.")

    except Exception as e:
        print(f"Error fetching cases: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()