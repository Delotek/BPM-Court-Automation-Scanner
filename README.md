# BPM Court AutoScan (`bpm_court_autoscan`)

Dark-themed Windows desktop and CLI collection tool for **New York, Appellate Division, 2nd Department (NYSCEF)**.

This tool performs **collection only** (identifying brief documents on NYSCEF and downloading them as-is with the server's suggested filename). Processing/redaction is handled by a separate tool.

## End-User Download & Install (no Python required)

1. Open the [GitHub Releases](https://github.com/Delotek/BPM-Court-Automation-Scanner/releases) page and download the single standalone `BPMCourtAutoScan.exe` from release **v1.0.0** or newer. It is one self-contained file — no ZIP, no unzipping, no `_internal` folder.
2. Put it in any local folder (the app creates `BPMCourtAutoScan_Data` next to it), and run `BPMCourtAutoScan.exe`. It has no other required files: the court config and app icon are bundled inside the exe. Windows SmartScreen may prompt on first run — click **More info → Run anyway**.
3. Where your data lives:
   - **Downloaded brief PDFs**: `BPMCourtAutoScan_Data\Manual Collect Download\` next to `BPMCourtAutoScan.exe` — New York briefs in `New York\<source listing folder>\`, Ohio briefs in `Ohio\<County> <Year>\` (output folder configurable in the app's Settings).
   - **Settings**: `BPMCourtAutoScan_Data\settings.json`.
   - **State and logs**: `BPMCourtAutoScan_Data\logs\`; managed Chrome profiles: `BPMCourtAutoScan_Data\chrome_profile\`.
4. No admin rights are needed. The app uses your installed Google Chrome (or Microsoft Edge, selectable in Settings); it does not bundle a browser and makes no network request until you click **Connect**.

To update, download the newest release's exe and replace your local copy. Your settings, state, and downloaded PDFs are untouched.

## For Developers

### Design highlights

- **Shared core logic** (`bpm_court_autoscan/collect.py`) used by both the PySide6 desktop GUI and the CLI.
- **Live site discovery**: handdown events are read from the NY calendar data. Source PDFs are fetched through the browser session, while NYSCEF result links, captions, and document links are discovered at runtime; verified selector overrides are optional. NYSCEF's hCaptcha may still require manual interaction.
- **Resume & safe persistence**: per-month state (`<log_dir>/state/NY_AD2_<YYYY-MM>.json`) is written atomically after every docket, and corrupt state files are renamed rather than deleted.
- **No overwrites, no renaming**: `unique_target()` prevents overwriting existing briefs and records `COLLISION` in `later_check.csv`.
- **PyInstaller `--onefile` packaging**: `BPMCourtAutoScan.spec` builds a single standalone `dist\BPMCourtAutoScan.exe` (with the court config and app icon bundled inside), so end users download one file with no `_internal` folder.

## How to Run

1. **Setup**
   Create a virtual environment and install dependencies:
   ```bat
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   By default the app uses installed Google Chrome; Microsoft Edge is also selectable in Settings. The browser is driven through `playwright`. No bundled Chromium is downloaded — `build_app.bat` upgrades Playwright and force-installs the latest Google Chrome Stable at the system location, updating the existing Chrome installation.

2. **Optional recon**
   Run the recon script to capture live-page HTML and investigate selector changes:
   ```bat
   python tools/recon_ny.py [--interactive] [--docket 2023-01234]
   ```
   The app does not require `--interactive` to discover NYSCEF result, caption, or document links. NYSCEF hCaptcha must be completed manually in the visible browser. If it remains or returns after one manual attempt, do not retry; stop recon (Ctrl+C). Interactive recon checks for a still-visible hCaptcha after confirmation and stops without saving result/case captures. The handdowns site's Cloudflare check may run automatically without a checkbox; wait for the page and task to resume. If it remains on “Performing security verification”, stop the task and try the site in Chrome or Edge, or contact NY Courts support.

3. **Run the app from source**
   ```bat
   python -m bpm_court_autoscan.app
   ```
   The app makes no network request on launch. Cached month keys are loaded from
   local state; selecting a cached month displays its documents without a
   network request. Select an assigned court and click **Connect** to retrieve
   live months and background document listings. If the app browser closes
   before the month list loads, Connect reports **Failed — Retry**.
   In **Settings**, choose installed Google Chrome or Microsoft Edge. Browser
   automation uses a fresh, app-managed context and does not reuse your everyday
   browser's cookies or saved session. Cloudflare may still require verification.
   Click **Open Site** beside **Load** to open the selected month in the selected browser.
   Click **Open Court Sites** to open the handdowns page and NYSCEF CaseSearch in your default browser.

4. **Collect (Scan first)**
   - Pick **New York — AD2 (NYSCEF)** from Assigned Court.
   - Pick a month and click **Load**.
   - Select one or more motion-list/decision rows, then click **Start Scan**. Cached rows are resolved from the saved month state; at least one row is required unless using the manual docket-list workflow.
   - Review hits in the right-hand **Hit-List** and inspect full captions/brief titles in the detail strip.
   - Downloaded briefs remain in the configured local output folder; AutoScan does not copy them to a team share.
   - If NYSCEF hCaptcha appears, complete it manually in the visible browser. If it remains or reappears, or a post-submit challenge clears without a confirmed result, the scan stops and leaves the docket retryable; inspect the page manually before starting another scan. AutoScan does not reload or resubmit after manual verification. The handdowns site's Cloudflare check may run automatically without a checkbox; wait for the page to load. If it stays on “Performing security verification”, stop the task and try the site in Chrome or Edge, or contact NY Courts support.

5. **Download**
   - Select 5 dockets in the Hit-List and click **Download Selected** (or click **Download All PDFs (N)**).
   - Check `output.dir` (default `BPMCourtAutoScan_Data\Manual Collect Download\New York` next to the exe) to confirm the brief PDFs were saved with their original filenames.

6. **Accuracy check**
   - Open the **Accuracy** tab, pick your manual results CSV (`docket,manual_result`) and the saved month state JSON, and click **Compare**.

7. **Build the Windows executable**
   Run `build_app.bat` (no administrator rights required; it creates `.venv` if needed, installs dependencies plus PyInstaller, and builds from `BPMCourtAutoScan.spec`), then launch:
   ```bat
   dist\BPMCourtAutoScan.exe
   ```
   Build outputs (`build/`, `dist/`) and the built copy under `bin/` are git-ignored. `BPMCourtAutoScan.spec` is tracked so `build_app.bat` gives reproducible builds for anyone who clones the repo. Release artifacts (`BPMCourtAutoScan.exe`) are attached to GitHub Releases rather than committed.

## Project guidance and handoff

- `AGENTS.md` contains shared instructions for AI coding agents and tools.
- `.github/copilot-instructions.md` and `CLAUDE.md` are tool-specific entry points.
- `docs/PROJECT_STATUS.md` is the rolling handoff and change history. Its
  Current handoff and newest dated entry record known state, changes, checks,
  and open verification.
- `docs/notes/BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md` is the requirements
  source of truth, not a change log. It is the prompt for recreating this
  application as a separate project.

When contributing manually or with an AI tool, update `docs/PROJECT_STATUS.md` so the
next person or tool can continue from verified facts rather than assumptions.

## CLI Usage

```bat
python -m bpm_court_autoscan.cli scan --config config/ny_ad2.yaml --month 2026-12 [--date 12-11-2026] [--rescan]
python -m bpm_court_autoscan.cli download --config config/ny_ad2.yaml --month 2026-12 [--docket 2023-01234 ...]
python -m bpm_court_autoscan.cli status --config config/ny_ad2.yaml --month 2026-12
```
