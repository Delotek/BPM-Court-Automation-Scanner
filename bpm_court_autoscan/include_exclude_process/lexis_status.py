"""Pure Lexis Advance connection-state classification.

This module is intentionally *pure*: no Playwright, PySide6, or browser imports.
It takes a small snapshot (final URL + whether a login password field is present
+ whether a verified ready indicator is present + challenge/expiry text) and
returns a state enum. That keeps it unit-testable and enforces the "GUI never
calls Playwright" boundary — the browser layer gathers the snapshot, this module
decides.

Decision rules (per the Auto-Process Step 1 decisions):
  * READY only when the verified signed-in indicator (#searchTerms) is present,
    no password form, no challenge/expiry banner, and the page is on a verified
    signed-in host. Verified live 2026-12-25: both
    advance.lexis.com and plus.lexis.com show exactly one #searchTerms search box
    when signed in (aria-label "Enter Search Term"). Signed-in sessions land on
    https://plus.lexis.com/zhome/ or advance.lexis.com. We never claim READY from
    URL/negatives alone.
  * SIGNED_OUT and SESSION_EXPIRED stay distinct internally but share one
    actionable UI message ("Sign in manually ...").
"""

from __future__ import annotations

from enum import Enum
from typing import Any
from urllib.parse import urlsplit


class LexisState(str, Enum):
    """Observed Lexis Advance connection state."""

    NOT_CONNECTED = "NOT_CONNECTED"  # no browser / CDP port unreachable
    SIGNED_OUT = "SIGNED_OUT"  # on the Lexis sign-in page, no session
    SESSION_EXPIRED = "SESSION_EXPIRED"  # prior session, now needs re-auth
    BLOCKED = "BLOCKED"  # Cloudflare / captcha / interstitial / error
    READY = "READY"  # signed in and on advance.lexis.com


# URL hosts observed during live recon.
SIGNIN_HOST = "signin.lexisnexis.com"
ADVANCE_HOST = "advance.lexis.com"
# Host where an authenticated Lexis session lands (verified live 2026-12-25).
READY_HOST = "plus.lexis.com"
# Path on the ready host that indicates the signed-in home page.
READY_PATH_PREFIX = "/zhome/"

# Selectors verified live on the Lexis sign-in page (see recon report).
PASSWORD_FIELD_SELECTOR = "input#password"
USERID_FIELD_SELECTOR = "input#userid"

# Signed-in sentinel, verified live 2026-12-25: the Lexis+ home search box.
# Exactly one per page, tag EXPANDINGTEXTAREA, aria-label "Enter Search Term",
# ~641x56 px visible. Non-brittle: a stable semantic id, not a dynamic class.
READY_SEARCH_SELECTOR = "#searchTerms"


def _host_of(url: str) -> str:
    """Return the lower-cased host of ``url`` ('' when unparseable)."""
    try:
        return (urlsplit(url or "").hostname or "").lower()
    except Exception:  # noqa: BLE001 - malformed URL must not crash classification
        return ""


def _looks_like_challenge(text: str) -> bool:
    """Conservative keyword test for a captcha / Cloudflare / interstitial page."""
    if not text:
        return False
    lowered = text.lower()
    markers = (
        "just a moment",
        "verify you are human",
        "are you a robot",
        "captcha",
        "hcaptcha",
        "cf-chl",
        "challenge",
        "attention required",
        "unusual traffic",
    )
    return any(marker in lowered for marker in markers)


def _looks_like_expiry(text: str) -> bool:
    """Conservative keyword test for an explicit session-expiry notice."""
    if not text:
        return False
    lowered = text.lower()
    markers = (
        "session expired",
        "your session has expired",
        "please sign in again",
        "re-authenticate",
        "session has timed out",
    )
    return any(marker in lowered for marker in markers)


def classify_lexis_state(
    *,
    url: str,
    has_password_field: bool,
    has_ready_indicator: bool,
    challenge_text: str = "",
    port_reachable: bool = True,
    attach_ok: bool = True,
    session_expired: bool = False,
) -> LexisState:
    """Classify the Lexis connection state from a page snapshot.

    Args:
        url: Final page URL after navigation.
        has_password_field: True when the sign-in password input is present.
        has_ready_indicator: True when the verified signed-in indicator is
            present. Must be False until that sentinel is verified live.
        challenge_text: Visible/interstitial text used to detect a challenge.
        port_reachable: False when the CDP endpoint did not answer.
        attach_ok: False when Playwright could not attach to the browser.
        session_expired: True when an explicit expiry/re-auth notice is present.

    Returns:
        A :class:`LexisState`. Ambiguity always resolves to a non-READY state.
    """
    if not port_reachable or not attach_ok:
        return LexisState.NOT_CONNECTED

    host = _host_of(url)
    interstitial = f"{url}\n{challenge_text or ''}"

    # An explicit expiry notice outranks a generic challenge check but still
    # resolves to SESSION_EXPIRED, never READY.
    if session_expired or _looks_like_expiry(challenge_text or ""):
        return LexisState.SESSION_EXPIRED

    # A captcha/challenge interstitial outranks every other state.
    if _looks_like_challenge(interstitial):
        return LexisState.BLOCKED

    on_signin = host == SIGNIN_HOST or SIGNIN_HOST in (url or "")
    on_ready_host = host == READY_HOST or READY_HOST in (url or "")
    on_advance = host == ADVANCE_HOST or ADVANCE_HOST in (url or "")

    # READY: signed in with the verified #searchTerms sentinel present on any
    # signed-in Lexis page (home /zhome/, search results, document view).
    # Verified live 2026-12-25: #searchTerms is present on the home page, the
    # search results page, and the document view page when signed in. After
    # PDF #1 the browser sits on the results page rather than /zhome/, so
    # READY must not require the /zhome/ path.
    signed_in_host = on_ready_host or on_advance
    if (
        signed_in_host
        and not has_password_field
        and has_ready_indicator
    ):
        return LexisState.READY

    # On the sign-in host, or any page shows a login form.
    if on_signin or has_password_field:
        return LexisState.SIGNED_OUT

    # On the ready host but wrong path or missing sentinel: cannot prove the
    # signed-in home is actually up, so do not claim READY.
    if on_ready_host:
        return LexisState.SIGNED_OUT

    # advance.lexis.com without a session redirects to sign-in; treat a bare
    # advance page (mid-redirect or transient) as not signed in yet.
    # This clause is now effectively covered by the READY check above for
    # signed-in advance pages, but kept as a safety net for advance pages
    # that don't have the #searchTerms sentinel.
    if on_advance:
        return LexisState.SIGNED_OUT

    # Unknown host / no usable signal: be conservative.
    return LexisState.SIGNED_OUT


def state_to_message(state: LexisState) -> str:
    """Return the user-facing message for ``state``.

    SIGNED_OUT and SESSION_EXPIRED share one actionable message while the
    internal enum stays distinct (per decision 7).
    """
    messages: dict[LexisState, str] = {
        LexisState.READY: "Ready! Connected & Signed In to Lexis Advance",
        LexisState.NOT_CONNECTED: "○  Step 1 Needed: Click '1. Open Lexis Browser' below",
        LexisState.SIGNED_OUT: "⚠  Sign in manually in the Lexis Chrome window",
        LexisState.SESSION_EXPIRED: "⚠  Sign in manually in the Lexis Chrome window",
        LexisState.BLOCKED: "⏳  Waiting on a browser challenge — complete it in the Lexis Chrome window",
    }
    # Default keeps a runtime safety net if a non-enum value is ever passed.
    return messages.get(state, "⚠  Check Status: unrecognized Lexis state")


def snapshot_from_state(state: LexisState) -> dict[str, Any]:
    """Return a small serializable summary of ``state`` (for logging/UI)."""
    return {"state": state.value, "message": state_to_message(state)}


__all__ = [
    "LexisState",
    "classify_lexis_state",
    "state_to_message",
    "snapshot_from_state",
    "SIGNIN_HOST",
    "ADVANCE_HOST",
    "READY_HOST",
    "READY_PATH_PREFIX",
    "READY_SEARCH_SELECTOR",
    "PASSWORD_FIELD_SELECTOR",
    "USERID_FIELD_SELECTOR",
]