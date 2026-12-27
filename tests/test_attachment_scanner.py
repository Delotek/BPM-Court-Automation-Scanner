import fitz
from pathlib import Path
import tempfile
import os

from bpm_court_autoscan.include_exclude_process.pdf_cleaner import format_page_ranges, delete_pdf_pages_safe
from bpm_court_autoscan.include_exclude_process.attachment_scanner import detect_westlaw_page


def test_format_page_ranges():
    assert format_page_ranges([4, 7, 228, 229, 230]) == "4, 7, 228-230"


def test_westlaw_vs_inline():
    assert detect_westlaw_page("WESTLAW EDGE printout") is True
    assert detect_westlaw_page("see 2024 WL 3165319") is False
    assert detect_westlaw_page("LexisNexis opinion text") is False


def test_delete_protects_page1(tmp_path):
    p = tmp_path / "t.pdf"
    doc = fitz.open()
    for _ in range(5):
        doc.new_page()
    doc.save(str(p))
    doc.close()
    out = tmp_path / "out.pdf"
    n = delete_pdf_pages_safe(p, out, [1, 2, 3])
    # page 1 should not be deleted; pages 2,3 deleted
    d2 = fitz.open(str(out))
    assert d2.page_count == 3  # 5 - 2
    d2.close()
