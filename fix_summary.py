import re

p = 'bpm_court_autoscan/courts/Ohio/county/darke_download.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# The exact text to replace (with em dash)
old = '''progress(total, total, f"Done \u2014 {len(downloaded)} downloaded, "
                           f"{len(skipped)} skipped, {len(failed)} failed")'''

# Check if this exact text exists
if old in src:
    print("Found with unicode escape")
else:
    # Try with actual em dash
    old2 = 'progress(total, total, f"Done \u2014 {len(downloaded)} downloaded, "'
    if old2 in src:
        print("Found with actual em dash")
    else:
        # Search for the pattern
        for m in re.finditer(r'Done.*downloaded', src):
            start = max(0, m.start()-30)
            end = min(len(src), m.end()+100)
            chunk = src[start:end]
            print(f"Found: {repr(chunk)}")

# New summary
new = '''# Case-level summary: count cases by status
    bpm_cases = sum(1 for r in case_results if r.get("status") == "downloaded")
    no_bpm_cases = sum(1 for r in case_results if r.get("status") == "no_bpm")
    no_match_cases = sum(1 for r in case_results if r.get("status") == "no_match")
    failed_cases = sum(1 for r in case_results if r.get("status") == "failed")
    total_cases = len(case_results)
    total_docs = sum(len(r.get("downloaded_docs", [])) for r in case_results)

    progress(total, total,
        f"Finished Darke BPM collection -- "
        f"{bpm_cases} BPM case(s) ({total_docs} doc(s) saved), "
        f"{no_bpm_cases} no BPM, {no_match_cases} no match, "
        f"{failed_cases} failed (total: {total_cases} cases)")'''

# Replace using the actual em dash character
old_actual = 'progress(total, total, f"Done \u2014 {len(downloaded)} downloaded, "\n                           f"{len(skipped)} skipped, {len(failed)} failed")'
if old_actual in src:
    src = src.replace(old_actual, new, 1)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("Patched!")
else:
    print("STILL NOT FOUND - trying byte search")
    # Search for the bytes
    old_bytes = 'progress(total, total, f"Done '.encode('utf-8')
    src_bytes = src.encode('utf-8')
    idx = src_bytes.find(old_bytes)
    if idx >= 0:
        print(f"Found at byte {idx}: {src_bytes[idx:idx+100]}")
    else:
        print("Not found in bytes either")