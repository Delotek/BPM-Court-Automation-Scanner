"""QThread background worker wrapping collect.py so the UI never freezes."""

from __future__ import annotations

import queue
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Sequence

from PySide6.QtCore import QThread, QUrl, Signal, Slot

from bpm_court_autoscan import collect
from bpm_court_autoscan.include_exclude_process.folder_verifier import (
    move_between_categories,
    verify_output_folder,
)
from bpm_court_autoscan.include_exclude_process.lexis_browser import (
    FixedPortCDPBrowserSession,
    collect_lexis_snapshot,
    wait_for_lexis_ready,
)
from bpm_court_autoscan.include_exclude_process.lexis_profile import (
    DEFAULT_LEXIS_PORT,
    lexis_profile_dir,
)
from bpm_court_autoscan.include_exclude_process.pipeline import run_auto_process
from bpm_court_autoscan.motion_list import HandDown, MonthOption
from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired, NYAD2Adapter
from bpm_court_autoscan.store import SelectorNotVerified, get_file_logger

VERIFICATION_TIMEOUT_SECONDS: float | None = None  # Wait indefinitely until solved or stopped

BROWSER_CLOSED_MESSAGE = "Failed to connect: browser was closed while connecting."


def _run_verification_wait(
    stop_event: threading.Event,
    emit_log: Callable[[str], None],
    location: str,
    is_complete: Callable[[], bool],
) -> bool:
    """Shared manual-verification wait with clean logging on entry and cancel.

    Polls ``is_complete`` every 0.25 s. Logs when the wait starts (so the
    user knows the task is paused on manual verification and how to cancel)
    and when the user-requested stop ends it — the wait itself stays
    indefinite until the challenge clears or Stop is pressed.
    """
    deadline = (
        None
        if VERIFICATION_TIMEOUT_SECONDS is None
        else time.monotonic() + VERIFICATION_TIMEOUT_SECONDS
    )
    emit_log(
        f"Manual verification required on {location} — complete it in the "
        "visible browser window; the task resumes automatically. "
        "Press Stop to cancel."
    )
    while True:
        if is_complete():
            return True
        if stop_event.is_set():
            emit_log(f"Manual verification wait cancelled (stop requested) on {location}.")
            return False
        if deadline is not None and time.monotonic() >= deadline:
            raise HumanVerificationRequired(
                f"Verification timed out after {int(VERIFICATION_TIMEOUT_SECONDS) // 60} minutes "
                f"waiting for manual verification on {location}."
            )
        stop_event.wait(0.25)  # 0.25s poll

_CLOSE_SHAPED_ERROR_NAMES = {"TargetClosedError"}


def _is_close_shaped(exc: Exception, page: Any = None) -> bool:
    if type(exc).__name__ in _CLOSE_SHAPED_ERROR_NAMES:
        return True
    return page is not None and page.is_closed()


def describe_update_check_failure(exc: Exception) -> str:
    """Map an update-check exception to a short, user-facing reason."""
    import json
    import socket
    import urllib.error

    if isinstance(exc, urllib.error.HTTPError):
        status = exc.code
        if status == 404:
            return "No published release was found for this application."
        if status == 403:
            return "GitHub rate limit reached. Please try again later."
        return f"GitHub returned HTTP {status}."
    if isinstance(exc, (urllib.error.URLError, socket.timeout, TimeoutError)):
        reason = getattr(exc, "reason", None)
        if isinstance(exc, (socket.timeout, TimeoutError)) or isinstance(
            reason, (socket.timeout, TimeoutError)
        ):
            return "The connection to GitHub timed out. Check your internet connection."
        if isinstance(reason, ConnectionError):
            return "Could not reach GitHub. Check your internet connection."
        if isinstance(exc, urllib.error.URLError) and reason is not None:
            return f"Could not reach GitHub ({reason}). Check your internet connection."
        return "Could not reach GitHub. Check your internet connection."
    if isinstance(exc, json.JSONDecodeError):
        return "GitHub returned an unexpected response."
    return f"Update check failed ({type(exc).__name__})."


class UpdateCheckWorker(QThread):
    """Checks GitHub Releases for a newer app version off the UI thread."""

    update_available = Signal(object)  # emits updater.UpdateInfo
    up_to_date = Signal()
    failed = Signal(str)

    def __init__(self, current_version: str, parent: Any = None) -> None:
        super().__init__(parent)
        self._current_version = current_version

    def run(self) -> None:
        from bpm_court_autoscan import updater

        logger = get_file_logger("bpm_court_autoscan")
        try:
            info = updater.check_for_updates(current_version=self._current_version)
        except Exception as exc:
            logger.error("Update check exception: %s", traceback.format_exc())
            self.failed.emit(describe_update_check_failure(exc))
            return
        if info is None:
            self.up_to_date.emit()
        else:
            self.update_available.emit(info)


class UpdateDownloadWorker(QThread):
    """Downloads the new exe in the background with progress signals."""

    progress = Signal(int, int)  # bytes downloaded, total bytes (0 if unknown)
    status = Signal(str)
    download_finished = Signal(object)  # emits pathlib.Path of the new exe
    failed = Signal(str)

    def __init__(self, info: Any, dest_path: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._info = info
        self._dest_path = Path(dest_path)
        self.stop_event = threading.Event()

    def request_stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        from bpm_court_autoscan import updater

        logger = get_file_logger("bpm_court_autoscan")
        try:
            self.status.emit("Downloading update...")
            path = updater.download_asset(
                self._info.asset_url,
                self._dest_path,
                expected_size=self._info.asset_size,
                progress=lambda done, total: self.progress.emit(done, total),
                stop_event=self.stop_event,
            )
            self.status.emit("Verifying file...")
            actual = path.stat().st_size
            if self._info.asset_size and actual != self._info.asset_size:
                raise updater.UpdateDownloadError(
                    f"Downloaded file size mismatch: expected "
                    f"{self._info.asset_size} bytes, got {actual}"
                )
            if actual == 0:
                raise updater.UpdateDownloadError("Downloaded file is empty")
            self.status.emit("Ready to restart")
            self.download_finished.emit(path)
        except updater.DownloadCancelled:
            self.failed.emit("Download cancelled.")
        except Exception as exc:
            logger.error("Update download failed: %s", traceback.format_exc())
            self.failed.emit(str(exc))


class CollectorWorker(QThread):
    """Runs browser/collection tasks off the UI thread and forwards progress via Qt signals."""

    log_message = Signal(str)
    progress_updated = Signal(int, int, str)
    status_changed = Signal(str)
    state_updated = Signal(dict)
    verification_required = Signal(str)
    verification_cleared = Signal(str)
    finished_result = Signal(object)
    failed = Signal(str)

    def __init__(self, task_fn: Callable[[threading.Event], Any], parent: Any = None) -> None:
        super().__init__(parent)
        self._task_fn = task_fn
        self.stop_event = threading.Event()

    def request_stop(self) -> None:
        """Signal the running task to stop cleanly after the current docket."""
        self.stop_event.set()

    def wait_for_manual_verification(
        self, docket: str, is_complete: Callable[[], bool]
    ) -> bool:
        self.verification_required.emit(docket)
        cleared = _run_verification_wait(
            self.stop_event, self.log_message.emit, docket, is_complete
        )
        if cleared:
            self.verification_cleared.emit(docket)
        return cleared

    def run(self) -> None:
        try:
            result = self._task_fn(self.stop_event)
            self.finished_result.emit(result)
        except SelectorNotVerified as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            logger = get_file_logger("bpm_court_autoscan")
            logger.error("Worker exception: %s", traceback.format_exc())
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class MonthBrowserWorker(QThread):
    """Keeps a visible handdowns browser open at a selected calendar month."""

    log_message = Signal(str)
    opened = Signal(str)
    failed = Signal(str)
    verification_required = Signal(str)
    verification_cleared = Signal(str)

    def __init__(self, config: dict[str, Any], month: MonthOption, parent: Any = None) -> None:
        super().__init__(parent)
        self.config = config
        self.month = month
        self.stop_event = threading.Event()

    def request_stop(self) -> None:
        self.stop_event.set()

    def wait_for_manual_verification(
        self, location: str, is_complete: Callable[[], bool]
    ) -> bool:
        self.verification_required.emit(location)
        cleared = _run_verification_wait(
            self.stop_event, self.log_message.emit, location, is_complete
        )
        if cleared:
            self.verification_cleared.emit(location)
        return cleared

    def run(self) -> None:
        logger = get_file_logger("bpm_court_autoscan")
        adapter = NYAD2Adapter(
            self.config,
            headless=False,
            on_human_verification=self.wait_for_manual_verification,
            on_log=self.log_message.emit,
            on_verification_started=lambda kind: self.verification_required.emit(kind),
            on_verification_cleared=lambda kind: self.verification_cleared.emit(kind),
        )
        try:
            adapter.open()
            page = adapter._require_page()
            months = adapter.fetch_available_months()
            if page.is_closed():
                self.failed.emit(BROWSER_CLOSED_MESSAGE)
                return
            self.opened.emit(self.month.label)
            while not self.stop_event.wait(0.25):
                if page.is_closed():
                    break
        except Exception as exc:
            logger.error("MonthBrowserWorker exception: %s", traceback.format_exc())
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            adapter.close()


class ConnectBrowserWorker(QThread):
    """Fetch handdowns months and retain the visible browser until disconnected."""

    log_message = Signal(str)
    months_loaded = Signal(object)
    state_updated = Signal(dict)
    failed = Signal(str)
    browser_closed = Signal()
    verification_required = Signal(str)
    verification_cleared = Signal(str)
    open_court_site = Signal(str)
    retrieval_phase_changed = Signal(bool)  # True = retrieval running, False = idle connected

    def __init__(self, config: dict[str, Any], parent: Any = None) -> None:
        super().__init__(parent)
        self.config = config
        self.stop_event = threading.Event()
        self._connected = False
        self.adapter: NYAD2Adapter | None = None
        self._nav_queue: "queue.Queue[str]" = queue.Queue()
        self._retrieval_phase = False  # tracks whether retrieve_all_months_documents is active

    def request_disconnect(self) -> None:
        self.stop_event.set()

    def wait_for_manual_verification(
        self, location: str, is_complete: Callable[[], bool]
    ) -> bool:
        self.verification_required.emit(location)
        cleared = _run_verification_wait(
            self.stop_event, self.log_message.emit, location, is_complete
        )
        if cleared:
            self.verification_cleared.emit(location)
        return cleared

    def _get_retrieval_phase(self) -> bool:
        """Return the current retrieval phase state."""
        return self._retrieval_phase

    def _set_retrieval_phase(self, active: bool) -> None:
        """Set the retrieval phase state and emit the signal."""
        self._retrieval_phase = active
        self.retrieval_phase_changed.emit(active)

    def run(self) -> None:
        logger = get_file_logger("bpm_court_autoscan")
        adapter = NYAD2Adapter(
            self.config,
            headless=False,
            on_human_verification=self.wait_for_manual_verification,
            on_log=self.log_message.emit,
            on_verification_started=lambda kind: self.verification_required.emit(kind),
            on_verification_cleared=lambda kind: self.verification_cleared.emit(kind),
        )
        self.adapter = adapter
        page = None
        try:
            adapter.open()
            page = adapter._require_page()
            months = adapter.fetch_available_months()
            if page.is_closed():
                self.failed.emit(BROWSER_CLOSED_MESSAGE)
                retrieval_failed = True
            else:
                self.months_loaded.emit(months)
                self._set_retrieval_phase(True)
                try:
                    collect.retrieve_all_months_documents(
                        self.config,
                        adapter=adapter,
                        stop_event=self.stop_event,
                        on_log=self.log_message.emit,
                        on_state_updated=self.state_updated.emit,
                        on_human_verification=self.wait_for_manual_verification,
                    )
                except Exception as exc:
                    if not self.stop_event.is_set():
                        logger.error("ConnectBrowserWorker retrieval exception: %s", traceback.format_exc())
                        if _is_close_shaped(exc, page):
                            self.failed.emit(BROWSER_CLOSED_MESSAGE)
                        else:
                            self.failed.emit(f"{type(exc).__name__}: {exc}")
                finally:
                    self._set_retrieval_phase(False)
                    # Browser stays open during both months fetch and document retrieval.
                    # Only AFTER connect fetching finishes completely do we mark
                    # connected and terminate ONLY the connect browser PID.
                    self._connected = True
                    self.adapter.terminate_browser()
            # Run the stop-event polling loop regardless of early return.
            while not self.stop_event.wait(0.25):
                if page is not None and page.is_closed():
                    if self._connected:
                        break
                    self.browser_closed.emit()
                    break
        except Exception as exc:
            if not self.stop_event.is_set():
                if _is_close_shaped(exc, page):
                    self.failed.emit(BROWSER_CLOSED_MESSAGE)
                else:
                    logger.error("ConnectBrowserWorker exception: %s", traceback.format_exc())
                    self.failed.emit(f"{type(exc).__name__}: {exc}")
        # Process any pending navigation requests from the UI thread.
        # This runs in the worker thread's polling loop (0.25s interval),
        # so adapter.navigate_new_tab() executes on the correct thread.
        while not self._nav_queue.empty():
            try:
                url = self._nav_queue.get_nowait()
                if self.adapter is not None:
                    self.adapter.navigate_new_tab(url)
            except Exception as exc:
                logger.debug("Navigation error: %s", exc)


def make_fetch_months_worker(config: dict[str, Any], parent: Any = None) -> CollectorWorker:
    worker_ref: dict[str, CollectorWorker] = {}
    parent_ref = {"parent": parent}

    def _discover_month_links_inline(
        config: dict[str, Any],
        recon_out: Path,
        log_fn: Callable[[str], None],
        on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    ) -> bool:
        """Capture handdowns page elements through the shared adapter session.

        recon_ny.py is not bundled into the PyInstaller exe, so we replicate the
        handdowns-capture portion here — routed through NYAD2Adapter's warm,
        persistent chrome_profile context so no second cold browser or
        duplicate Chrome process is ever launched.
        """
        import json as _json

        try:
            handdowns_url = config.get("urls", {}).get(
                "handdowns", "https://www.nycourts.gov/courts/ad2/handdowns.shtml"
            )
            action_ms = int(config.get("timeouts_ms", {}).get("action", 15000))

            adapter = NYAD2Adapter(
                config,
                headless=False,
                on_human_verification=on_human_verification,
                on_log=log_fn,
            )
            try:
                adapter.open()
                page = adapter._require_page()
                adapter._open_handdowns_page(page, handdowns_url)
                # Bounded wait for the page to expose link elements (no fixed sleep).
                page.wait_for_selector("a[href]", timeout=action_ms)
                elements = page.evaluate(
                    """() => {
                        const items = [];
                        document.querySelectorAll('a, button, input, select').forEach((el) => {
                            items.push({
                                tag: el.tagName.toLowerCase(),
                                id: el.id || '',
                                name: el.getAttribute('name') || '',
                                type: el.getAttribute('type') || '',
                                className: el.className || '',
                                href: el.getAttribute('href') || '',
                                text: (el.innerText || el.value || '').trim().slice(0, 160),
                            });
                        });
                        return items;
                    }"""
                )
            finally:
                adapter.close()

            (recon_out / "handdowns_elements.json").write_text(
                _json.dumps(elements, indent=2), encoding="utf-8"
            )
            log_fn(f"Auto-recon: captured {len(elements)} elements from handdowns page")
            return True
        except Exception as exc:
            log_fn(f"Auto-recon failed: {exc}")
            return False

    def _discover_month_links(
        log_fn: Callable[[str], None],
        on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
    ) -> None:
        """Run read-only recon to report the live site's month_links selector.

        Config is never mutated at runtime; the discovered selector is logged
        as information only. If selectors in config/ny_ad2.yaml remain
        unverified, the fetch fails loudly with the actionable
        SelectorNotVerified message.
        """
        import json

        from bpm_court_autoscan.store import resolve_log_dir

        # Use a writable directory for recon output (log_dir is user-writable in both modes)
        recon_out = resolve_log_dir(config) / "recon" / "run_manual"
        recon_out.mkdir(parents=True, exist_ok=True)

        run_recon = False
        if not getattr(sys, "frozen", False):
            # Source mode: run recon_ny.py as a Python script subprocess.
            root = Path(__file__).resolve().parent.parent.parent
            recon_script = root / "tools" / "recon_ny.py"
            import subprocess
            try:
                result = subprocess.run(
                    [sys.executable, str(recon_script),
                     "--config", str(root / "config" / "ny_ad2.yaml"),
                     "--out", str(recon_out)],
                    capture_output=True,
                    text=True,
                    cwd=str(root),
                )
                if result.returncode != 0:
                    log_fn(f"Recon run failed: {result.stderr[:200]}")
                    return
                run_recon = True
            except Exception as exc:
                log_fn(f"Recon subprocess failed: {exc}")
                return
        else:
            # Frozen mode: recon_ny.py is not bundled into the PyInstaller exe,
            # so capture elements through the shared adapter session instead.
            try:
                run_recon = _discover_month_links_inline(
                    config, recon_out, log_fn, on_human_verification
                )
            except Exception as exc:
                log_fn(f"Auto-recon failed: {exc}")
                return

        if not run_recon:
            return

        # Read the captured elements to report the live site's Handdowns links.
        # Read-only: config is never mutated here. If selectors remain
        # unverified, the caller surfaces the actionable SelectorNotVerified
        # message telling the user to update config/ny_ad2.yaml manually.
        elements_file = recon_out / "handdowns_elements.json"
        if elements_file.exists():
            elements = json.loads(elements_file.read_text(encoding="utf-8"))
            handdowns_links = [
                el for el in elements
                if el["tag"] == "a"
                and el.get("href")
                and "Handdowns/" in el["href"]
            ]
            if handdowns_links:
                sample = handdowns_links[0].get("href", "")
                log_fn(
                    "Auto-recon: found Handdowns month links on the live site "
                    f"(sample href: {sample!r}). Update selectors.handdowns."
                    "month_links in config/ny_ad2.yaml if it does not already "
                    "match; config is not modified at runtime."
                )
            else:
                log_fn("Auto-recon: no Handdowns links found in elements")
        else:
            log_fn("Auto-recon: no elements captured")

    def _on_selector_not_verified(exc: SelectorNotVerified) -> None:
        """Log read-only recon diagnostics for the unverified selector, then fail loudly."""
        parent_obj = parent_ref["parent"]
        if parent_obj is not None and hasattr(parent_obj, "append_log"):
            log_fn = parent_obj.append_log
        else:
            log_fn = print
        log_fn("Selectors unverified — running read-only auto-recon for diagnostics…")
        _discover_month_links(log_fn, worker_ref["worker"].wait_for_manual_verification)
        # Fail loudly: config is never mutated at runtime, so retrying with
        # the same unverified config would just repeat the failure.
        raise exc

    def task(_stop: threading.Event) -> list[MonthOption]:
        worker = worker_ref.get("worker")
        if worker is None:
            raise RuntimeError("Worker not initialized")
        try:
            return collect.fetch_available_months(
                config,
                on_human_verification=worker.wait_for_manual_verification,
                on_log=worker.log_message.emit,
                on_verification_started=lambda kind: worker.verification_required.emit(kind),
                on_verification_cleared=lambda kind: worker.verification_cleared.emit(kind),
            )
        except SelectorNotVerified as exc:
            _on_selector_not_verified(exc)
            raise  # unreachable: _on_selector_not_verified always re-raises

    worker = CollectorWorker(task, parent=parent)
    worker_ref["worker"] = worker
    return worker


def make_month_browser_worker(
    config: dict[str, Any], month: MonthOption, parent: Any = None
) -> MonthBrowserWorker:
    return MonthBrowserWorker(config, month, parent=parent)


def make_load_documents_worker(
    config: dict[str, Any], month: MonthOption, parent: Any = None
) -> CollectorWorker:
    worker_ref: dict[str, CollectorWorker] = {}

    def task(_stop: threading.Event) -> list[HandDown]:
        worker = worker_ref["worker"]
        return collect.list_month_documents(
            config,
            month,
            on_human_verification=worker.wait_for_manual_verification,
            on_log=worker.log_message.emit,
            on_verification_started=lambda kind: worker.verification_required.emit(kind),
            on_verification_cleared=lambda kind: worker.verification_cleared.emit(kind),
        )

    worker = CollectorWorker(task, parent=parent)
    worker_ref["worker"] = worker
    return worker


def make_scan_worker(
    config: dict[str, Any],
    month_key: str,
    selected_documents: Sequence[HandDown] | None = None,
    manual_dockets: Sequence[str] | None = None,
    rescan: bool = False,
    parent: Any = None,
) -> CollectorWorker:
    worker_ref: dict[str, CollectorWorker] = {}

    def task(stop_event: threading.Event) -> collect.ScanSummary:
        w = worker_ref["worker"]
        return collect.scan_month(
            config=config,
            month_key=month_key,
            selected_documents=selected_documents,
            manual_dockets=manual_dockets,
            rescan=rescan,
            stop_event=stop_event,
            on_log=w.log_message.emit,
            on_progress=w.progress_updated.emit,
            on_status=w.status_changed.emit,
            on_state_updated=w.state_updated.emit,
            on_human_verification=w.wait_for_manual_verification,
            on_verification_started=lambda kind: w.verification_required.emit(kind),
            on_verification_cleared=lambda kind: w.verification_cleared.emit(kind),
        )

    worker = CollectorWorker(task, parent=parent)
    worker_ref["worker"] = worker
    return worker


def make_download_worker(
    config: dict[str, Any],
    month_key: str,
    dockets: Sequence[str] | None = None,
    parent: Any = None,
) -> CollectorWorker:
    worker_ref: dict[str, CollectorWorker] = {}

    def task(stop_event: threading.Event) -> collect.DownloadSummary:
        w = worker_ref["worker"]
        return collect.download_hits(
            config=config,
            month_key=month_key,
            dockets=dockets,
            stop_event=stop_event,
            on_log=w.log_message.emit,
            on_progress=w.progress_updated.emit,
            on_status=w.status_changed.emit,
            on_state_updated=w.state_updated.emit,
            on_human_verification=w.wait_for_manual_verification,
            on_verification_started=lambda kind: w.verification_required.emit(kind),
            on_verification_cleared=lambda kind: w.verification_cleared.emit(kind),
        )

    worker = CollectorWorker(task, parent=parent)
    worker_ref["worker"] = worker
    return worker


# ---------------------------------------------------------------------------
# Auto-Process workers (off the UI thread)
# ---------------------------------------------------------------------------

class LexisConnectWorker(QThread):
    """Launch/attach the isolated Lexis Chrome on port 9222 and open the site."""

    log_message = Signal(str, str)
    finished = Signal(object)  # emits the LexisState
    failed = Signal(str)

    def __init__(
        self,
        port: int = DEFAULT_LEXIS_PORT,
        profile_dir: Path | str | None = None,
        site_url: str = "https://advance.lexis.com",
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.port = port
        self.profile_dir = Path(profile_dir) if profile_dir else lexis_profile_dir()
        self.site_url = site_url
        self.stop_event = threading.Event()

    def request_stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        from bpm_court_autoscan.include_exclude_process.lexis_status import (
            LexisState,
        )

        log = lambda msg, level="INFO": self.log_message.emit(msg, level)
        session = None
        try:
            session = FixedPortCDPBrowserSession(
                port=self.port,
                profile_dir=self.profile_dir,
                channel="chrome",
                on_log=lambda msg: log(msg, "INFO"),
            )
            if session.context is None:
                if hasattr(session, "open"):
                    session.open()
                elif hasattr(session, "start"):
                    session.start()
                elif hasattr(session, "connect"):
                    session.connect()
                else:
                    session.__enter__()
        except Exception as exc:
            self.failed.emit(f"Could not start Lexis browser: {type(exc).__name__}: {exc}")
            return

        if self.stop_event.is_set():
            try:
                session.shutdown_client()
            except Exception:  # noqa: BLE001
                pass
            return

        page = None
        try:
            page = _select_lexis_page(session, self.site_url)
            if page is None:
                self.finished.emit(LexisState.NOT_CONNECTED)
                return
            state = wait_for_lexis_ready(
                page,
                timeout_s=None,  # Wait indefinitely until signed in, stopped, or browser closed
                is_stopped=self.stop_event.is_set,
                on_state=lambda st: log(f"Waiting for Lexis sign-in ({st.name})...", "INFO"),
            )
            if page.is_closed():
                self.failed.emit(BROWSER_CLOSED_MESSAGE)
                return
            self.finished.emit(state)
        except Exception as exc:  # noqa: BLE001
            if _is_close_shaped(exc, page) or "browser was closed" in str(exc).lower():
                self.failed.emit(BROWSER_CLOSED_MESSAGE)
            else:
                self.failed.emit(f"Lexis connection failed: {type(exc).__name__}: {exc}")
        finally:
            try:
                session.shutdown_client()
            except Exception:  # noqa: BLE001
                pass


def _select_lexis_page(
    session: FixedPortCDPBrowserSession,
    site_url: str = "https://advance.lexis.com",
):
    """Return the page showing Lexis (reuse an existing tab or navigate a blank one)."""
    if session.context is None:
        raise RuntimeError(
            "CDP browser session has no active context (session was not opened/connected)."
        )
    pages = [p for p in session.context.pages if not p.is_closed()]
    for page in pages:  # 1. reuse an existing Lexis tab
        try:
            url = (page.url or "").lower()
            if "lexis.com" in url or "lexisnexis.com" in url:
                try:
                    page.bring_to_front()
                except Exception:  # noqa: BLE001
                    pass
                return page
        except Exception:  # noqa: BLE001
            continue
    for page in pages:  # 2. reuse a blank / new-tab page
        try:
            url = (page.url or "").lower()
            if url in ("about:blank", "chrome://newtab/", "chrome://new-tab-page/", ""):
                page.goto(site_url, wait_until="domcontentloaded", timeout=30000)
                return page
        except Exception:  # noqa: BLE001
            continue
    # 3. last resort: open a new page.
    page = session.context.new_page()
    page.goto(site_url, wait_until="domcontentloaded", timeout=30000)
    return page


class LexisStatusWorker(QThread):
    """Poll the CDP port and classify the current Lexis state without mutating anything."""

    log_message = Signal(str, str)
    finished = Signal(object)  # emits the LexisState
    failed = Signal(str)

    def __init__(
        self,
        port: int = DEFAULT_LEXIS_PORT,
        profile_dir: Path | str | None = None,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.port = port
        self.profile_dir = Path(profile_dir) if profile_dir else lexis_profile_dir()
        self.stop_event = threading.Event()

    def request_stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        from bpm_court_autoscan.include_exclude_process.lexis_status import (
            LexisState,
            classify_lexis_state,
        )
        import urllib.request

        log = lambda msg, level="INFO": self.log_message.emit(msg, level)
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/json/version", timeout=2.0
            ) as resp:
                import json

                data = json.loads(resp.read().decode("utf-8", "replace"))
                browser = str(data.get("Browser", "")).lower()
                if not browser.startswith("chrome"):
                    self.finished.emit(LexisState.NOT_CONNECTED)
                    return
        except Exception:
            self.finished.emit(LexisState.NOT_CONNECTED)
            return

        if self.stop_event.is_set():
            return

        session = None
        try:
            session = FixedPortCDPBrowserSession(
                port=self.port,
                profile_dir=self.profile_dir,
                channel="chrome",
                on_log=lambda msg: log(msg, "INFO"),
            )
            if session.context is None:
                if hasattr(session, "open"):
                    session.open()
                elif hasattr(session, "start"):
                    session.start()
                elif hasattr(session, "connect"):
                    session.connect()
                else:
                    session.__enter__()
        except Exception as exc:
            self.failed.emit(f"Could not attach to Lexis browser: {type(exc).__name__}: {exc}")
            return

        try:
            page = _select_lexis_page(session)
            if page is None:
                self.finished.emit(LexisState.NOT_CONNECTED)
                return
            snapshot = collect_lexis_snapshot(page)
            state = classify_lexis_state(
                url=snapshot.get("url", ""),
                has_password_field=bool(snapshot.get("has_password_field")),
                has_ready_indicator=bool(snapshot.get("has_ready_indicator")),
                challenge_text=snapshot.get("challenge_text", ""),
            )
            self.finished.emit(state)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"Status check failed: {type(exc).__name__}: {exc}")
        finally:
            try:
                session.shutdown_client()
            except Exception:  # noqa: BLE001
                pass


class ProcessorWorker(QThread):
    """Run batch Auto-Process end-to-end off the UI thread."""

    progress = Signal(int, int, str)  # current, total, status_text
    log = Signal(str, str)
    item_processed = Signal(dict)  # per-PDF result record
    finished = Signal(object)  # emits the run report dict
    failed = Signal(str)

    def __init__(
        self,
        collected_dir: str,
        *,
        mode: str = "safe_copy",
        court_mode: str = "AUTO",
        delete_appendix: bool = True,
        clean_mode: bool = True,
        enable_lexis_dupla: bool = True,
        exclude_body_violations: bool = True,
        lexis_port: int = 9222,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.collected_dir = collected_dir
        self.mode = mode
        self.court_mode = court_mode
        self.delete_appendix = delete_appendix
        self.clean_mode = clean_mode
        self.enable_lexis_dupla = enable_lexis_dupla
        self.exclude_body_violations = exclude_body_violations
        self.lexis_port = lexis_port
        self.stop_event = threading.Event()

    def request_stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        lexis_session = None
        try:
            from bpm_court_autoscan.include_exclude_process.lexis_browser import (
                FixedPortCDPBrowserSession,
            )

            from bpm_court_autoscan.include_exclude_process.lexis_profile import (
                lexis_profile_dir,
            )

            session = FixedPortCDPBrowserSession(
                port=self.lexis_port,
                profile_dir=lexis_profile_dir(),
                channel="chrome",
                on_log=lambda msg: self.log.emit(msg, "INFO"),
            )
            # _launch_and_attach is deferred until .open(); calling it here
            # attaches to the already-running Lexis Chrome on port 9222.
            if session.context is None:
                session.open()
            assert session.context is not None, "lexis_session context is None after open()"
            lexis_session = session
            self.log.emit(
                f"[LEXIS] Attached to CDP http://127.0.0.1:{self.lexis_port}",
                "SUCCESS",
            )
        except Exception as exc:  # noqa: BLE001
            import traceback as _tb
            self.log.emit(f"[LEXIS ERROR] {type(exc).__name__}: {exc}", "ERROR")
            self.log.emit(_tb.format_exc(), "ERROR")
            lexis_session = None

        try:
            report = run_auto_process(
                self.collected_dir,
                mode=self.mode,
                court_mode=self.court_mode,
                delete_appendix=self.delete_appendix,
                clean_mode=self.clean_mode,
                enable_lexis_dupla=self.enable_lexis_dupla,
                exclude_body_violations=self.exclude_body_violations,
                lexis_session=lexis_session,
                on_log=lambda msg, level="INFO": self.log.emit(msg, level),
                on_progress=lambda current, total, status="": self.progress.emit(current, total, status),
                on_item=self.item_processed.emit,
                is_stopped=self.stop_event.is_set,
            )
            self.finished.emit(report)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if lexis_session is not None:
                # Detach Playwright only — never terminate the user's Chrome.
                try:
                    lexis_session.disconnect()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    lexis_session.shutdown_client()
                except Exception:  # noqa: BLE001
                    pass