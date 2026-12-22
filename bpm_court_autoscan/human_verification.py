"""Human-assisted website security verification.

Shared contract for pausing automation when a court site presents a
security challenge (CAPTCHA, Cloudflare "Just a moment...", login or
access-denied page) and handing control to a human.

Pure module: no Playwright, PySide6, or pypdf imports.

The automation side never solves, retries, or bypasses a challenge. It
notifies a human with MANUAL_VERIFICATION_REQUIRED_MESSAGE, waits until a
completion check reports the challenge cleared (or the user requests a
stop), and returns False when the wait did not succeed.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, List, NamedTuple, Optional

# Completion check: called repeatedly; True once the challenge has cleared.
CompletionCheck = Callable[[], bool]
# Stop check: True when the user (or the app) asked automation to stop.
StopCheck = Callable[[], bool]
# Event sink: receives one-line event descriptions.
EventSink = Callable[[str], None]

MANUAL_VERIFICATION_REQUIRED_MESSAGE = (
    "MANUAL VERIFICATION REQUIRED\n"
    "A website security check has appeared.\n"
    "Please complete the verification directly in the visible browser.\n"
    "I will wait and will not continue automation until you confirm completion."
)

#: How often the completion check is re-run while waiting (seconds).
POLL_INTERVAL_SECONDS = 0.25


class VerificationEvent(NamedTuple):
    action: str
    context: str
    detail: str = ""


class HumanVerificationHandler:
    """Reusable pause/handoff/resume logic around the verification contract.

    The handler does not touch a browser. Callers supply a completion check
    (does the challenge look cleared now?), an optional stop check (has the
    user asked automation to stop?), and an optional event sink for logging.
    No fixed delays: the wait polls the completion check only.
    """

    def __init__(
        self,
        completion_check: CompletionCheck,
        stop_check: Optional[StopCheck] = None,
        on_event: Optional[EventSink] = None,
        timeout_seconds: Optional[float] = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive or None")
        self._completion_check = completion_check
        self._stop_check = stop_check or (lambda: False)
        self._on_event = on_event or (lambda event: None)
        self._timeout_seconds = timeout_seconds
        self._clock = clock
        self._sleeper = sleeper
        self._events: List[VerificationEvent] = []

    @property
    def events(self) -> List[VerificationEvent]:
        return list(self._events)

    def _record(self, action: str, context: str, detail: str = "") -> None:
        event = VerificationEvent(action=action, context=context, detail=detail)
        self._events.append(event)
        line = f"verification: {action} — {context}"
        if detail:
            line += f" ({detail})"
        self._on_event(line)

    def handle(
        self,
        context_description: str,
        completion_check: Optional[CompletionCheck] = None,
        stop_check: Optional[StopCheck] = None,
    ) -> bool:
        """Announce a challenge, wait for it to clear, report the outcome.

        Returns True only when the completion check reported the challenge
        cleared. Returns False when a stop was requested or the optional
        timeout elapsed — the caller must then abandon the operation.
        """
        check = completion_check or self._completion_check
        stop = stop_check or self._stop_check

        self._record("challenge_detected", context_description)
        self._record("automation_paused", context_description)

        print(MANUAL_VERIFICATION_REQUIRED_MESSAGE)

        deadline = (
            self._clock() + self._timeout_seconds
            if self._timeout_seconds is not None
            else None
        )
        while True:
            if stop():
                self._record("stop_requested", context_description)
                return False
            try:
                if check():
                    self._record("challenge_cleared", context_description)
                    self._record("automation_resumed", context_description)
                    return True
            except Exception as exc:  # check failures are not clearance
                self._record(
                    "completion_check_error", context_description, str(exc)
                )
            if deadline is not None and self._clock() >= deadline:
                self._record(
                    "timeout", context_description, f"{self._timeout_seconds}s"
                )
                return False
            self._sleeper(POLL_INTERVAL_SECONDS)


def wait_for_human_verification(
    context_description: str,
    completion_check: CompletionCheck,
    stop_check: Optional[StopCheck] = None,
    on_event: Optional[EventSink] = None,
    timeout_seconds: Optional[float] = None,
) -> bool:
    """One-shot convenience wrapper around :class:`HumanVerificationHandler`.

    Waits poll the completion check — no fixed delays, no CAPTCHA solving.
    """
    handler = HumanVerificationHandler(
        completion_check,
        stop_check=stop_check,
        on_event=on_event,
        timeout_seconds=timeout_seconds,
    )
    return handler.handle(context_description)


class StopFlag:
    """Thread-safe stop flag compatible with the stop-check contract."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def request_stop(self) -> None:
        self._event.set()

    def stop_requested(self) -> bool:
        return self._event.is_set()

    __call__ = stop_requested
