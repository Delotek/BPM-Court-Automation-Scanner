"""Tests for the human-assisted verification handler (simulated challenge states).

No live-site calls and no browser: completion and stop checks are plain
callables, time is controlled with fake clock/sleeper functions.
"""

from __future__ import annotations

import pytest

from bpm_court_autoscan.human_verification import (
    MANUAL_VERIFICATION_REQUIRED_MESSAGE,
    POLL_INTERVAL_SECONDS,
    HumanVerificationHandler,
    StopFlag,
    VerificationEvent,
    wait_for_human_verification,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeSleeper:
    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)
        self.clock.now += seconds


def make_handler(completion, stop=None, on_event=None, timeout=None, limit=None):
    clock = FakeClock()
    sleeper = FakeSleeper(clock)
    # Guard against runaway loops if a test's checks never resolve.
    guard = FakeSleeper(clock)

    def guarded_sleep(seconds: float) -> None:
        if limit is not None and clock.now > limit:
            raise AssertionError("handler waited past test limit")
        sleeper(seconds)

    handler = HumanVerificationHandler(
        completion,
        stop_check=stop,
        on_event=on_event,
        timeout_seconds=timeout,
        clock=clock,
        sleeper=guarded_sleep,
    )
    return handler, clock, sleeper


def actions(events):
    return [event.action for event in events]


def test_message_is_exact_required_text():
    assert MANUAL_VERIFICATION_REQUIRED_MESSAGE == (
        "MANUAL VERIFICATION REQUIRED\n"
        "A website security check has appeared.\n"
        "Please complete the verification directly in the visible browser.\n"
        "I will wait and will not continue automation until you confirm completion."
    )


def test_clears_after_completion_check_turns_true(capsys):
    checks = [False, False, True]
    handler, _, _ = make_handler(lambda: checks.pop(0), limit=5.0)
    assert handler.handle("NYSCEF search results") is True
    out = capsys.readouterr().out
    assert "MANUAL VERIFICATION REQUIRED" in out
    assert "Please complete the verification directly in the visible browser." in out
    assert actions(handler.events) == [
        "challenge_detected",
        "automation_paused",
        "challenge_cleared",
        "automation_resumed",
    ]


def test_stop_requested_returns_false_and_does_not_resume():
    flag = StopFlag()
    handler, _, _ = make_handler(lambda: False, stop=flag, limit=5.0)
    flag.request_stop()
    assert handler.handle("NYSCEF search results") is False
    assert actions(handler.events) == [
        "challenge_detected",
        "automation_paused",
        "stop_requested",
    ]
    assert "automation_resumed" not in actions(handler.events)


def test_stop_during_wait_beats_stale_completion_check():
    # The check flips true after a stop was requested; stop must win.
    flag = StopFlag()

    def completion():
        return flag.stop_requested()

    handler, _, _ = make_handler(completion, stop=flag, limit=5.0)
    flag.request_stop()
    assert handler.handle("handdowns page") is False


def test_timeout_returns_false_without_clearance():
    handler, clock, _ = make_handler(
        lambda: False, timeout=2.0, limit=10.0
    )
    assert handler.handle("login page") is False
    timeout_event = [e for e in handler.events if e.action == "timeout"]
    assert len(timeout_event) == 1
    assert timeout_event[0].context == "login page"
    assert "automation_resumed" not in actions(handler.events)
    assert clock.now >= 2.0


def test_completion_check_exception_is_not_clearance():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("page not ready")
        return True

    handler, _, _ = make_handler(flaky, limit=5.0)
    assert handler.handle("NYSCEF results") is True
    assert actions(handler.events).count("completion_check_error") == 2
    assert actions(handler.events)[-2:] == ["challenge_cleared", "automation_resumed"]


def test_poll_interval_used_and_no_fixed_delay_safety():
    handler, _, sleeper = make_handler(lambda: False, timeout=1.0, limit=10.0)
    handler.handle("challenge")
    assert sleeper.calls
    assert all(c == POLL_INTERVAL_SECONDS for c in sleeper.calls)


def test_invalid_timeout_rejected():
    with pytest.raises(ValueError):
        HumanVerificationHandler(lambda: True, timeout_seconds=0)


def test_wait_for_human_verification_wrapper():
    events: list[str] = []
    assert (
        wait_for_human_verification(
            "NYSCEF case search",
            lambda: True,
            on_event=events.append,
        )
        is True
    )
    assert events and events[0].startswith("verification: challenge_detected")
    assert any("automation_resumed" in e for e in events)


def test_stop_flag_contract():
    flag = StopFlag()
    assert flag() is False
    flag.request_stop()
    assert flag() is True
    assert flag.stop_requested() is True


def test_event_tuple_fields():
    handler, _, _ = make_handler(lambda: True, limit=1.0)
    handler.handle("ctx")
    first = handler.events[0]
    assert isinstance(first, VerificationEvent)
    assert first.action == "challenge_detected"
    assert first.context == "ctx"
