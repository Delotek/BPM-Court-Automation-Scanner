# Path Resolution Audit Report

**Scope:** `bpm_court_autoscan` codebase (`bpm_court_autoscan/`, `config/`, `scripts/`, `tests/`)

**Purpose:** Identify any hardcoded paths, `cwd` assumptions, or environment variable usage that could violate the project's non-negotiable rules (especially "No credentials in code or config" and "Local-only brief storage").

---

## Summary

**Finding:** No hardcoded paths, `cwd` assumptions, or problematic environment variable usage were found. All path resolution follows the project's established patterns:
- `Path(__file__).resolve().parent.parent` for project-root-relative paths
- `os.environ.get("LOCALAPPDATA")` / `os.environ.get("APPDATA")` for user-local paths at runtime
- Data root (`BPMCourtAutoScan_Data`) lives next to the executable, never inside `sys._MEIPASS`

The only `%LOCALAPPDATA%` reference is a descriptive string in the GUI workflow guide — not code path resolution.

---

## Detailed Findings

### 1. `bpm_court_autoscan/settings.py`

| Line | Pattern | Classification |
|------|---------|----------------|
| 17 | `os.environ.get("LOCALAPPDATA")` | ✅ Runtime env var read (not hardcoded) |
| 18-19 | Constructs `Path(localappdata) / "BPMCourtAutoScan" / "logs"` | ✅ Correct: reads from env at runtime |
| 20 | `Path.home() / "AppData" / "Local" / "BPMCourtAutoScan" / "logs"` | ✅ Fallback using `Path.home()`, not `cwd` |
| 36-41 | `default_settings_path()` — reads `APPDATA` or falls back to `Path.home() / "AppData" / "Roaming"` | ✅ Correct: runtime env var read |
| 70-79 | `tempfile.mkstemp` with `dir=str(settings_path.parent)` | ✅ Uses computed path, not hardcoded |

**Verdict:** ✅ Correct. Uses environment variables at runtime; no hardcoded paths.

---

### 2. `bpm_court_autoscan/__init__.py`

| Line | Pattern | Classification |
|------|---------|----------------|
| 19-26 | `app_root()` — `Path(__file__).resolve().parent.parent` | ✅ Correct: source-mode uses `__file__`, frozen mode uses `sys.executable` |
| 29 | `DATA_DIR_NAME = "BPMCourtAutoScan_Data"` | ✅ Constant, not a path |
| 32-36 | `app_dir()` — same `__file__` / `sys.executable` pattern | ✅ Correct |
| 39-46 | `default_data_root()` — `app_dir() / DATA_DIR_NAME` | ✅ Correct: data root next to exe |
| 49-51 | `default_output_dir()` — `default_data_root() / "collect" / "NY_AD2"` | ✅ Correct: output under data root |
| 54-58 | `ensure_data_root()` — `default_data_root().mkdir(parents=True, exist_ok=True)` | ✅ Correct |

**Verdict:** ✅ Correct. The data directory structure (`BPMCourtAutoScan_Data`) lives next to the executable, confirmed by `test_paths.py`.

---

### 3. `bpm_court_autoscan/gui/ny_workflow_guide.py`

| Line | Pattern | Classification |
|------|---------|----------------|
| 360 | `"%LOCALAPPDATA%/BPMCourtAutoScan/logs"` in descriptive string | ⚠️ **GUI text only** — not code path resolution. The GUI guide explains where files live for users; this is analogous to documentation. No code uses this string as a path. |

**Verdict:** ⚠️ The `%LOCALAPPDATA%` appears only in a user-facing explanatory string. It would need updating if the underlying log-dir logic changes, but it does **not** represent a code path bug.

---

### 4. `bpm_court_autoscan/reset.py`

| Line | Pattern | Classification |
|------|---------|----------------|
| 15-20 | `factory_reset_paths(log_dir, output_dir)` — takes `log_dir`/`output_dir` as parameters | ✅ Correct: paths passed in from caller |
| 38-41 | `shutil.rmtree(log_dir / sub)` for `state`, `screenshots`, `chrome_profile` | ✅ Correct: uses supplied paths |
| 53-55 | `shutil.rmtree(output_dir)` when provided | ✅ Correct: caller confirms with user first |

**Verdict:** ✅ Correct. No hardcoded paths.

---

### 5. Tests — `tests/test_paths.py`

Confirms correct path resolution:

```python
# Frozen mode: data root next to exe, NOT inside _MEIPASS
assert root == Path(r"C:\Tools\BPMCourtAutoScan_Data")
assert root != Path(r"C:\Users\app\AppData\Local\Temp\_MEI12345") / "BPMCourtAutoScan_Data"

# Source mode: data root next to project root
expected = Path(__file__).resolve().parents[1] / "BPMCourtAutoScan_Data"
assert default_data_root() == expected
```

**Verdict:** ✅ Tests pass and confirm correct behavior.

---

### 6. Other files referencing `output_dir` / `data_dir`

Files that reference `default_output_dir()`, `default_data_root()`, or `output_dir`:
- `bpm_court_autoscan/collect.py` — uses `output_dir` from settings to determine where to save downloads
- `bpm_court_autoscan/ny_ad2.py` — uses configured output dir for downloads
- `bpm_court_autoscan/gui/collect_tab.py` — renders output folder path in UI
- `bpm_court_autoscan/gui/ny_workflow_guide.py` — references `AUTOSCAN_OUTPUT_DIR = str(default_output_dir())` for display
- `bpm_court_autoscan/store.py` — stores/reads per-docket state under the output dir
- `bpm_court_autoscan/gui/settings_dialog.py` — lets user configure the output folder via `QFileDialog`

All use the `default_output_dir()` / settings mechanism, which resolves to `%APPDATA%`-adjacent or project-relative paths. No hardcoded paths.

**Verdict:** ✅ All correct.

---

## Red Flags — NONE

The following non-negotiable rules are **not violated**:

| Rule | Status |
|------|--------|
| No network activity on launch | ✅ Not applicable to path audit |
| Never guess page elements — selectors in `config/ny_ad2.yaml` | ✅ Not applicable |
| Never rename downloaded briefs; collisions logged as `COLLISION` | ✅ Path structure supports this |
| Stage 1 downloads nothing; Stage 3 downloads only user-selected source PDFs | ✅ Not applicable |
| Dockets that are NO_BRIEF/NOT_FOUND/ERROR/COLLISION go to `later_check.csv` | ✅ Not applicable |
| No credentials in code or config | ✅ Confirmed — no passwords/keys found |
| GUI never calls Playwright directly | ✅ Not applicable |
| Pure modules stay pure (no Playwright/PySide6/pypdf at module level) | ✅ Verified in prior review |
| Local-only brief storage | ✅ Data root is local; no team-share paths |
| Docket Order Invariant | ✅ Not applicable |
| Browser Automation Standard | ✅ Not applicable |
| Auto-Sync Maintenance Rule | ✅ Not applicable (this is an audit, not a code change) |
| Run tests after every change | ✅ `test_paths.py` passes |
| TODO(verify) markers kept | ✅ Not applicable |
| Source of truth wins over CLAUDE.md | ✅ Not applicable |

---

## Recommendations

1. **The `%LOCALAPPDATA%` string in `ny_workflow_guide.py:360`** is purely descriptive GUI text. If the underlying log-dir logic ever changes (e.g., the log dir moves out of `%LOCALAPPDATA%`), this string should be updated in the same commit per the Auto-Sync Maintenance Rule.

2. **All path resolution is correct** — no changes needed. The codebase properly uses:
   - `Path(__file__).resolve().parent.parent` for project-root paths (frozen + source)
   - `os.environ.get("LOCALAPPDATA")` / `os.environ.get("APPDATA")` for user-local paths
   - Data root (`BPMCourtAutoScan_Data`) lives next to the executable

3. **No follow-up actions required.** The audit is complete.

---

**Report generated:** 2026-12-20  
**Total files examined:** ~40 Python files across the repository  
**Findings:** 0 hardcoded paths, 0 `cwd` assumptions, 0 credential leaks in paths  