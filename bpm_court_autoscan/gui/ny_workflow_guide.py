"""NY AD2 (NYSCEF) workflow guide dialog.

Content is transcribed from the NY Supreme - 2nd Dept Manual Download Job Aid
(.docx) and the live AutoScan rules in rules.py, docket_list.py,
motion_list.py and config/ny_ad2.yaml. Keep in sync: any change to NY AD2
scraping, matching rules, URLs or download handling must update this module
(and assets/ny_ad2_workflow_guide.html) in the same commit.
"""

from __future__ import annotations

import html
import tempfile
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

try:  # PySide6 QDialog may live in QtWidgets (6.x)
    from PySide6.QtWidgets import QDialog
except ImportError:  # pragma: no cover
    from PySide6.QtGui import QDialog  # type: ignore[no-redef]

from bpm_court_autoscan import default_output_dir
from bpm_court_autoscan.docket_list import DOCKET_PATTERN
from bpm_court_autoscan.gui.settings_dialog import (
    _avail_screen_rect,
    _keep_button_labels_visible,
    _scale_dialog_layouts,
)
from bpm_court_autoscan.rules import DEFAULT_EXCLUDE_ANY, DEFAULT_INCLUDE_ANY

GUIDE_HTML_PATH = Path(__file__).parent / "assets" / "ny_ad2_workflow_guide.html"
_GUIDE_RENDER_DIR = Path(tempfile.gettempdir()) / "bpm_court_autoscan_guide"
_DARK_CANVAS_BG = "#11161b"

JOB_AID_SOURCES = (
    ("Handdowns / motion lists", "https://www.nycourts.gov/courts/ad2/handdowns.shtml"),
    ("NYSCEF CaseSearch", "https://iapps.courts.state.ny.us/nyscef/CaseSearch"),
)
AUTOSCAN_OUTPUT_DIR = str(default_output_dir())

TARGET_DOCUMENTS = (
    (
        "BRIEFS",
        (
            "All kinds of Briefs",
            "Appellant/Petitioner Brief",
            "Appellee/Respondent Brief",
            "Appellant Reply Brief",
            "Amicus Brief",
            "Cross-Appellant Brief",
            "Supplemental Brief",
            "Anders Brief",
        ),
    ),
    (
        "PLEADINGS",
        (
            "Petition for Review",
            "Petition for Rehearing",
            "Petition for Writ of Mandamus",
            "Petition for Writ of Certiorari",
            "Petition for Writ of Habeas Corpus",
        ),
    ),
    (
        "MOTIONS",
        (
            "Motion for Rehearing",
            "Motion for Review",
            "Motion for Reconsideration",
        ),
    ),
)

STEPS = (
    (
        "Step 1 — Handdowns calendar and month selection",
        "The motion lists are available at "
        "https://www.nycourts.gov/courts/ad2/handdowns.shtml. "
        "Download the motion list from the link provided and proceed with "
        "collection accordingly. In AutoScan, select the New York — AD2 "
        "(NYSCEF) court, click Connect (this is the only button that fetches the "
        "handdowns month list; opening the app or selecting a court makes no "
        "request), then pick the assigned month and year. After Connect the "
        "dropdown stays at its Select Month & Year placeholder — the document "
        "table stays empty until a month is chosen. Every Connect refreshes "
        "the document listings for every available month over the same "
        "connected browser and REPLACES each month's stored entries with the "
        "freshly fetched listing in its per-month state file on disk — "
        "documents no longer on the live site are dropped from the cache "
        "(with a notice), while the per-document status of still-listed "
        "documents and all per-docket scan results and done flags are "
        "preserved, so later month selections open instantly from local "
        "storage. A month is marked complete when its listing request succeeds "
        "without error, regardless of how many motion or decision documents are "
        "found (a month may legitimately have only one kind or zero documents). "
        "If the refresh fails, no state file is touched and the previous cache "
        "remains. Choosing a month always loads from local storage and never "
        "opens a browser: a month saved on this computer shows its cached "
        "records immediately (with a notice if its background retrieval is "
        "incomplete), and a month with no saved listing shows a message asking "
        "you to connect and complete background retrieval first. When the app "
        "starts, the dropdown is also filled from the months already cached on "
        "this computer — again with no browser or network. Loading a month only "
        "lists handdown documents — no PDFs are downloaded at this stage.",
    ),
    (
        "Step 2 — Docket number extraction",
        "Using the calendar on the handdowns page, open the decision / motion "
        "list for the assigned day. Select specific dates/documents in the left "
        "table (multi-select with Ctrl+click / Shift+click), then click Scan & "
        "Download (Ctrl+R) — only the selected documents are scanned. The parser "
        "extracts, normalizes, and deduplicates docket numbers automatically "
        "while skipping non-docket rows. Docket numbers look "
        "like 2024-01234 (YYYY-NNNN). A row with no readable docket number is "
        "logged as an error for later check — never silently dropped. A PDF of "
        "scanned images with no readable text is also logged for later check.",
    ),
    (
        "Step 3 — NYSCEF case search and verification",
        "Search each docket at https://iapps.courts.state.ny.us/nyscef/CaseSearch. "
        "Before searching, select 'Appellate Division - 2nd Dept' under Narrow "
        "Your Results > County. Then click the search result whose Case # "
        "matches the searched docket to view the available documents — if no "
        "result matches, the docket is logged as NOT_FOUND for later check "
        "instead of opening a wrong case. After submitting the search, AutoScan "
        "waits for the Case Search Results page to actually render (the "
        "verified results table or a 'no cases found' message) before looking "
        "for the docket link — never a fixed sleep. Clicking the matching Case "
        "# link is followed by an explicit wait for the Document List page "
        "(document rows or the 'Return to Search Results' link) before any "
        "document is matched. NYSCEF embeds a hidden passive "
        "hCaptcha widget on the Case Search page; it is ignored and only a "
        "rendered, on-screen challenge counts. If NYSCEF shows a "
        "security-verification (CAPTCHA / Cloudflare) prompt, complete it "
        "yourself in the visible browser — AutoScan never bypasses or inspects "
        "challenge responses. It waits for the configured search form or "
        "result to become visible and, after verification clears, gives the "
        "NYSCEF result a bounded time to render without reloading or "
        "resubmitting the docket. The scan "
        "checks every second whether the challenge is gone (page title no "
        "longer shows captcha, no visible hCaptcha frame, and a NYSCEF search "
        "element is visible). When verification is confirmed the same docket "
        "is retried immediately once, without reloading; if a challenge "
        "reappears on that docket again the scan pauses cleanly instead of "
        "looping and leaves the docket retryable for the next run. "
        "AutoScan runs a real Google Chrome window through Playwright, the "
        "app's only browser automation engine, with a permanent browser "
        "profile stored "
        "under the app's chrome_profile folder (BPMCourtAutoScan_Data\\chrome_profile). The profile keeps Cloudflare "
        "clearance cookies between runs, and the browser window stays open "
        "after Connect until you click Disconnect or close the app so the "
        "session is not discarded — this does not guarantee that NYSCEF will "
        "accept verification. Searches are "
        "spaced by a randomized 3-8 second pause between dockets.",
    ),
    (
        "Step 4 — Document matching, original filenames and delivery",
        "Target PDFs are downloaded automatically, without popups. "
        "On the Document List, AutoScan inspects every document "
        "link case-insensitively against the full target list — all Briefs "
        "(Appellant/Petitioner, Appellee/Respondent, Appellant Reply, Amicus, "
        "Cross-Appellant, Supplemental, Anders, and common phrasings like "
        "'Brief for Appellant'), the PLEADINGS petitions, and the MOTIONS "
        "below. Rows marked '*** DELETED ***' are skipped, and 'Confirmation "
        "Notice' links in the Status column are never fetched. Each matched "
        "document is fetched with the page's own browser fetch over the "
        "logged-in session, so the request carries the browser's cookies and "
        "fingerprint — no separate download request leaves the browser. The "
        "fetch must return a body starting with the %PDF signature; if the "
        "in-page fetch is blocked, AutoScan falls back to clicking the "
        "document link and capturing the browser's native download (any tab "
        "opened by the click is closed, and a security challenge during the "
        "download pauses the scan cleanly for the user). Anything that still "
        "does not produce PDF bytes is logged as an error for that file and "
        "the queue continues. A non-2xx response logs the request URL, current "
        "page URL, HTTP status, content-type, server, CF-Ray, and the first "
        "500 bytes of the response body — a 403 is never assumed to be "
        "Cloudflare unless headers/body confirm it. AutoScan keeps the server's "
        "suggested filename "
        "verbatim — from the Content-Disposition header on the in-page path "
        "(both the quoted filename=\"...\" and the RFC 5987 "
        "filename*=UTF-8''... forms) or the browser's own download name on "
        "the fallback path — and never renames it. It falls back to "
        "<CASE_NUMBER>_<DOC_TITLE>.pdf only when the server gives no usable "
        "name (an empty name, a UUID, or a bare generic such as "
        "document/download/file). When the saved name already exists, the "
        "file is written as <name> (1).pdf, (2).pdf, ... with the number "
        "inserted before .pdf, so nothing is ever overwritten; the collision "
        "is logged as COLLISION for later check with both the original and "
        "saved names. Downloads from a handdown document land "
        "directly inside the source listing folder "
        "(output\\<source listing>\\, for example "
        "12-11-2026_MOTION_LIST\\<server filename>.pdf) — briefs are saved flat "
        "next to their source listing PDF, never in a cases\\<docket>\\ "
        "subfolder; manual docket downloads land in the output root "
        "(output\\<server filename>.pdf). The source listing PDF itself is saved "
        "at output\\<source listing>\\ next to its briefs. Downloaded briefs "
        "remain in the local output folder; "
        "AutoScan does not copy them to a team share. Manually collected "
        "documents continue to follow the separate SOP.",
    ),
)


def _render_live_guide_html(dest_html: Path) -> Path:
    """Copy the Dark App Docs HTML template and inject live Python runtime constants."""
    raw = GUIDE_HTML_PATH.read_text(encoding="utf-8")

    # Replace binding pills with live runtime values
    replacements = {
        '<span class="py-binding">DEFAULT_INCLUDE_ANY<span class="py-src">rules.py</span></span>': (
            f'<span class="inline-code">{html.escape(", ".join(DEFAULT_INCLUDE_ANY))}</span>'
        ),
        '<span class="py-binding">DEFAULT_EXCLUDE_ANY<span class="py-src">rules.py</span></span>': (
            f'<span class="inline-code">{html.escape(", ".join(DEFAULT_EXCLUDE_ANY))}</span>'
        ),
        '<span class="py-binding">DOCKET_PATTERN.pattern<span class="py-src">docket_list.py</span></span>': (
            f'<span class="inline-code">{html.escape(DOCKET_PATTERN.pattern)}</span>'
        ),
        '<span class="py-binding">default_output_dir()<span class="py-src">Settings</span></span>': (
            f'<span class="inline-code">{html.escape(AUTOSCAN_OUTPUT_DIR)}</span>'
        ),
        # Route external links through acceptNavigationRequest instead of popups
        'target="_blank"': "",
    }
    for token, value in replacements.items():
        raw = raw.replace(token, value)

    dest_html.write_text(raw, encoding="utf-8")
    return dest_html


class NYWorkflowGuideDialog(QDialog):
    """Embedded Dark App Docs HTML viewer for the NY AD2 (NYSCEF) Workflow Guide."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New York — AD2 (NYSCEF) Workflow Guide")
        self.setMinimumSize(640, 460)

        self._rendered_html: Path | None = None

        # QtWebEngine is imported lazily here (not at module import time) so the
        # app can start without pulling in PySide6.QtWebChannel, which the frozen
        # build (BPMCourtAutoScan.spec) excludes. Opening this dialog triggers
        # the import only when the user actually asks for the workflow guide.
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWebEngineWidgets import QWebEngineView

        class _GuideWebPage(QWebEnginePage):
            """Opens external http/https links in the user's default browser."""

            def acceptNavigationRequest(
                self,
                url: QUrl,
                nav_type: QWebEnginePage.NavigationType,
                is_main_frame: bool,
            ) -> bool:
                if (
                    nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                    and url.scheme() in ("http", "https")
                ):
                    QDesktopServices.openUrl(url)
                    return False
                return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        avail = _avail_screen_rect(self)
        initial_width = 920
        initial_height = 660
        if avail is not None:
            initial_width = max(640, min(940, int(avail.width() * 0.68)))
            initial_height = max(460, min(680, int(avail.height() * 0.76)))
        self.resize(initial_width, initial_height)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)

        # Embedded browser view (dark base color prevents initial white flash)
        self._view = QWebEngineView(self)
        self._view.setStyleSheet(
            f"QWebEngineView {{ background-color: {_DARK_CANVAS_BG}; "
            f"border: 1px solid #2a3441; }}"
        )
        self._page = _GuideWebPage(self._view)
        self._page.setBackgroundColor(QColor(_DARK_CANVAS_BG))
        self._page.pdfPrintingFinished.connect(self._on_pdf_saved)
        self._view.setPage(self._page)
        outer.addWidget(self._view, stretch=1)

        # Bottom action row
        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        note = QLabel("Synced with Job Aid & live AutoScan rules")
        note.setObjectName("SecondaryLabel")
        button_row.addWidget(note)
        button_row.addStretch()

        self._open_browser_btn = QPushButton("Open in Browser")
        self._open_browser_btn.clicked.connect(self._open_in_browser)
        button_row.addWidget(self._open_browser_btn)

        self._export_pdf_btn = QPushButton("Export PDF...")
        self._export_pdf_btn.clicked.connect(self._export_pdf)
        button_row.addWidget(self._export_pdf_btn)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        button_row.addWidget(close_btn)
        outer.addLayout(button_row)

        self._load_html()

        _scale_dialog_layouts(self)
        _keep_button_labels_visible(self)

    def _load_html(self) -> None:
        if not GUIDE_HTML_PATH.is_file():
            missing = html.escape(str(GUIDE_HTML_PATH))
            self._open_browser_btn.setEnabled(False)
            self._export_pdf_btn.setEnabled(False)
            self._view.setHtml(
                f"<body style='background:{_DARK_CANVAS_BG};color:#e2e8f0;"
                f"font-family:Segoe UI,sans-serif;padding:32px;margin:0;'>"
                f"<h2 style='color:#f8fafc;margin:0 0 12px 0;'>"
                f"Workflow Guide HTML Not Found</h2>"
                f"<p style='color:#cbd5e1;margin:0 0 12px 0;'>"
                f"Save your guide HTML file to:</p>"
                f"<pre style='background:#1f2730;border:1px solid #2f3a47;"
                f"color:#6ee7b7;padding:12px 14px;border-radius:8px;"
                f"overflow-x:auto;'>{missing}</pre></body>"
            )
            return

        _GUIDE_RENDER_DIR.mkdir(parents=True, exist_ok=True)
        dest = _GUIDE_RENDER_DIR / "ny_ad2_workflow_guide.html"
        self._rendered_html = _render_live_guide_html(dest)
        self._open_browser_btn.setEnabled(True)
        self._export_pdf_btn.setEnabled(True)
        self._view.load(QUrl.fromLocalFile(str(self._rendered_html)))

    def _open_in_browser(self) -> None:
        if self._rendered_html is not None and self._rendered_html.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._rendered_html)))

    def _export_pdf(self) -> None:
        if self._rendered_html is None:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Export NY Workflow Guide as PDF",
            "NY_AD2_Workflow_Guide.pdf",
            "PDF Files (*.pdf)",
        )
        if not dest:
            return
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"
        self._page.printToPdf(dest)

    def _on_pdf_saved(self, file_path: str, success: bool) -> None:
        if success:
            QMessageBox.information(self, "PDF Exported", f"Saved guide to:\n{file_path}")
        else:
            QMessageBox.warning(
                self, "PDF Export Failed", f"Could not save PDF to:\n{file_path}"
            )