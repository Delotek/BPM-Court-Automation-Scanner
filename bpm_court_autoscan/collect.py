"""Shared core collection workflows called by both the GUI and the CLI."""

from __future__ import annotations

import random
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

from bpm_court_autoscan.motion_list import (
    KIND_DECISION,
    KIND_MOTION_LIST,
    CaseEntry,
    HandDown,
    MonthOption,
    extract_case_entries,
    parse_month_label,
    read_pdf_text,
)
from bpm_court_autoscan.ny_ad2 import (
    HumanVerificationRequired,
    InlinePdf,
    NYAD2Adapter,
)
from bpm_court_autoscan.state import (
    atomic_write_bytes,
    is_docket_scanned,
    load_month_state,
    merge_document,
    merge_scan_result,
    recompute_document_statuses,
    save_month_state,
    set_docket_done,
    set_retrieval,
)
from bpm_court_autoscan import ny_ad2_chrome_profile_dir
from bpm_court_autoscan.store import (
    sanitize_filename as store_sanitize_filename,
    COLLISION,
    DOC_ERROR,
    DOC_NOT_SCANNED,
    DOC_PARTIAL,
    DOC_SCANNING,
    DOWNLOADED,
    ERROR,
    HIT,
    NO_BRIEF,
    NOT_FOUND,
    append_download_log,
    append_later_check,
    check_verified_selectors,
    ensure_dirs,
    make_run_id,
    unique_target,
    utc_now_iso,
)

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int, str], None]
StatusCallback = Callable[[str], None]
StateCallback = Callable[[dict[str, Any]], None]
VerificationCallback = Callable[[str, Callable[[], bool]], bool]


STOP_REASON_USER = "user"
STOP_REASON_VERIFICATION = "verification"


@dataclass
class ScanSummary:
    """Result summary for scan_month()."""

    month_key: str
    total_dockets: int = 0
    hits: int = 0
    no_brief: int = 0
    not_found: int = 0
    errors: int = 0
    skipped: int = 0
    downloaded: int = 0
    collisions: int = 0
    files_saved: int = 0
    stopped: bool = False
    stop_reason: str = ""
    state: dict[str, Any] = field(default_factory=dict)


@dataclass
class DownloadSummary:
    """Result summary for download_hits()."""

    month_key: str
    run_id: str
    total_dockets: int = 0
    downloaded: int = 0
    collisions: int = 0
    errors: int = 0
    files_saved: int = 0
    stopped: bool = False
    stop_reason: str = ""
    state: dict[str, Any] = field(default_factory=dict)


def _emit(cb: Callable[..., None] | None, *args: Any) -> None:
    if cb is not None:
        cb(*args)


@contextmanager
def _adapter_context(
    adapter: Any | None,
    config: dict[str, Any],
    headless: bool,
    on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    on_log: LogCallback | None = None,
    on_verification_started: Callable[[str], None] | None = None,
    on_verification_cleared: Callable[[str], None] | None = None,
) -> Iterator[Any]:
    if adapter is not None:
        yield adapter
        return
    owned = NYAD2Adapter(
        config,
        headless=headless,
        on_human_verification=on_human_verification,
        on_log=on_log,
        on_verification_started=on_verification_started,
        on_verification_cleared=on_verification_cleared,
    )
    try:
        yield owned
    finally:
        owned.close()


def _listing_dest_dir(output_dir: Path, doc: Any) -> Path:
    """Return output_dir/<YYYY-MM-DD>_<LISTING_NAME>/ for a source document.

    The folder name comes from the server's original filename stem (e.g.
    12-11-2026_MOTION_LIST). Falls back to the sanitized date + kind when the
    filename cannot be sanitized.
    """
    try:
        return output_dir / store_sanitize_filename(Path(doc.filename).stem)
    except ValueError:
        fallback = (doc.date_iso or doc.date or "listing").replace("/", "-")
        return output_dir / store_sanitize_filename(fallback)


def _brief_dest_dir(output_dir: Path, source_stem: str, docket: str) -> Path:
    """Return output_dir/<source stem>/ for brief downloads (flat layout).

    Brief PDFs are saved directly in the same folder as the source listing PDF
    (e.g. output_dir/12-11-2026_MOTION_LIST/<server filename>.pdf) — no
    cases/<docket>/ subfolders. Falls back to output_dir/ when the source
    document is missing or its name cannot be sanitized.
    """
    if source_stem and source_stem != "manual_docket_list":
        try:
            listing_dir = store_sanitize_filename(source_stem)
            return output_dir / listing_dir
        except ValueError:
            pass
    return output_dir


def fetch_available_months(
    config: dict[str, Any],
    headless: bool = False,
    adapter: Any | None = None,
    on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    on_log: LogCallback | None = None,
    on_verification_started: Callable[[str], None] | None = None,
    on_verification_cleared: Callable[[str], None] | None = None,
) -> list[MonthOption]:
    """Fetch months from the live handdowns page, auto-discovering its links when needed."""
    with _adapter_context(
        adapter, config, headless, on_human_verification, on_log,
        on_verification_started, on_verification_cleared,
    ) as active_adapter:
        return active_adapter.fetch_available_months()


def list_month_documents(
    config: dict[str, Any],
    month: MonthOption,
    headless: bool = False,
    adapter: Any | None = None,
    on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    on_log: LogCallback | None = None,
    on_verification_started: Callable[[str], None] | None = None,
    on_verification_cleared: Callable[[str], None] | None = None,
) -> list[HandDown]:
    """List motion lists and decisions for a selected month."""
    with _adapter_context(
        adapter, config, headless, on_human_verification, on_log,
        on_verification_started, on_verification_cleared,
    ) as active_adapter:
        return active_adapter.list_handdown_documents(month)


def retrieve_all_months_documents(
    config: dict[str, Any],
    headless: bool = False,
    adapter: Any | None = None,
    stop_event: threading.Event | None = None,
    on_log: LogCallback | None = None,
    on_state_updated: StateCallback | None = None,
    on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    on_verification_started: Callable[[str], None] | None = None,
    on_verification_cleared: Callable[[str], None] | None = None,
) -> dict[str, dict[str, Any]]:
    """Refresh document listings for months and cache them.

    Opens the handdowns page once (one page load parses every month's calendar
    events), groups documents by month, and REPLACES each month's cached
    document entries with the freshly fetched listing — entries no longer on
    the live site are dropped from the state file. Per-document status is
    carried over for documents that are still listed, and existing per-docket
    scan results ("results") and done flags ("done") are preserved. Returns
    {month_key: state} for every month written. If fetching fails, no state
    file is touched. Each month's retrieval status is recorded incrementally
    via save_month_state() as it finishes, so months populate right away and
    no already-saved months are lost if the run is interrupted.

    Completeness: a month is marked complete when its listing request(s) succeed
    without error, regardless of how many motion or decision documents are found
    (a month may legitimately have only one kind or zero documents). An error
    status is set only when the request itself fails or raises. The retrieval
    metadata uses the existing state schema: status in ("complete", "incomplete",
    "failed"), retrieved_at timestamp, and error description.
    """
    _emit(on_log, "Refreshing court documents from live site...")
    paths = ensure_dirs(config)
    state_dir = paths["state_dir"]

    with _adapter_context(
        adapter, config, headless, on_human_verification, on_log,
        on_verification_started, on_verification_cleared,
    ) as active_adapter:
        from bpm_court_autoscan.browser_session import profile_busy

        with profile_busy(ny_ad2_chrome_profile_dir()):
            grouped = active_adapter.list_all_months_documents()

    saved: dict[str, dict[str, Any]] = {}
    for month_key, docs in grouped.items():
        if stop_event is not None and stop_event.is_set():
            _emit(on_log, "Background retrieval stopped before completion.")
            break
        state, state_notice = load_month_state(state_dir, month_key)
        if state_notice:
            _emit(on_log, state_notice)
        old_docs = state.get("documents", {})
        # Cache-hit skip: if a document from the live listing already has a
        # cached status, reuse it rather than re-setting; preserves existing
        # per-document status across refreshes without re-scanning.
        cached_status: dict[str, str] = {}
        for fname, fstatus in old_docs.items():
            cached_status[str(fname)] = fstatus.get("status", DOC_NOT_SCANNED)
        fresh_docs: dict[str, dict[str, Any]] = {}
        for doc in docs:
            fn = str(doc.filename)
            # If this doc was already cached, keep its cached status;
            # otherwise default to Not scanned.
            status = cached_status.get(fn, DOC_NOT_SCANNED)
            fresh_docs[fn] = {
                "kind": doc.kind,
                "date": doc.date,
                "date_iso": doc.date_iso,
                "filename": fn,
                "url": doc.url,
                "dockets": list(doc.dockets),
                "status": status,
            }
        # Old docs not in the live listing are dropped (state replacement).
        dropped = sorted(set(old_docs) - set(fresh_docs))
        state["documents"] = fresh_docs
        cached_kinds = {
            str(doc_entry.get("kind", ""))
            for doc_entry in state["documents"].values()
        }
        # Mark complete when the listing request succeeded without error.
        # A month may legitimately have only one type or zero documents.
        set_retrieval(state, "complete")
        state["last_updated"] = utc_now_iso()
        save_month_state(state_dir, month_key, state)
        saved[month_key] = state
        if dropped:
            _emit(
                on_log,
                f"Removed {len(dropped)} stale document(s) from {month_key}: "
                f"{', '.join(dropped)}.",
            )
        _emit(
            on_log,
            f"Cached {len(docs)} document(s) for {month_key} "
            f"({len(state['documents'])} total).",
        )
        _emit(on_state_updated, state)

    _emit(
        on_log,
        f"Background retrieval finished: {len(saved)} month(s) cached."
        if not (stop_event is not None and stop_event.is_set())
        else f"Background retrieval stopped: {len(saved)} month(s) cached.",
    )
    return saved


def _month_option_from_key(month_key: str, months: Sequence[MonthOption]) -> MonthOption:
    for opt in months:
        if opt.month_key == month_key:
            return opt
    year_str, mon_str = month_key.split("-")
    year, month = int(year_str), int(mon_str)
    for opt in months:
        if (opt.year, opt.month) == (year, month):
            return opt
    raise ValueError(f"Month {month_key} is not listed on the handdowns page.")


def scan_month(
    config: dict[str, Any],
    month_key: str,
    selected_documents: Sequence[HandDown] | None = None,
    manual_dockets: Sequence[str] | None = None,
    rescan: bool = False,
    headless: bool = False,
    adapter: Any | None = None,
    stop_event: threading.Event | None = None,
    on_log: LogCallback | None = None,
    on_progress: ProgressCallback | None = None,
    on_status: StatusCallback | None = None,
    on_state_updated: StateCallback | None = None,
    on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    download: bool = True,
    on_verification_started: Callable[[str], None] | None = None,
    on_verification_cleared: Callable[[str], None] | None = None,
) -> ScanSummary:
    """Scan selected handdown documents, all for the month (selected_documents=None), or manual dockets.

    When download=True (default), each HIT docket's matching brief PDFs are
    downloaded immediately as they are found, per docket, before moving to the
    next docket. Downloads use the server's suggested filename, preserve
    COLLISION handling, and respect stop checks between dockets and between
    each download. Pass download=False for scan-only behavior.
    """
    # Handdown events and NYSCEF result/document fields are discovered dynamically.
    if adapter is None:
        check_verified_selectors(
            config,
            "nyscef",
            required_keys=(
                "case_search_input",
                "case_search_submit",
                "result_link",
                "caption",
                "document_link",
            ),
        )

    paths = ensure_dirs(config)
    state, state_notice = load_month_state(paths["state_dir"], month_key)
    if state_notice:
        _emit(on_log, state_notice)
        _emit(on_status, state_notice)

    run_id = make_run_id()
    summary = ScanSummary(month_key=month_key, state=state)

    from bpm_court_autoscan.browser_session import profile_busy
    with profile_busy(ny_ad2_chrome_profile_dir()):
        with _adapter_context(
            adapter, config, headless, on_human_verification, on_log,
            on_verification_started, on_verification_cleared,
        ) as active_adapter:
            work_items: list[tuple[str, str, str, str]] = []  # (source_doc, source_date, docket, title)
    
            if manual_dockets is not None:
                # For manual_dockets with rescan=True, look up the docket's existing
                # source information from state so PDFs download to the correct folder.
                for docket in manual_dockets:
                    # Try to find source_doc from state["results"] first
                    existing_result = state.get("results", {}).get(docket, {})
                    source_doc = existing_result.get("source_doc", "")
                    source_date = existing_result.get("source_date", "")

                    # Fallback: search state["documents"] for a document that lists this docket
                    if not source_doc:
                        for fname, doc_info in state.get("documents", {}).items():
                            dockets_list = doc_info.get("dockets", [])
                            if docket in dockets_list:
                                source_doc = fname
                                source_date = doc_info.get("date", "")
                                break

                    # work_items tuple: (source_doc, source_date, docket, title)
                    work_items.append((source_doc or "manual_docket_list", source_date, docket, ""))
                _emit(on_log, f"Loaded {len(work_items)} dockets from testing list.")
            else:
                # selected_documents=None: load all (CLI backward compat)
                # selected_documents=[]: scan nothing (GUI selection-only per spec)
                if selected_documents is None:
                    _emit(on_status, f"Loading documents for {month_key}…")
                    available_months = active_adapter.fetch_available_months()
                    month_opt = _month_option_from_key(month_key, available_months)
                    docs_to_scan = active_adapter.list_handdown_documents(month_opt)
                else:
                    docs_to_scan = list(selected_documents)
    
                for doc in docs_to_scan:
                    merge_document(
                        state,
                        {
                            "kind": doc.kind,
                            "date": doc.date,
                            "date_iso": doc.date_iso,
                            "filename": doc.filename,
                            "url": doc.url,
                            "status": state["documents"].get(doc.filename, {}).get("status", DOC_NOT_SCANNED),
                        },
                    )
                save_month_state(paths["state_dir"], month_key, state)
                _emit(on_state_updated, state)
    
                for doc in docs_to_scan:
                    if stop_event and stop_event.is_set():
                        summary.stopped = True
                        summary.stop_reason = STOP_REASON_USER
                        _emit(on_status, "Scan stopped — state saved")
                        _emit(on_log, "Scan stopped — state saved.")
                        return summary
    
                    state["documents"][doc.filename]["status"] = DOC_SCANNING
                    _emit(on_state_updated, state)
                    _emit(on_status, f"Reading {doc.filename}…")
    
                    listing_dir = _listing_dest_dir(paths["output_dir"], doc)
                    pdf_dest = listing_dir / store_sanitize_filename(doc.filename)
                    try:
                        active_adapter.download_source_pdf(doc, pdf_dest, rescan=rescan)
                        text = read_pdf_text(pdf_dest)
                        entries: list[CaseEntry] = extract_case_entries(text)
                        dockets = [entry.docket for entry in entries]
                    except HumanVerificationRequired as exc:
                        state["documents"][doc.filename]["status"] = DOC_NOT_SCANNED
                        save_month_state(paths["state_dir"], month_key, state)
                        _emit(on_state_updated, state)
                        summary.stopped = True
                        summary.stop_reason = STOP_REASON_VERIFICATION
                        message = (
                            f"Scan stopped while waiting for verification on {doc.filename}; "
                            f"retry the scan after completing it. ({exc})"
                        )
                        _emit(on_status, message)
                        _emit(on_log, message)
                        return summary
                    except Exception as exc:
                        note = f"Failed to read source PDF {doc.filename}: {exc}"
                        state["documents"][doc.filename]["status"] = DOC_ERROR
                        append_later_check(paths["log_dir"], run_id, doc.filename, ERROR, note=note)
                        save_month_state(paths["state_dir"], month_key, state)
                        _emit(on_log, note)
                        _emit(on_state_updated, state)
                        continue
    
                    _emit(on_log, f"{len(dockets)} dockets read from {doc.filename}.")
                    if not dockets:
                        note = "no docket numbers read; the PDF may be scanned images, open it to check"
                        # Image-only PDFs: mark as PARTIAL (not ERROR) so they go to later_check.csv
                        # for manual review rather than being treated as read errors.
                        state["documents"][doc.filename]["status"] = DOC_PARTIAL
                        state["documents"][doc.filename]["dockets"] = []
                        append_later_check(paths["log_dir"], run_id, doc.filename, ERROR, note=note)
                        save_month_state(paths["state_dir"], month_key, state)
                        _emit(on_log, f"{doc.filename}: {note}")
                        _emit(on_state_updated, state)
                        continue
    
                    state["documents"][doc.filename]["dockets"] = list(dockets)
                    seen_in_doc: set[str] = set()
                    for entry in entries:
                        if entry.docket in seen_in_doc:
                            _emit(
                                on_log,
                                f"{doc.filename}: duplicate docket {entry.docket} "
                                "within document; searching it once.",
                            )
                            continue
                        seen_in_doc.add(entry.docket)
                        work_items.append(
                            (doc.filename, doc.date, entry.docket, entry.title)
                        )
    
            # Cross-document dedupe: a docket appearing in multiple list documents
            # is searched once, from its first source (spec step 4 - unique numbers).
            seen_dockets: set[str] = set()
            deduped_items: list[tuple[str, str, str, str]] = []
            for item in work_items:
                if item[2] in seen_dockets:
                    summary.skipped += 1
                    _emit(
                        on_log,
                        f"{item[0]}: docket {item[2]} already queued from an earlier "
                        "document; searching it once.",
                    )
                    continue
                seen_dockets.add(item[2])
                deduped_items.append(item)
            if len(deduped_items) < len(work_items):
                _emit(
                    on_log,
                    f"{len(work_items) - len(deduped_items)} duplicate docket(s) "
                    f"across documents skipped; {len(deduped_items)} unique dockets to scan.",
                )
            work_items = deduped_items
    
            summary.total_dockets = len(work_items)
            _emit(on_progress, 0, summary.total_dockets, "")
    
            verification_retried_docket: str | None = None
    
            # Index-driven loop (not `for`) so a verification retry can re-process
            # the same docket instead of advancing to the next one.
            index = 0
            while index < len(work_items):
                source_doc, source_date, docket, _title = work_items[index]
                if stop_event and stop_event.is_set():
                    summary.stopped = True
                    summary.stop_reason = STOP_REASON_USER
                    save_month_state(paths["state_dir"], month_key, state)
                    _emit(on_status, "Scan stopped — state saved")
                    _emit(on_log, "Scan stopped — state saved.")
                    break
    
                _emit(on_status, f"Scanning {index + 1} of {summary.total_dockets} dockets ({docket})…")
                _emit(on_progress, index, summary.total_dockets, docket)
    
                if not rescan and is_docket_scanned(state, docket):
                    summary.skipped += 1
                    _emit(on_log, f"{docket}: already scanned; skipped.")
                    _emit(on_progress, index + 1, summary.total_dockets, docket)
                    index += 1
                    continue
    
                try:
                    found = active_adapter.search(docket)
                    if not found:
                        result = {
                            "status": NOT_FOUND,
                            "titles": [],
                            "caption": "",
                            "brief_count": 0,
                            "source_doc": source_doc,
                            "source_date": source_date,
                            "note": "Case was not found on NYSCEF.",
                            "message": "No Records Found",
                        }
                        summary.not_found += 1
                        append_later_check(
                            paths["log_dir"],
                            run_id,
                            docket,
                            NOT_FOUND,
                            note="Case was not found on NYSCEF.",
                        )
                        _emit(on_log, f"[NO MATCH] {docket}: No Records Found")
                    else:
                        _emit(
                            on_status,
                            f"Extracting & verifying target documents ({docket})",
                        )
                        briefs = active_adapter.brief_documents()
                        caption = active_adapter.case_caption()
                        if not briefs:
                            result = {
                                "status": NO_BRIEF,
                                "titles": [],
                                "caption": caption,
                                "brief_count": 0,
                                "source_doc": source_doc,
                                "source_date": source_date,
                                "note": "No brief found on the case page.",
                                "message": "No BPM Documents Found",
                            }
                            summary.no_brief += 1
                            append_later_check(
                                paths["log_dir"],
                                run_id,
                                docket,
                                NO_BRIEF,
                                note="No brief found on the case page.",
                            )
                            _emit(on_log, f"[NO BPM] {docket}: No BPM Documents Found")
                        else:
                            titles = [title for title, _loc in briefs]
                            result = {
                                "status": HIT,
                                "titles": titles,
                                "caption": caption,
                                "brief_count": len(titles),
                                "source_doc": source_doc,
                                "source_date": source_date,
                                "note": "",
                            }
                            summary.hits += 1
                            _emit(
                                on_log,
                                f"{docket}: Found {len(titles)} brief document(s).",
                            )
                except HumanVerificationRequired as exc:
                    if on_human_verification is None:
                        raise
                    # Do not retry if Stop was requested — the user cancelled, so
                    # do not emit "verification cleared" or loop back to the same docket.
                    if stop_event is not None and stop_event.is_set():
                        raise
                    if verification_retried_docket == docket:
                        # Second captcha bounce on the same docket: pause cleanly
                        # instead of looping.
                        summary.stopped = True
                        summary.stop_reason = STOP_REASON_VERIFICATION
                        recompute_document_statuses(state)
                        save_month_state(paths["state_dir"], month_key, state)
                        message = (
                            f"Verification could not be confirmed at {docket} — {exc} "
                            "Scan paused; it will be retried next time."
                        )
                        _emit(on_status, message)
                        _emit(on_log, message)
                        break
                    # Retry the current docket at most once after verification
                    # cleared; a second bounce pauses the scan above.
                    verification_retried_docket = docket
                    _emit(
                        on_log,
                        f"{docket}: verification cleared — retrying this docket once.",
                    )
                    # Stay on this docket (do not advance index) and retry it now,
                    # without the inter-docket pause.
                    continue
                except Exception as exc:
                    shot_path = paths["screenshots_dir"] / f"scan_{docket}_{run_id}.png"
                    active_adapter.take_screenshot(shot_path)
                    err_note = f"Scan error: {exc}"
                    result = {
                        "status": ERROR,
                        "titles": [],
                        "caption": "",
                        "brief_count": 0,
                        "source_doc": source_doc,
                        "source_date": source_date,
                        "note": err_note,
                    }
                    summary.errors += 1
                    append_later_check(paths["log_dir"], run_id, docket, ERROR, note=err_note)
                    _emit(on_log, f"{docket}: Error during scan — {exc}")
    
                merge_scan_result(state, docket, result, rescan=rescan)
                recompute_document_statuses(state)
                save_month_state(paths["state_dir"], month_key, state)
                _emit(on_state_updated, state)
                _emit(on_progress, index + 1, summary.total_dockets, docket)
    
                # Inline per-docket download: download matching briefs immediately
                # as each HIT docket is found, before moving to the next docket.
                if (
                    download
                    and result.get("status") == HIT
                    and (rescan or not state.get("done", {}).get(docket, False))
                ):
                    _emit(on_status, f"Downloading verified target PDFs for {docket}…")
                    source_doc = str((result.get("source_doc") or "")).strip()
                    source_stem = Path(source_doc).stem if source_doc else ""
                    dest_path = _brief_dest_dir(paths["output_dir"], source_stem, docket)
                    dest_path.mkdir(parents=True, exist_ok=True)
    
                    saved_files: list[str] = []
                    collided_files: list[tuple[str, str]] = []
                    error_notes: list[str] = []
    
                    try:
                        # The case page is already open from search(); re-read `briefs`
                        # here so this block is always bound and matches line 951.
                        briefs = active_adapter.brief_documents()
                        if not briefs:
                            error_notes.append(
                                "No brief documents found on case page during inline download."
                            )
                        for title, locator in briefs:
                            if stop_event and stop_event.is_set():
                                summary.stopped = True
                                summary.stop_reason = STOP_REASON_USER
                                break
                            try:
                                dl_result = active_adapter.download(locator, title)
                                suggested = dl_result.suggested_filename
                                target = unique_target(dest_path, suggested)
                                suggested_safe = store_sanitize_filename(suggested)
                                if target.name != suggested_safe:
                                    collided_files.append((suggested, target.name))
                                if isinstance(dl_result, InlinePdf):
                                    atomic_write_bytes(target, dl_result.data)
                                else:
                                    dl_result.save_as(target)
                            except HumanVerificationRequired:
                                # A CAPTCHA/Cloudflare challenge is a manual-pause
                                # condition, not a per-file failure: propagate so
                                # the docket-level verification retry / pause applies.
                                raise
                            except Exception as exc:
                                # One bad document must not abort the rest of this
                                # docket or the queue: log the exact reason and
                                # continue with the remaining briefs.
                                error_notes.append(f"{title}: {exc}")
                                _emit(
                                    on_log,
                                    f"{docket}: Failed to download brief '{title}' — {exc}",
                                )
                                continue
                            try:
                                if not target.exists() or target.stat().st_size == 0:
                                    if target.exists():
                                        try:
                                            target.unlink()
                                        except OSError:
                                            pass
                                    error_notes.append(f"Empty (0-byte) file received for {suggested}.")
                                else:
                                    saved_files.append(target.name)
                            except Exception as exc:
                                # A failed write must not discard files already saved.
                                error_notes.append(f"{title}: failed to save {suggested} — {exc}")
                                _emit(
                                    on_log,
                                    f"{docket}: Failed to save brief '{title}' — {exc}",
                                )
                                continue
                            
                    except HumanVerificationRequired as exc:
                        # CAPTCHA/Cloudflare is a manual-pause condition, not a
                        # per-file failure: pause the queue after this docket.
                        summary.stopped = True
                        summary.stop_reason = STOP_REASON_VERIFICATION
                        save_month_state(paths["state_dir"], month_key, state)
                        _emit(
                            on_status,
                            f"Download paused at {docket} — verification required. "
                            f"Complete it and run again. ({exc})",
                        )
                        _emit(
                            on_log,
                            f"{docket}: verification required during download — queue paused.",
                        )
                        break
                    except Exception as exc:
                        shot_path = paths["screenshots_dir"] / f"download_{docket}_{run_id}.png"
                        try:
                            active_adapter.take_screenshot(shot_path)
                        except Exception:
                            pass
                        error_notes.append(str(exc))
    
                    if error_notes:
                        note = "; ".join(error_notes)
                        summary.errors += 1
                        append_download_log(
                            paths["log_dir"], run_id, docket, ERROR, files=saved_files, note=note
                        )
                        append_later_check(
                            paths["log_dir"], run_id, docket, ERROR, files=saved_files, note=note
                        )
                        _emit(on_log, f"{docket}: Download error — {note}")
                    elif collided_files:
                        note = (
                            "Target file(s) already exist; saved as (1), (2), … without overwriting: "
                            + ", ".join(f"{orig} → {saved}" for orig, saved in collided_files)
                        )
                        summary.collisions += 1
                        append_download_log(
                            paths["log_dir"],
                            run_id,
                            docket,
                            COLLISION,
                            files=[orig for orig, _ in collided_files],
                            note=note,
                        )
                        append_later_check(
                            paths["log_dir"],
                            run_id,
                            docket,
                            COLLISION,
                            files=[orig for orig, _ in collided_files],
                            note=note,
                        )
                        _emit(
                            on_log,
                            f"{docket}: File already exists — saved under (1)/(2) "
                            f"({', '.join(f'{o} → {s}' for o, s in collided_files)}).",
                        )
                    else:
                        summary.downloaded += 1
                        summary.files_saved += len(saved_files)
                        set_docket_done(
                            state,
                            docket,
                            True,
                            files=saved_files,
                            downloaded_at=utc_now_iso(),
                        )
                        append_download_log(
                            paths["log_dir"],
                            run_id,
                            docket,
                            DOWNLOADED,
                            files=saved_files,
                            note="All briefs saved.",
                        )
                        _emit(
                            on_log,
                            f"{docket}: Saved {len(saved_files)} PDF(s) ({', '.join(saved_files)}).",
                        )
                        _emit(
                            on_status,
                            f"Downloading verified target PDFs ({len(saved_files)} saved — before next case)",
                        )
    
                verification_retried_docket = None
                index += 1
    
                if index < len(work_items):
                    # Randomized 3-8s delay between dockets per spec, stop-aware
                    delay = random.uniform(3.0, 8.0)
                    _emit(on_log, f"Pause {delay:.1f}s before next docket.")
                    if stop_event and stop_event.wait(delay):
                        summary.stopped = True
                        summary.stop_reason = STOP_REASON_USER
                        save_month_state(paths["state_dir"], month_key, state)
                        _emit(on_status, "Scan stopped — state saved")
                        _emit(on_log, "Scan stopped — state saved.")
                        break

    if summary.stopped:
        if summary.stop_reason == STOP_REASON_VERIFICATION:
            total_hits = sum(
                1
                for item in state.get("results", {}).values()
                if item.get("status") == HIT
            )
            msg = (
                "Scan paused on verification: "
                f"{total_hits} matched case(s), "
                f"{summary.files_saved} PDF(s) saved so far. "
                "Complete the browser verification, then retry the scan."
            )
        elif summary.stop_reason == STOP_REASON_USER:
            total_hits = sum(
                1
                for item in state.get("results", {}).values()
                if item.get("status") == HIT
            )
            msg = (
                "Scan stopped by user: "
                f"{total_hits} matched case(s), "
                f"{summary.files_saved} PDF(s) saved so far."
            )
        else:
            msg = (
                f"Scan stopped: {summary.hits} matched case(s), "
                f"{summary.files_saved} PDF(s) saved, "
                f"{summary.errors} error(s)."
            )
    else:
        total_hits = sum(
            1 for item in state.get("results", {}).values() if item.get("status") == HIT
        )
        parts = [f"{total_hits} matched cases"]
        if download:
            parts.append(f"{summary.files_saved} PDF(s) saved")
            if summary.collisions:
                parts.append(f"{summary.collisions} collision(s) skipped")
        msg = "Scan finished. " + ", ".join(parts) + "."
    _emit(on_status, msg)
    _emit(on_log, msg)

    summary.state = state
    return summary


def download_hits(
    config: dict[str, Any],
    month_key: str,
    dockets: Sequence[str] | None = None,
    headless: bool = False,
    adapter: Any | None = None,
    stop_event: threading.Event | None = None,
    on_log: LogCallback | None = None,
    on_progress: ProgressCallback | None = None,
    on_status: StatusCallback | None = None,
    on_state_updated: StateCallback | None = None,
    on_human_verification: VerificationCallback | None = None,
    on_verification_started: Callable[[str], None] | None = None,
    on_verification_cleared: Callable[[str], None] | None = None,
) -> DownloadSummary:
    """Download brief PDFs for selected matched dockets (or all pending matches for the month)."""
    if adapter is None:
        check_verified_selectors(
            config,
            "nyscef",
            required_keys=(
                "case_search_input",
                "case_search_submit",
                "result_link",
                "caption",
                "document_link",
            ),
        )

    paths = ensure_dirs(config)
    state, state_notice = load_month_state(paths["state_dir"], month_key)
    if state_notice:
        _emit(on_log, state_notice)
        _emit(on_status, state_notice)

    run_id = make_run_id()
    results = state.get("results", {})
    done_map = state.get("done", {})

    if dockets is not None:
        target_dockets = [
            d for d in dockets if d in results and results[d].get("status") == HIT
        ]
    else:
        target_dockets = [
            d
            for d, info in results.items()
            if info.get("status") == HIT and not done_map.get(d, False)
        ]

    summary = DownloadSummary(
        month_key=month_key,
        run_id=run_id,
        total_dockets=len(target_dockets),
        state=state,
    )

    if not target_dockets:
        msg = "No brief matches selected or pending for download."
        _emit(on_status, msg)
        _emit(on_log, msg)
        return summary

    _emit(on_progress, 0, summary.total_dockets, "")

    with _adapter_context(
        adapter, config, headless, on_human_verification, on_log,
        on_verification_started, on_verification_cleared,
    ) as active_adapter:
        from bpm_court_autoscan.browser_session import profile_busy

        with profile_busy(ny_ad2_chrome_profile_dir()):
            for index, docket in enumerate(target_dockets):
                if stop_event and stop_event.is_set():
                    summary.stopped = True
                    summary.stop_reason = STOP_REASON_USER
                    save_month_state(paths["state_dir"], month_key, state)
                    _emit(on_status, "Download stopped — state saved")
                    _emit(on_log, "Download stopped — state saved.")
                    break

                _emit(
                    on_status,
                    f"Downloading {index + 1} of {summary.total_dockets} dockets ({docket})…",
                )
                _emit(on_progress, index, summary.total_dockets, docket)

                saved_files: list[str] = []
                collided_files: list[tuple[str, str]] = []
                error_notes: list[str] = []

                source_doc = str(
                    (results.get(docket) or {}).get("source_doc", "")
                ).strip()
                # Output layout (flat): output_dir/<source listing stem>/.
                # Manual dockets and legacy state without a source doc fall back
                # to output_dir/ itself.
                source_stem = Path(source_doc).stem if source_doc else ""
                dest_path = _brief_dest_dir(
                    paths["output_dir"], source_stem, docket
                )
                dest_path.mkdir(parents=True, exist_ok=True)

                try:
                    found = active_adapter.search(docket)
                    if not found:
                        error_notes.append("Case not found on NYSCEF during download.")
                    else:
                        briefs = active_adapter.brief_documents()
                        if not briefs:
                            error_notes.append("No brief documents found on case page during download.")
                        for title, locator in briefs:
                            try:
                                result = active_adapter.download(locator, title)
                                suggested = result.suggested_filename
                                target = unique_target(dest_path, suggested)
                                suggested_safe = store_sanitize_filename(suggested)
                                if target.name != suggested_safe:
                                    collided_files.append((suggested, target.name))
                                if isinstance(result, InlinePdf):
                                    atomic_write_bytes(target, result.data)
                                else:
                                    result.save_as(target)
                                if not target.exists() or target.stat().st_size == 0:
                                    if target.exists():
                                        try:
                                            target.unlink()
                                        except OSError:
                                            pass
                                    error_notes.append(f"Empty (0-byte) file received for {suggested}.")
                                else:
                                    saved_files.append(target.name)
                            except HumanVerificationRequired:
                                # A CAPTCHA/Cloudflare challenge is a manual-pause
                                # condition, not a per-file failure: propagate so
                                # the docket-level verification retry / pause applies.
                                raise
                            except Exception as exc:
                                # One bad document must not abort the rest of this
                                # docket or the queue: log the exact reason and
                                # continue with the remaining briefs.
                                error_notes.append(f"{title}: {exc}")
                                _emit(
                                    on_log,
                                    f"{docket}: Failed to download brief '{title}' — {exc}",
                                )
                                continue
                except Exception as exc:
                    shot_path = paths["screenshots_dir"] / f"download_{docket}_{run_id}.png"
                    active_adapter.take_screenshot(shot_path)
                    error_notes.append(str(exc))

                if error_notes:
                    note = "; ".join(error_notes)
                    summary.errors += 1
                    append_download_log(
                        paths["log_dir"], run_id, docket, ERROR, files=saved_files, note=note
                    )
                    append_later_check(
                        paths["log_dir"], run_id, docket, ERROR, files=saved_files, note=note
                    )
                    _emit(on_log, f"{docket}: Download error — {note}")
                elif collided_files:
                    note = (
                        "Target file(s) already exist; saved as (1), (2), … without overwriting: "
                        + ", ".join(f"{orig} → {saved}" for orig, saved in collided_files)
                    )
                    summary.collisions += 1
                    append_download_log(
                        paths["log_dir"],
                        run_id,
                        docket,
                        COLLISION,
                        files=[orig for orig, _ in collided_files],
                        note=note,
                    )
                    append_later_check(
                        paths["log_dir"],
                        run_id,
                        docket,
                        COLLISION,
                        files=[orig for orig, _ in collided_files],
                        note=note,
                    )
                    _emit(
                        on_log,
                        f"{docket}: File already exists — saved under (1)/(2) "
                        f"({', '.join(f'{o} → {s}' for o, s in collided_files)}).",
                    )
                else:
                    summary.downloaded += 1
                    summary.files_saved += len(saved_files)
                    set_docket_done(
                        state,
                        docket,
                        True,
                        files=saved_files,
                        downloaded_at=utc_now_iso(),
                    )
                    append_download_log(
                        paths["log_dir"],
                        run_id,
                        docket,
                        DOWNLOADED,
                        files=saved_files,
                        note="All briefs saved.",
                    )
                    _emit(
                        on_log,
                        f"{docket}: Saved {len(saved_files)} PDF(s) ({', '.join(saved_files)}).",
                    )

                save_month_state(paths["state_dir"], month_key, state)
                _emit(on_state_updated, state)
                _emit(on_progress, index + 1, summary.total_dockets, docket)

    if not summary.stopped:
        msg = (
            f"Download finished. {summary.downloaded} docket(s) saved "
            f"({summary.files_saved} PDF(s))."
        )
        _emit(on_status, msg)
        _emit(on_log, msg)

    summary.state = state
    return summary


def resolve_month_key_from_input(label_or_key: str) -> str:
    """Normalize either '2026-12' or 'DECEMBER 2026' into 'YYYY-MM'."""
    text = label_or_key.strip()
    if len(text) == 7 and text[4] == "-" and text[:4].isdigit() and text[5:].isdigit():
        return text
    year, month = parse_month_label(text)
    return f"{year:04d}-{month:02d}"
