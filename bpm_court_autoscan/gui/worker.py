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
from bpm_court_autoscan.motion_list import HandDown, MonthOption
from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired, NYAD2Adapter
from bpm_court_autoscan.store import SelectorNotVerified, get_file_logger

VERIFICATION_TIMEOUT_SECONDS: float | None = None  # Wait indefinitely until solved or stopped

BROWSER_CLOSED_MESSAGE = "Failed to connect: browser was closed while connecting."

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
        deadline = (
            None
            if VERIFICATION_TIMEOUT_SECONDS is None
            else time.monotonic() + VERIFICATION_TIMEOUT_SECONDS
        )
        while True:
            if is_complete():
                self.verification_cleared.emit(docket)
                return True
            if self.stop_event.is_set():
                return False
            if deadline is not None and time.monotonic() >= deadline:
                raise HumanVerificationRequired(
                    f"Verification timed out after {int(VERIFICATION_TIMEOUT_SECONDS) // 60} minutes "
                    f"waiting for manual verification on {docket}."
                )
            self.stop_event.wait(0.25)  # 0.25s poll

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
        deadline = (
            None
            if VERIFICATION_TIMEOUT_SECONDS is None
            else time.monotonic() + VERIFICATION_TIMEOUT_SECONDS
        )
        while True:
            if is_complete():
                self.verification_cleared.emit(location)
                return True
            if self.stop_event.is_set():
                return False
            if deadline is not None and time.monotonic() >= deadline:
                raise HumanVerificationRequired(
                    f"Verification timed out after {int(VERIFICATION_TIMEOUT_SECONDS) // 60} minutes "
                    f"waiting for manual verification on {location}."
                )
            self.stop_event.wait(0.25)  # 0.25s poll

    def run(self) -> None:
        logger = get_file_logger("bpm_court_autoscan")
        adapter = NYAD2Adapter(
            self.config,
            headless=False,
            on_human_verification=self.wait_for_manual_verification,
            on_log=self.log_message.emit,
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
        deadline = (
            None
            if VERIFICATION_TIMEOUT_SECONDS is None
            else time.monotonic() + VERIFICATION_TIMEOUT_SECONDS
        )
        while True:
            if is_complete():
                self.verification_cleared.emit(location)
                return True
            if self.stop_event.is_set():
                return False
            if deadline is not None and time.monotonic() >= deadline:
                raise HumanVerificationRequired(
                    f"Verification timed out after {int(VERIFICATION_TIMEOUT_SECONDS) // 60} minutes "
                    f"waiting for manual verification on {location}."
                )
            self.stop_event.wait(0.25)  # 0.25s poll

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
        )

    worker = CollectorWorker(task, parent=parent)
    worker_ref["worker"] = worker
    return worker