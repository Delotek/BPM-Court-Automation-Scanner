"""Shared core utilities for BPM Court AutoScan.

This package holds court-agnostic, pure-Python modules used by more than
one court/county scraper. It must never import Playwright, PySide6, or
pypdf at module level (project rule 10).
"""