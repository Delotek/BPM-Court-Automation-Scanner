"""Core scan and download tests using a fake adapter (no browser, no network)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from bpm_court_autoscan.collect import download_hits, scan_month
from bpm_court_autoscan.motion_list import KIND_DECISION, KIND_MOTION_LIST, HandDown, MonthOption
from bpm_court_autoscan.ny_ad2 import InlinePdf
from bpm_court_autoscan.state import load_month_state
from bpm_court_autoscan.store import (
    COLLISION,
    DOWNLOADED,
    ERROR,
    HIT,
    NO_BRIEF,
    NOT_FOUND,
    SelectorNotVerified,
    read_later_check,
)


class FakeDownload:
    def __init__(self, suggested_filename: str, payload: bytes) -> None:
        self.suggested_filename = suggested_filename
        self._payload = payload

    def save_as(self, path: Path | str) -> None:
        Path(path).write_bytes(self._payload)


class FakeAdapter:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.search_calls: list[str] = []
        self.download_calls: list[str] = []
        self.current_docket: str = ""
        self.screenshots: list[Path] = []
        # Map docket -> behavior
        self.cases: dict[str, dict[str, Any]] = {
            "2023-0001": {
                "found": True,
                "caption": "Smith v. Jones",
                "briefs": [
                    ("Appellant's Brief", "brief_1.pdf", b"%PDF-1.4 brief1"),
                    ("Reply Brief", "brief_2.pdf", b"%PDF-1.4 brief2"),
                ],
            },
            "2023-0002": {
                "found": True,
                "caption": "Doe v. Roe",
                "briefs": [],
            },
            "2023-0003": {
                "found": False,
            },
            "2023-0004": {
                "raise": RuntimeError("Timeout loading NYSCEF case"),
            },
            "2023-0005": {
                "found": True,
                "caption": "Alpha v. Beta",
                "briefs": [
                    ("Respondent Brief", "alpha_brief.pdf", b"%PDF-1.4 alpha"),
                ],
            },
            "2023-0006": {
                "found": True,
                "caption": "Gamma v. Delta",
                "briefs": [
                    (
                        "Appellant's Brief",
                        "gamma_brief.pdf",
                        b"%PDF-1.4 gamma",
                        "inline",
                    ),
                ],
            },
        }

    def __enter__(self) -> FakeAdapter:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    def fetch_available_months(self) -> list[MonthOption]:
        return [MonthOption(label="DECEMBER 2026", year=2026, month=12, url="https://example.invalid")]

    def list_handdown_documents(self, month: MonthOption) -> list[HandDown]:
        return [
            HandDown(
                kind=KIND_MOTION_LIST,
                date="DECEMBER 11, 2026",
                date_iso="2026-12-11",
                filename="12-11-2026_MOTION_LIST.pdf",
                url="https://example.invalid/ml.pdf",
            ),
            HandDown(
                kind=KIND_DECISION,
                date="DECEMBER 10, 2026",
                date_iso="2026-12-10",
                filename="12-10-2026_DECISION.pdf",
                url="https://example.invalid/dec.pdf",
            ),
        ]

    def download_source_pdf(self, handdown: HandDown, dest_path: Path, rescan: bool = False) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(b"%PDF-1.4 dummy")
        return dest_path

    def search(self, docket: str) -> bool:
        self.search_calls.append(docket)
        self.current_docket = docket
        case = self.cases[docket]
        if "raise" in case:
            raise case["raise"]
        return bool(case.get("found"))

    def case_caption(self) -> str:
        return self.cases[self.current_docket].get("caption", "")

    def brief_documents(self) -> list[tuple[str, Any]]:
        briefs = self.cases[self.current_docket].get("briefs", [])
        return [
            (title, (fname, payload, mode) if mode else (fname, payload))
            for title, fname, payload, *mode in briefs
        ]

    def download(self, locator: Any, title: str = "") -> FakeDownload | InlinePdf:
        if len(locator) == 3:
            fname, payload, mode = locator
            self.download_calls.append(fname)
            if mode == "inline":
                return InlinePdf(data=payload, suggested_filename=fname)
            return FakeDownload(fname, payload)
        fname, payload = locator
        self.download_calls.append(fname)
        return FakeDownload(fname, payload)

    def take_screenshot(self, dest_path: Path) -> Path | None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(b"PNG")
        self.screenshots.append(dest_path)
        return dest_path


def _make_config(tmp_path: Path, verified: bool = True) -> dict[str, Any]:
    val = "a.link" if verified else "UNVERIFIED"
    return {
        "urls": {
            "handdowns": "https://example.invalid/handdowns",
            "case_search": "https://example.invalid/search",
        },
        "output": {
            "dir": str(tmp_path / "output"),
            "log_dir": str(tmp_path / "logs"),
            "subfolder": None,
        },
        "pause_seconds_between_dockets": 0,
        "selectors": {
            "handdowns": {
                "month_links": val,
                "motion_list_links": val,
                "decision_links": val,
                "calendar_heading": val,
            },
            "nyscef": {
                "case_search_input": val,
                "case_search_submit": val,
                "result_link": val,
                "document_link": val,
                "caption": val,
            },
        },
    }


def test_unverified_selectors_block_before_browser_launch(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, verified=False)
    with pytest.raises(SelectorNotVerified) as exc_scan:
        scan_month(cfg, "2026-12")
    assert exc_scan.value.group == "nyscef"
    assert exc_scan.value.missing_keys == [
        "case_search_input",
        "case_search_submit",
        "result_link",
        "caption",
        "document_link",
    ]

    with pytest.raises(SelectorNotVerified) as exc_dl:
        download_hits(cfg, "2026-12")
    assert exc_dl.value.group == "nyscef"


def test_scan_statuses_no_brief_download_resume_and_rescan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)

    pdf_texts = {
        "12-11-2026_MOTION_LIST.pdf": "2023-0001\n2023-0002\n2023-0003\n",
        "12-10-2026_DECISION.pdf": "2023-0004\n2023-0005\n",
    }
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: pdf_texts[Path(path).name],
    )

    summary = scan_month(cfg, "2026-12", adapter=adapter, download=False)
    assert summary.hits == 2
    assert summary.no_brief == 1
    assert summary.not_found == 1
    assert summary.errors == 1
    # Scan must NOT download any brief PDFs
    assert adapter.download_calls == []
    assert not list((tmp_path / "output").glob("*.pdf"))
    # Error took screenshot and logged to later_check.csv
    assert len(adapter.screenshots) == 1
    lc_rows = read_later_check(tmp_path / "logs")
    assert {r["status"] for r in lc_rows} == {NO_BRIEF, NOT_FOUND, ERROR}

    # Resume skips terminal results but retries the transient scan error.
    adapter.search_calls.clear()
    resume_summary = scan_month(cfg, "2026-12", adapter=adapter, rescan=False)
    assert resume_summary.skipped == 4
    assert adapter.search_calls == ["2023-0004"]

    # Re-scan reruns all dockets
    adapter.search_calls.clear()
    rescan_summary = scan_month(cfg, "2026-12", adapter=adapter, rescan=True)
    assert rescan_summary.skipped == 0
    assert len(adapter.search_calls) == 5


def test_captcha_pause_does_not_save_a_docket_error(tmp_path: Path) -> None:
    from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired

    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    adapter.cases["2023-0001"] = {"raise": HumanVerificationRequired()}

    summary = scan_month(
        cfg,
        "2026-12",
        manual_dockets=["2023-0001"],
        adapter=adapter,
        on_human_verification=lambda _docket, _is_complete: False,
    )

    assert summary.stopped is True
    assert summary.errors == 0
    assert "2023-0001" not in summary.state["results"]


def test_cloudflare_stop_during_source_download_keeps_document_retryable(
    tmp_path: Path,
) -> None:
    from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired
    from bpm_court_autoscan.store import DOC_NOT_SCANNED

    class ChallengeAdapter(FakeAdapter):
        def download_source_pdf(
            self, handdown: HandDown, dest_path: Path, rescan: bool = False
        ) -> Path:
            raise HumanVerificationRequired("Handdowns verification was stopped.")

    cfg = _make_config(tmp_path)
    adapter = ChallengeAdapter(tmp_path)
    month = MonthOption(
        label="DECEMBER 2026",
        year=2026,
        month=12,
        url="https://example.invalid",
    )
    documents = adapter.list_handdown_documents(month)
    summary = scan_month(
        cfg,
        "2026-12",
        selected_documents=documents[:1],
        adapter=adapter,
        on_human_verification=lambda _location, _is_complete: False,
    )

    assert summary.stopped is True
    assert summary.state["documents"][documents[0].filename]["status"] == DOC_NOT_SCANNED
    assert adapter.search_calls == []


def test_download_selected_and_collision_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: "2023-0001\n2023-0005\n",
    )
    scan_month(
        cfg,
        "2026-12",
        download=False,
        selected_documents=[
            HandDown("MOTION_LIST", "DECEMBER 11, 2026", "ml.pdf", "https://example.invalid/ml.pdf")
        ],
        adapter=adapter,
    )

    # Download ONLY 2023-0001
    dl_summary = download_hits(cfg, "2026-12", dockets=["2023-0001"], adapter=adapter)
    assert dl_summary.downloaded == 1
    assert dl_summary.files_saved == 2
    assert (tmp_path / "output" / "ml" / "brief_1.pdf").exists()
    assert (tmp_path / "output" / "ml" / "brief_2.pdf").exists()
    assert not (tmp_path / "output" / "ml" / "alpha_brief.pdf").exists()

    # Pre-create alpha_brief.pdf to trigger COLLISION without overwriting
    existing = tmp_path / "output" / "ml" / "alpha_brief.pdf"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_bytes(b"ORIGINAL_CONTENT")

    dl_collision = download_hits(cfg, "2026-12", dockets=["2023-0005"], adapter=adapter)
    assert dl_collision.collisions == 1
    assert existing.read_bytes() == b"ORIGINAL_CONTENT"
    lc_rows = read_later_check(tmp_path / "logs")
    assert any(r["docket"] == "2023-0005" and r["status"] == COLLISION for r in lc_rows)

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["done"]["2023-0001"] is True
    assert state["done"].get("2023-0005", False) is False


def test_cached_document_selection_scan_then_download_state_transitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GUI path: documents come from cached month state, not a live month fetch.

    Covers connect -> month select -> cached doc select -> scan -> Hit-List
    download state transitions: SCANNED document status, HIT result, later_check
    left clean for the hit, done flag set after download.
    """
    from bpm_court_autoscan.state import merge_document, save_month_state
    from bpm_court_autoscan.store import doc_scanned_status

    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)

    # Seed cached month state the way retrieve_all_months_documents does,
    # then select one cached document in the GUI.
    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    merge_document(
        state,
        {
            "kind": KIND_MOTION_LIST,
            "date": "DECEMBER 11, 2026",
            "date_iso": "2026-12-11",
            "filename": "12-11-2026_MOTION_LIST.pdf",
            "url": "https://example.invalid/ml.pdf",
        },
    )
    merge_document(
        state,
        {
            "kind": KIND_DECISION,
            "date": "DECEMBER 10, 2026",
            "date_iso": "2026-12-10",
            "filename": "12-10-2026_DECISION.pdf",
            "url": "https://example.invalid/dec.pdf",
        },
    )
    save_month_state(tmp_path / "logs" / "state", "2026-12", state)

    selected = [
        HandDown(
            kind=KIND_MOTION_LIST,
            date="DECEMBER 11, 2026",
            date_iso="2026-12-11",
            filename="12-11-2026_MOTION_LIST.pdf",
            url="https://example.invalid/ml.pdf",
        )
    ]
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: "2023-0001\n2023-0002\n",
    )

    summary = scan_month(cfg, "2026-12", download=False, selected_documents=selected, adapter=adapter)
    assert summary.hits == 1
    assert summary.no_brief == 1
    assert summary.not_found == 0
    assert summary.errors == 0
    assert adapter.search_calls == ["2023-0001", "2023-0002"]

    # Only the selected cached document was scanned; the other stayed untouched.
    assert adapter.download_calls == []  # scan never downloads briefs
    assert not list((tmp_path / "output").glob("*.pdf"))

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["documents"]["12-11-2026_MOTION_LIST.pdf"]["status"] == (
        doc_scanned_status(1)
    )
    assert state["documents"]["12-10-2026_DECISION.pdf"]["dockets"] == []
    assert state["results"]["2023-0001"]["status"] == HIT
    assert state["results"]["2023-0001"]["caption"] == "Smith v. Jones"
    assert state["results"]["2023-0002"]["status"] == NO_BRIEF
    assert state["done"].get("2023-0001", False) is False  # hit pending download

    # No later_check rows for the hit docket.
    hit_rows = [r for r in read_later_check(tmp_path / "logs") if r["docket"] == "2023-0001"]
    assert hit_rows == []

    # Download the hit via the Hit-List path and confirm the Done transition.
    dl_summary = download_hits(cfg, "2026-12", dockets=["2023-0001"], adapter=adapter)
    assert dl_summary.downloaded == 1
    assert dl_summary.files_saved == 2
    assert (
        tmp_path / "output" / "12-11-2026_MOTION_LIST" / "brief_1.pdf"
    ).exists()
    assert (
        tmp_path / "output" / "12-11-2026_MOTION_LIST" / "brief_2.pdf"
    ).exists()

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["done"]["2023-0001"] is True
    assert state["results"]["2023-0001"]["downloaded_files"] == [
        "brief_1.pdf",
        "brief_2.pdf",
    ]

    # Re-download of already-done hits targets nothing when dockets=None.
    dl_again = download_hits(cfg, "2026-12", adapter=adapter)
    assert dl_again.total_dockets == 0


def test_stop_stops_after_current_docket_and_saves_state(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    stop_event = threading.Event()

    orig_search = adapter.search

    def search_and_stop(docket: str) -> bool:
        res = orig_search(docket)
        stop_event.set()
        return res

    adapter.search = search_and_stop  # type: ignore[method-assign]

    summary = scan_month(
        cfg,
        "2026-12",
        manual_dockets=["2023-0001", "2023-0002", "2023-0003"],
        adapter=adapter,
        stop_event=stop_event,
    )
    assert summary.stopped is True
    assert adapter.search_calls == ["2023-0001"]

    # State saved after first docket; next scan resumes from 2023-0002
    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert "2023-0001" in state["results"]
    assert "2023-0002" not in state["results"]

    adapter.search = orig_search  # type: ignore[method-assign]
    adapter.search_calls.clear()
    resumed = scan_month(
        cfg,
        "2026-12",
        manual_dockets=["2023-0001", "2023-0002", "2023-0003"],
        adapter=adapter,
    )
    assert resumed.stopped is False
    assert resumed.skipped == 1
    assert adapter.search_calls == ["2023-0002", "2023-0003"]


def test_download_saves_inline_pdf_popup_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A popup-rendered PDF (InlinePdf) is written locally from its bytes."""
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: "2023-0006\n",
    )
    scan_month(
        cfg,
        "2026-12",
        download=False,
        selected_documents=[
            HandDown("MOTION_LIST", "DECEMBER 11, 2026", "ml.pdf", "https://example.invalid/ml.pdf")
        ],
        adapter=adapter,
    )

    dl_summary = download_hits(cfg, "2026-12", dockets=["2023-0006"], adapter=adapter)

    assert dl_summary.downloaded == 1
    assert dl_summary.files_saved == 1
    target = tmp_path / "output" / "ml" / "gamma_brief.pdf"
    assert target.exists()
    assert target.read_bytes() == b"%PDF-1.4 gamma"

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["done"]["2023-0006"] is True
    assert state["results"]["2023-0006"]["downloaded_files"] == ["gamma_brief.pdf"]


def test_download_routes_files_into_subfolder_per_source_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Briefs land flat in output/<source handdown stem>/ (no cases/<docket>/
    subfolders), keeping the server's suggested filenames, and the state
    records names only."""
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: "2023-0001\n",
    )
    scan_month(
        cfg,
        "2026-12",
        download=False,
        selected_documents=[
            HandDown("MOTION_LIST", "DECEMBER 11, 2026", "12-11-2026_MOTION_LIST.pdf",
                     "https://example.invalid/12-11-2026_MOTION_LIST.pdf")
        ],
        adapter=adapter,
    )

    dl_summary = download_hits(cfg, "2026-12", dockets=["2023-0001"], adapter=adapter)

    assert dl_summary.downloaded == 1
    assert dl_summary.files_saved == 2
    list_dir = tmp_path / "output" / "12-11-2026_MOTION_LIST"
    assert (list_dir / "brief_1.pdf").exists()
    assert (list_dir / "brief_2.pdf").exists()
    # Nothing was dropped flat in the output root itself.
    assert not list((tmp_path / "output").glob("*.pdf"))

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["results"]["2023-0001"]["downloaded_files"] == [
        "brief_1.pdf",
        "brief_2.pdf",
    ]
    assert state["results"]["2023-0001"]["source_doc"] == "12-11-2026_MOTION_LIST.pdf"


def test_manual_docket_downloads_land_in_output_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Manually entered dockets have no source handdown, so their briefs land
    flat in output/ itself (no cases/<docket>/ subfolders)."""
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)

    summary = scan_month(
        cfg,
        "2026-12",
        download=False,
        manual_dockets=["2023-0001"],
        adapter=adapter,
    )
    assert summary.hits == 1

    dl_summary = download_hits(cfg, "2026-12", dockets=["2023-0001"], adapter=adapter)
    assert dl_summary.downloaded == 1
    assert dl_summary.files_saved == 2
    assert (tmp_path / "output" / "brief_1.pdf").exists()
    assert (tmp_path / "output" / "brief_2.pdf").exists()

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["results"]["2023-0001"]["source_doc"] == "manual_docket_list"


def test_verification_cleared_retries_docket_once_then_resumes(tmp_path: Path) -> None:
    """A cleared hCaptcha retries the current docket once, then continues with
    the remaining queue in the same scan (auto-resume, no reload loop)."""
    from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired

    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    # First search raises (captcha appears), the retry succeeds, and the scan
    # moves on to the second docket normally.
    adapter.cases["2023-0001"] = {
        "raise_once": HumanVerificationRequired("captcha"),
        "found": True,
        "caption": "Smith v. Jones",
        "briefs": [("Appellant's Brief", "brief_1.pdf", b"%PDF-1.4 brief1")],
    }
    original_search = adapter.search
    raised: list[str] = []

    def flaky_search(docket: str) -> bool:
        case = adapter.cases[docket]
        marker = case.pop("raise_once", None)
        if marker is not None:
            # Record the call like FakeAdapter.search would, then raise so the
            # scan sees the captcha bounce on the first attempt only.
            adapter.search_calls.append(docket)
            adapter.current_docket = docket
            raised.append(docket)
            raise marker
        return original_search(docket)

    adapter.search = flaky_search  # type: ignore[method-assign]

    summary = scan_month(
        cfg,
        "2026-12",
        manual_dockets=["2023-0001", "2023-0002"],
        adapter=adapter,
        on_human_verification=lambda _docket, _is_complete: True,
    )

    assert raised == ["2023-0001"]
    # The docket was searched exactly twice (once raising, once the retry).
    assert adapter.search_calls.count("2023-0001") == 2
    assert summary.stopped is False
    assert summary.state["results"]["2023-0001"]["status"] == HIT
    # The queue continued past the retried docket.
    assert adapter.search_calls[-1] == "2023-0002"


def test_second_captcha_bounce_pauses_cleanly_without_looping(
    tmp_path: Path,
) -> None:
    """If the same docket bounces to hCaptcha again after the one retry, the
    scan pauses cleanly instead of looping forever."""
    from bpm_court_autoscan.collect import STOP_REASON_VERIFICATION
    from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired

    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    adapter.cases["2023-0001"] = {"raise": HumanVerificationRequired("captcha")}

    summary = scan_month(
        cfg,
        "2026-12",
        manual_dockets=["2023-0001", "2023-0002"],
        adapter=adapter,
        on_human_verification=lambda _docket, _is_complete: True,
    )

    # Retried at most once: exactly two search calls, then a clean pause.
    assert adapter.search_calls == ["2023-0001", "2023-0001"]
    assert summary.stopped is True
    assert summary.stop_reason == STOP_REASON_VERIFICATION
    assert summary.errors == 0
    assert "2023-0001" not in summary.state["results"]


def test_scan_processes_documents_strictly_sequentially(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Listing 1 is finished completely — every docket searched and its result
    saved to disk — before Listing 2's first docket is searched."""
    from bpm_court_autoscan.collect import random as collect_random
    from bpm_court_autoscan.state import load_month_state

    monkeypatch.setattr(collect_random, "uniform", lambda a, b: 0.0)

    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    state_dir = tmp_path / "logs" / "state"

    pdf_texts = {
        "12-11-2026_MOTION_LIST.pdf": "2023-0001\n2023-0002\n",
        "12-10-2026_DECISION.pdf": "2023-0003\n2023-0005\n",
    }
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: pdf_texts[Path(path).name],
    )

    orig_search = adapter.search
    searched: list[str] = []

    def search_and_verify_state(docket: str) -> bool:
        # Every previously searched docket must already be persisted on disk
        # before the next docket's search starts.
        state, _ = load_month_state(state_dir, "2026-12")
        for prior in searched:
            assert prior in state["results"], (
                f"{prior} result not saved before {docket} was searched"
            )
        searched.append(docket)
        return orig_search(docket)

    adapter.search = search_and_verify_state  # type: ignore[method-assign]

    summary = scan_month(
        cfg,
        "2026-12",
        selected_documents=adapter.list_handdown_documents(
            adapter.fetch_available_months()[0]
        ),
        adapter=adapter,
    )

    # All motion-list dockets ran before any decision docket.
    assert adapter.search_calls == ["2023-0001", "2023-0002", "2023-0003", "2023-0005"]
    # Results were stored in scan order.
    assert list(summary.state["results"].keys()) == [
        "2023-0001",
        "2023-0002",
        "2023-0003",
        "2023-0005",
    ]
    assert summary.hits == 2
    assert summary.no_brief == 1
    assert summary.not_found == 1
    assert summary.errors == 0


def test_error_docket_does_not_abort_remaining_dockets_in_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A docket that fails mid-listing is logged as ERROR in later_check.csv
    and the remaining dockets in the same document are still scanned."""
    from bpm_court_autoscan.collect import random as collect_random

    monkeypatch.setattr(collect_random, "uniform", lambda a, b: 0.0)

    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: "2023-0004\n2023-0001\n2023-0002\n",
    )

    summary = scan_month(
        cfg,
        "2026-12",
        selected_documents=[
            HandDown(
                "MOTION_LIST",
                "DECEMBER 11, 2026",
                "12-11-2026_MOTION_LIST.pdf",
                "https://example.invalid/12-11-2026_MOTION_LIST.pdf",
            )
        ],
        adapter=adapter,
    )

    # The failing docket did not stop the scan.
    assert adapter.search_calls == ["2023-0004", "2023-0001", "2023-0002"]
    assert summary.errors == 1
    assert summary.hits == 1
    assert summary.no_brief == 1
    assert summary.stopped is False
    assert adapter.screenshots  # failure evidence captured

    # ERROR went to later_check.csv, and the hit/no-brief results are intact.
    lc_rows = read_later_check(tmp_path / "logs")
    error_rows = [r for r in lc_rows if r["docket"] == "2023-0004"]
    assert error_rows and error_rows[0]["status"] == ERROR

    state, _ = load_month_state(tmp_path / "logs" / "state", "2026-12")
    assert state["results"]["2023-0001"]["status"] == HIT
    assert state["results"]["2023-0002"]["status"] == NO_BRIEF
    assert state["results"]["2023-0004"]["status"] == ERROR


class RefreshAdapter(FakeAdapter):
    """Fake adapter whose fetched listing can be changed between Connects."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.fetched: list[HandDown] | None = None
        self.raise_on_fetch: Exception | None = None

    def list_all_months_documents(self) -> dict[str, list[HandDown]]:
        if self.raise_on_fetch is not None:
            raise self.raise_on_fetch
        docs = self.fetched
        if docs is None:
            docs = self.list_handdown_documents(self.fetch_available_months()[0])
        return {"2026-12": list(docs)}


def test_connect_refresh_replaces_state_documents_and_preserves_progress(
    tmp_path: Path,
) -> None:
    """Connect replaces cached document entries with the fresh live listing:
    stale entries are dropped, surviving entries keep their status, and
    per-docket scan results and done flags are preserved."""
    from bpm_court_autoscan.collect import retrieve_all_months_documents
    from bpm_court_autoscan.state import merge_document, merge_scan_result, save_month_state

    cfg = _make_config(tmp_path)
    state_dir = tmp_path / "logs" / "state"

    # Seed prior cached state: one surviving doc (scanned) and one stale doc.
    state, _ = load_month_state(state_dir, "2026-12")
    merge_document(
        state,
        {
            "kind": KIND_MOTION_LIST,
            "date": "DECEMBER 11, 2026",
            "date_iso": "2026-12-11",
            "filename": "12-11-2026_MOTION_LIST.pdf",
            "url": "https://example.invalid/ml.pdf",
            "status": "SCANNED",
        },
    )
    merge_document(
        state,
        {
            "kind": KIND_DECISION,
            "date": "DECEMBER 1, 2026",
            "date_iso": "2026-12-01",
            "filename": "12-01-2026_STALE_DECISION.pdf",
            "url": "https://example.invalid/stale.pdf",
        },
    )
    merge_scan_result(state, "2023-0001", {"status": HIT, "caption": "Smith v. Jones"})
    state["done"]["2023-0001"] = True
    save_month_state(state_dir, "2026-12", state)

    # The fresh live listing only has the motion list (decision is gone).
    adapter = RefreshAdapter(tmp_path)
    adapter.fetched = [
        HandDown(
            kind=KIND_MOTION_LIST,
            date="DECEMBER 11, 2026",
            date_iso="2026-12-11",
            filename="12-11-2026_MOTION_LIST.pdf",
            url="https://example.invalid/ml.pdf",
        )
    ]
    logs: list[str] = []
    saved = retrieve_all_months_documents(
        cfg,
        adapter=adapter,
        on_log=logs.append,
    )

    assert "2026-12" in saved
    fresh_state, _ = load_month_state(state_dir, "2026-12")
    assert set(fresh_state["documents"]) == {"12-11-2026_MOTION_LIST.pdf"}
    assert (
        fresh_state["documents"]["12-11-2026_MOTION_LIST.pdf"]["status"] == "SCANNED"
    )
    # Stale entries were dropped from disk.
    assert "12-01-2026_STALE_DECISION.pdf" not in fresh_state["documents"]
    # Per-docket progress survived the refresh.
    assert fresh_state["results"]["2023-0001"]["status"] == HIT
    assert fresh_state["done"]["2023-0001"] is True
    # The drop was reported in the log.
    assert any("stale document" in msg for msg in logs)


def test_connect_refresh_clears_status_when_fetched_docs_lose_history(
    tmp_path: Path,
) -> None:
    """A document freshly fetched with no prior cached status starts as
    NOT_SCANNED even when the same month previously held scanned state."""
    from bpm_court_autoscan.collect import retrieve_all_months_documents
    from bpm_court_autoscan.state import merge_document, save_month_state
    from bpm_court_autoscan.store import DOC_NOT_SCANNED

    cfg = _make_config(tmp_path)
    state_dir = tmp_path / "logs" / "state"
    state, _ = load_month_state(state_dir, "2026-12")
    merge_document(
        state,
        {
            "kind": KIND_DECISION,
            "date": "DECEMBER 10, 2026",
            "date_iso": "2026-12-10",
            "filename": "12-10-2026_DECISION.pdf",
            "url": "https://example.invalid/dec.pdf",
            "status": "SCANNED",
        },
    )
    save_month_state(state_dir, "2026-12", state)

    # The motion list is new this refresh: no prior status exists for it.
    adapter = RefreshAdapter(tmp_path)
    logs: list[str] = []
    saved = retrieve_all_months_documents(cfg, adapter=adapter, on_log=logs.append)

    fresh_state = saved["2026-12"]
    assert fresh_state["documents"]["12-11-2026_MOTION_LIST.pdf"]["status"] == (
        DOC_NOT_SCANNED
    )


def test_connect_refresh_failure_leaves_state_files_untouched(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """If the live fetch raises, no state file is written or wiped."""
    from bpm_court_autoscan.collect import retrieve_all_months_documents
    from bpm_court_autoscan.state import merge_document, save_month_state

    cfg = _make_config(tmp_path)
    state_dir = tmp_path / "logs" / "state"
    state, _ = load_month_state(state_dir, "2026-12")
    merge_document(
        state,
        {
            "kind": KIND_MOTION_LIST,
            "date": "DECEMBER 11, 2026",
            "date_iso": "2026-12-11",
            "filename": "12-11-2026_MOTION_LIST.pdf",
            "url": "https://example.invalid/ml.pdf",
        },
    )
    save_month_state(state_dir, "2026-12", state)
    before = (state_dir / "NY_AD2_2026-12.json").read_bytes()

    adapter = RefreshAdapter(tmp_path)
    adapter.raise_on_fetch = RuntimeError("handdowns page failed to load")
    with pytest.raises(RuntimeError, match="handdowns page failed"):
        retrieve_all_months_documents(cfg, adapter=adapter)

    # Disk state is byte-identical to before the failed refresh.
    assert (state_dir / "NY_AD2_2026-12.json").read_bytes() == before


def test_output_dir_stays_pdf_only_after_scan_and_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The output dir holds PDFs only: no _state, _logs, JSON, CSV or txt
    files may appear anywhere under output_dir during scan or download."""
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    monkeypatch.setattr(
        "bpm_court_autoscan.collect.read_pdf_text",
        lambda path: "2023-0001\n2023-0002\n",
    )

    scan_month(
        cfg,
        "2026-12",
        selected_documents=[
            HandDown("MOTION_LIST", "DECEMBER 11, 2026", "12-11-2026_MOTION_LIST.pdf",
                     "https://example.invalid/12-11-2026_MOTION_LIST.pdf")
        ],
        adapter=adapter,
    )
    download_hits(cfg, "2026-12", dockets=["2023-0001"], adapter=adapter)

    output_dir = tmp_path / "output"
    assert output_dir.exists()
    strays = [
        p.relative_to(output_dir).as_posix()
        for p in output_dir.rglob("*")
        if p.suffix.lower() in {".json", ".csv", ".txt", ".log", ".png"}
        or p.name.startswith("_state")
        or p.name.startswith("_logs")
    ]
    assert strays == []
    pdfs = [p for p in output_dir.rglob("*") if p.suffix.lower() == ".pdf"]
    assert pdfs


def test_verification_callback_false_stops_scan_as_user_stop(
    tmp_path: Path,
) -> None:
    """A callback returning False (user cancelled / stopped) ends the scan
    without writing an error result for the docket."""
    cfg = _make_config(tmp_path)
    adapter = FakeAdapter(tmp_path)
    from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired

    adapter.cases["2023-0001"] = {"raise": HumanVerificationRequired("captcha")}

    summary = scan_month(
        cfg,
        "2026-12",
        manual_dockets=["2023-0001"],
        adapter=adapter,
        on_human_verification=lambda _docket, _is_complete: False,
    )

    assert summary.stopped is True
    assert summary.errors == 0
    assert "2023-0001" not in summary.state["results"]
