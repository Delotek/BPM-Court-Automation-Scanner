from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from bpm_court_autoscan.courts.oh_2nd.case_list import (
    fetch_oh_2nd_filters,
    fetch_oh_2nd_cases,
)


class Oh2ndWorker(QThread):
    log_message = Signal(str, str)
    status_changed = Signal(str)
    progress_updated = Signal(int, int)
    progress = Signal(dict)
    finished_result = Signal(object)
    failed = Signal(str)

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
                res = fetch_oh_2nd_filters(headless=self.kwargs.get("headless", True))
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
                res = fetch_oh_2nd_cases(
                    **kw,
                    on_progress=lambda info: self.progress.emit(info)
                )
                if self._stop or self.isInterruptionRequested():
                    return
                self.progress_updated.emit(100, 100)
                self.finished_result.emit(res)
            else:
                self.failed.emit(f"Unknown mode: {self.mode}")
        except Exception as exc:
            self.failed.emit(str(exc))