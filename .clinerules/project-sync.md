# Project Context & Cross-Tool Sync (`bpm_court_autoscan`)

- Canonical project rules live in `CLAUDE.md` and `AGENTS.md`. Read `CLAUDE.md` and the latest top entries of `docs/PROJECT_STATUS.md` before planning or editing code.
- Always run `git status --short` and check recent commits before assuming a task is done or pending.
- Keep `bpm_court_autoscan/gui/ny_workflow_guide.py` and `docs/PROJECT_STATUS.md` updated whenever scraping, path, or browser-session logic changes.
- Non-negotiables: exact 4 clean Chrome launch flags only, no `launch_persistent_context`, never delete `chrome_profile`, no CAPTCHA/hCaptcha bypasses, preserve exact PDF filenames and collision logging, keep pure modules free of PySide6.