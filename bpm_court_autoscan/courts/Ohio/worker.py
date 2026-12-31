from __future__ import annotations

from PySide6.QtCore import QThread, QObject, Signal, Qt

from bpm_court_autoscan.courts.Ohio.case_list import (
    fetch_Ohio_filters,
    fetch_Ohio_cases,
)
from bpm_court_autoscan.courts.Ohio.county.montgomery_download import (
    download_montgomery_briefs,
)


class Oh2ndWorker(QThread):
    log_message = Signal(str, str)
    status_changed = Signal(str)
    progress_updated = Signal(int, int)
    progress = Signal(dict)
    finished_result = Signal(object)
    failed = Signal(str)
    case_result = Signal(dict)

    def __init__(self, mode: str, **kwargs) -> None:
        super().__init__()
        self.mode = mode
        self.kwargs = kwargs
        self._stop = False

    def request_stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            if self.mode == "filters":
                res = fetch_Ohio_filters(headless=self.kwargs.get("headless", True))
                self.finished_result.emit(res)
            elif self.mode == "cases":
                if self.isInterruptionRequested() or self._stop:
                    return
                kw = dict(self.kwargs)
                # Single-Year mode: accept `year` or default year_to to year_from.
                y = kw.pop("year", None)
                if y:
                    kw.setdefault("year_from", y)
                kw.setdefault("year_to", kw.get("year_from"))
                kw.setdefault("source", kw.get("source", "2"))
                kw["should_stop"] = lambda: self._stop or self.isInterruptionRequested()
                self.progress_updated.emit(0, 100)
                res = fetch_Ohio_cases(
                    **kw,
                    on_progress=lambda info: self.progress.emit(info)
                )
                if self._stop or self.isInterruptionRequested():
                    return
                self.progress_updated.emit(100, 100)
                self.finished_result.emit(res)
            elif self.mode == "download":
                if self.isInterruptionRequested() or self._stop:
                    return
                kw = dict(self.kwargs)
                kw["headless"] = False
                kw["should_stop"] = lambda: self._stop or self.isInterruptionRequested()

                # Wrap on_case_result to emit via worker's case_result signal
                # so UI updates marshal safely onto the main thread.
                original_on_case_result = kw.get("on_case_result")
                if original_on_case_result is not None:
                    def _on_case_result(result_dict: dict) -> None:
                        self.case_result.emit(result_dict)
                    kw["on_case_result"] = _on_case_result

                def _on_progress(idx: int, total: int, msg: str) -> None:
                    self.progress_updated.emit(
                        int(idx * 100 / total) if total else 0, 100
                    )
                    self.log_message.emit(msg, "INFO")

                kw.setdefault("on_progress", _on_progress)
                kw.setdefault("on_log", lambda msg: self.log_message.emit(msg, "INFO"))
                res = download_montgomery_briefs(**kw)
                if self._stop or self.isInterruptionRequested():
                    return
                self.progress_updated.emit(100, 100)
                self.finished_result.emit(res)
            else:
                self.failed.emit(f"Unknown mode: {self.mode}")
        except Exception as exc:
            self.failed.emit(str(exc))