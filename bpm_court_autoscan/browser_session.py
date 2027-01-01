"""Reusable clean Chrome/Edge CDP browser layer for all court adapters.

Every court collection flow must launch its browser through
:class:`CDPBrowserSession` — a real Google Chrome or Microsoft Edge started as
a plain Windows process with only ``--remote-debugging-port``,
``--user-data-dir``, ``--no-first-run``, and ``--no-default-browser-check``,
then driven via Playwright's ``connect_over_cdp``. This keeps the browser
fingerprint identical to a normally opened window (no ``--enable-automation``,
no ``--disable-blink-features=AutomationControlled``, no custom user agent),
which Cloudflare does not challenge. Disconnecting never kills the user's
window.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

from playwright.sync_api import (  # pyright: ignore[reportMissingImports]
    Browser,
    BrowserContext,
    Playwright,
    sync_playwright,
)

logger = logging.getLogger(__name__)

_WINDOWS_BROWSER_PATHS = {
    "chrome": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ],
    "msedge": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ],
}

_CDP_PORT_FILE = "cdp_port.txt"

#: Preferred fixed CDP ports. Headed and headless profiles MUST NOT share the
#: same port, otherwise a headed run (e.g. Montgomery County) attaches to an
#: invisible background HeadlessChrome instance.
_FIXED_CDP_PORT = 9222
_FIXED_HEADLESS_CDP_PORT = 9223

# Launched browser processes keyed by profile directory. A fresh session
# object (per Connect, per adapter) must find the still-running browser from
# the previous open instead of starting a second one on the same profile
# (which would hand off to the running instance and exit, leaving a dead CDP
# port).
_CDP_SESSIONS: dict[str, dict[str, Any]] = {}

# Tracks active background page operations (e.g. Connect's post-months
# retrieval) keyed by profile directory so a concurrent Scan/Download/Open Site
# attaching to the same Chrome window opens a dedicated tab instead of racing
# on pages[0] or closing the active tab.
_PROFILE_BUSY_LOCK = threading.Lock()
_PROFILE_BUSY_COUNTS: dict[str, int] = {}


@contextmanager
def profile_busy(profile_dir: Path | str) -> Iterator[None]:
    """Mark a profile's primary tab as actively in use for the block."""
    key = str(profile_dir)
    with _PROFILE_BUSY_LOCK:
        _PROFILE_BUSY_COUNTS[key] = _PROFILE_BUSY_COUNTS.get(key, 0) + 1
    try:
        yield
    finally:
        with _PROFILE_BUSY_LOCK:
            remaining = _PROFILE_BUSY_COUNTS.get(key, 0) - 1
            if remaining <= 0:
                _PROFILE_BUSY_COUNTS.pop(key, None)
            else:
                _PROFILE_BUSY_COUNTS[key] = remaining


def is_profile_busy(profile_dir: Path | str) -> bool:
    """True when another operation is actively using this profile's primary tab."""
    with _PROFILE_BUSY_LOCK:
        return _PROFILE_BUSY_COUNTS.get(str(profile_dir), 0) > 0


# Launch args allowed on the clean browser. Nothing else — especially no
# automation switches — may be added.
_CLEAN_LAUNCH_FLAGS = (
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-background-timer-throttling",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
)

_FORBIDDEN_LAUNCH_ARGS = (
    "--enable-automation",
    "--disable-blink-features=AutomationControlled",
)


def resolve_browser_executable(channel: str) -> str | None:
    """Path to the real installed browser exe for the channel, or None.

    No cross-channel fallback: a missing browser is an error, never a silent
    switch to a different one (collection must stay on one clean browser).
    """
    for candidate in _WINDOWS_BROWSER_PATHS.get(channel, []):
        expanded = os.path.expandvars(os.path.expanduser(candidate))
        if Path(expanded).is_file():
            return expanded
    return None


# Creation flags for detaching the Edge process from this app so it keeps
# running after Close/Disconnect/app exit, and is never killed by cleanup.
if os.name == "nt":
    _EDGE_LAUNCH_FLAGS = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
else:
    _EDGE_LAUNCH_FLAGS = 0


_MSEDGE_PATH_CANDIDATES = (
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
)


def find_msedge_executable() -> str | None:
    """Path to the installed Microsoft Edge executable, or None.

    Searches the PATH first (``msedge`` then ``msedge.exe``), then the standard
    per-user and per-machine install locations. Returns None when no copy is
    found; callers must treat that as an error, never fall back to another
    browser.
    """
    for name in ("msedge", "msedge.exe"):
        found = shutil.which(name)
        if found:
            return found
    for raw in _MSEDGE_PATH_CANDIDATES:
        expanded = os.path.expandvars(raw)
        if Path(expanded).is_file():
            return expanded
    return None


def open_in_msedge_immediately(urls: str | Sequence[str]) -> tuple[bool, str]:
    """Launch each URL in Microsoft Edge as a fully detached OS process.

    Accepts a single URL or a sequence of URLs. Bypasses the court CDP browser
    and its navigation queue entirely: Edge is started as an independent
    process with no automation flags, no tracking of its Popen handle, and no
    fallback to the court browser if Edge is missing. Returns
    ``(ok, message)``; on failure the message is suitable for display.
    """
    if isinstance(urls, str):
        url_list = [urls]
    else:
        url_list = list(urls)

    url_list = [url.strip() for url in url_list if url and url.strip()]
    if not url_list:
        return False, "No URLs were provided to open in Microsoft Edge."

    edge_exe = find_msedge_executable()
    if not edge_exe:
        message = "Microsoft Edge (msedge.exe) is not installed; cannot open court sites."
        logger.error(message)
        return False, message

    try:
        # Detached on purpose: the Popen handle is not kept or tracked.
        subprocess.Popen(
            [edge_exe, *url_list],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
            creationflags=_EDGE_LAUNCH_FLAGS,
        )
    except OSError as exc:
        message = f"Failed to launch Microsoft Edge: {exc}"
        logger.error(message)
        return False, message

    # The Popen handle is intentionally dropped: the process is detached and must
    # not be tracked, so Close/Disconnect/app exit cannot kill it.
    logger.info(
        "Opened %d court site(s) in Microsoft Edge: %s",
        len(url_list),
        ", ".join(url_list),
    )
    return True, f"Opened {len(url_list)} court site(s) in Microsoft Edge."


def free_tcp_port() -> int:
    """Reserve an ephemeral localhost port for the browser's DevTools endpoint."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_cdp_endpoint(port: int, timeout_s: float = 15.0) -> None:
    """Bounded poll until the DevTools endpoint answers, else raise."""
    url = f"http://127.0.0.1:{port}/json/version"
    deadline = time.monotonic() + timeout_s
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001 - retry until deadline
            last_exc = exc
        time.sleep(0.2)
    raise RuntimeError(
        f"The browser's DevTools endpoint on port {port} never came up within "
        f"{timeout_s:.0f}s. The browser may have exited immediately. "
        f"Last error: {last_exc}"
    )


def cdp_endpoint_alive(port: int) -> bool:
    """True when a previously launched browser still answers its CDP endpoint."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=1.0
        ) as resp:
            return resp.status == 200
    except Exception:  # noqa: BLE001 - any failure means "not alive"
        return False


def poll_json_list(port: int, timeout_s: float = 30.0) -> dict | None:
    """Poll Chrome's /json/list endpoint without Playwright/CDP attached.

    Returns the parsed JSON list of tabs, or None if no answer within timeout.
    This lets a human-verification wait loop inspect the tab's URL and title
    while Cloudflare clears — no DOM evaluation, no page.locator(), no CDP.
    """
    url = f"http://127.0.0.1:{port}/json/list"
    deadline = time.monotonic() + timeout_s
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8", "replace"))
                    return data
        except Exception as exc:  # noqa: BLE001 - retry until deadline
            last_exc = exc
        time.sleep(1.0)
    raise RuntimeError(
        f"Chrome /json/list endpoint on port {port} never answered within "
        f"{timeout_s:.0f}s. Last error: {last_exc}"
    )


def chromium_cdp_version(port: int) -> str:
    """Return the Browser string when a Chromium/Chrome DevTools endpoint
    answers on ``port`` (e.g. 'Chrome/159.0.8154.113'), else ''."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=1.0
        ) as resp:
            if resp.status != 200:
                return ""
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 - any failure means "not a Chromium endpoint"
        return ""
    browser = str(data.get("Browser", "")).strip()
    lowered = browser.lower()
    if "chrome" in lowered or lowered.startswith("edg"):
        return browser
    return ""


def _cdp_is_headless(port: int) -> bool:
    """True when the running browser on ``port`` reports HeadlessChrome."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=1.0
        ) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return False
    combined = f"{data.get('Browser', '')} {data.get('User-Agent', '')}".lower()
    return "headless" in combined


def _port_is_free(port: int) -> bool:
    """True when nothing is listening on / bindable at 127.0.0.1:port."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def read_persisted_cdp_port(profile_dir: Path) -> int | None:
    """Read the CDP port a previous app run recorded for this profile, if any.

    Returns the port only when something is still answering on it, so a stale
    or garbage file never sends us to a dead endpoint.
    """
    try:
        raw = (profile_dir / _CDP_PORT_FILE).read_text(encoding="ascii").strip()
    except OSError:
        return None
    try:
        port = int(raw)
    except ValueError:
        return None
    return port if cdp_endpoint_alive(port) else None


def write_persisted_cdp_port(profile_dir: Path, port: int) -> None:
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        (profile_dir / _CDP_PORT_FILE).write_text(str(port), encoding="ascii")
    except OSError:
        pass  # best-effort: reconnect still works within a single app run


def _write_chrome_pdf_preferences(profile_dir: Path, download_dir: str) -> None:
    """Merge Chrome PDF preferences into <profile_dir>/Default/Preferences.

    Sets the three keys that control PDF handling:
      - plugins.always_open_pdf_externally: true  (stops inline PDF viewer tabs)
      - download.prompt_for_download: false        (suppress download prompt)
      - download.default_directory: <dynamic path>  (save to app output dir)

    The file is created if missing; all other existing keys are preserved.
    UTF-8 atomic write via temp file + rename.
    """
    prefs_path = profile_dir / "Default" / "Preferences"
    # Ensure the Default directory exists.
    prefs_path.parent.mkdir(parents=True, exist_ok=True)

    # Read existing preferences if the file exists, to preserve all other keys.
    existing: dict[str, Any] = {}
    if prefs_path.is_file():
        try:
            with open(prefs_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except (json.JSONDecodeError, OSError):
            existing = {}

    # Merge the three PDF-control keys.
    existing.setdefault("plugins", {})
    existing["plugins"]["always_open_pdf_externally"] = True
    existing.setdefault("download", {})
    existing["download"]["prompt_for_download"] = False
    existing["download"]["default_directory"] = download_dir

    # Write atomically: temp file + rename.
    tmp_path = prefs_path.with_suffix(".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, prefs_path)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        raise


def clear_persisted_cdp_port(profile_dir: Path) -> None:
    try:
        (profile_dir / _CDP_PORT_FILE).unlink(missing_ok=True)
    except OSError:
        pass


def terminate_all_browser_sessions() -> None:
    """Terminate every court browser process tracked during this app run.

    Used by the "Clear & Reset All" -> "Reset browser data and cookies" option
    before wiping cookies/site data so no process holds the profile files.
    Sessions we do not own (``process`` is None — attached to a pre-existing
    window) are detached from the registry but never killed.
    """
    for key, session in list(_CDP_SESSIONS.items()):
        process = session.get("process")
        if process is not None:
            _terminate_process(process)
        clear_persisted_cdp_port(Path(key))
    _CDP_SESSIONS.clear()


def _terminate_process(process: Any) -> None:
    """terminate -> wait(5s) -> kill; registry entries removed by identity."""
    try:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    except Exception as exc:
        logger.debug("Failed to terminate launched browser: %s", exc)
    finally:
        for key, session in list(_CDP_SESSIONS.items()):
            if session["process"] is process:
                _CDP_SESSIONS.pop(key)


class CDPBrowserSession:
    """Own one clean Chrome/Edge process plus its Playwright CDP attachment.

    Reconnect state is keyed by profile directory in a module-level registry
    (plus a persisted ``cdp_port.txt`` per profile), so independent session
    objects — one per adapter, one per Connect/Scan/Download/Open Site — all
    share the same live browser. ``disconnect()`` detaches Playwright without
    killing the browser; ``terminate()`` kills the process on Disconnect, app
    close, or when aborting a failed launch/connect.
    """

    def __init__(
        self,
        channel: str = "msedge",
        profile_dir: Path | str | None = None,
        executable_path: str | None = None,
        on_log: Callable[[str], None] | None = None,
        headless: bool = False,
        cdp_port: int | None = None,
        extra_args: Sequence[str] = (),
    ) -> None:
        self.channel = channel.lower()
        self.profile_dir = Path(profile_dir) if profile_dir is not None else None
        self.executable_path = executable_path
        self.on_log = on_log
        self.headless = bool(headless)
        # Site-specific launch flags (e.g. Darke County's plain-HTTP CourtVIEW
        # needs --unsafely-treat-insecure-origin-as-secure so Chrome does not
        # block its PDF downloads). Never automation/fingerprint switches.
        self.extra_args = tuple(str(a) for a in extra_args)
        self._explicit_cdp_port = cdp_port
        self.pw: Playwright | None = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.process: Any = None
        self.port: int | None = None
        self.effective_channel = self.channel
        self._resolved_executable: str = ""

    def _preferred_cdp_port(self) -> int:
        """Pick the preferred fixed CDP port without mixing headed & headless."""
        if self._explicit_cdp_port is not None:
            return self._explicit_cdp_port
        if self.headless or (
            self.profile_dir is not None
            and "headless" in self.profile_dir.name.lower()
        ):
            return _FIXED_HEADLESS_CDP_PORT
        return _FIXED_CDP_PORT

    # -- logging -----------------------------------------------------------

    def _log_browser_info(self, profile_display: str) -> None:
        if self.on_log is None:
            return
        pretty = {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}.get(
            self.effective_channel, "Chromium"
        )
        version = self._browser_version()
        display_is_url = profile_display.strip().lower().startswith(
            ("http://", "https://")
        )
        if display_is_url:
            cdp_url = profile_display.strip()
            profile_label = (
                str(self.profile_dir) if self.profile_dir is not None else ""
            )
        else:
            cdp_url = (
                f"http://127.0.0.1:{self.port}" if self.port is not None else ""
            )
            profile_label = str(self.profile_dir) if (
                self.profile_dir is not None
            ) else profile_display
        bits = [f"Browser: {pretty}" + (f" {version}" if version else "") + " (CDP attach)"]
        if self._resolved_executable:
            bits.append(f"Executable: {self._resolved_executable}")
        if cdp_url:
            bits.append(f"CDP: {cdp_url}")
        if profile_label:
            bits.append(f"Profile: {profile_label}")
        self.on_log(" • ".join(bits))

    @staticmethod
    def _profile_label_for_log(profile_display: str) -> str:
        """Return a path-safe label for GUI log display of a profile directory.

        Full local paths (C:\\..., A:\\..., %LOCALAPPDATA%\\...,
        BPMCourtAutoScan_Data\\...) are reserved for the on-disk debug log.
        The GUI log shows only the profile folder name; a CDP URL is returned
        unchanged since it is not a local path.
        """
        text = (profile_display or "").strip()
        if not text:
            return ""
        if text.startswith("http://") or text.startswith("https://"):
            return text
        p = Path(text)
        name = p.name
        return name if name else text

    def _browser_version(self) -> str:
        """Best-effort browser version; empty string when unknowable."""
        if self.browser is not None:
            try:
                version = self.browser.version
                if version:
                    return version
            except Exception:
                pass
        if self.port is not None:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/json/version", timeout=2.0
                ) as resp:
                    data = json.loads(resp.read().decode("utf-8", "replace"))
                    return str(data.get("Browser", "")).strip()
            except Exception:
                return ""
        return ""

    # -- lifecycle ----------------------------------------------------------

    def open(self) -> BrowserContext:
        """Launch (or re-attach to) the clean browser and connect over CDP.

        Returns the default browser context. Reuses an existing Playwright
        connection on repeated calls; the caller owns page selection.
        """
        if self.pw is None:
            self.pw = sync_playwright().start()
        if self.context is not None:
            return self.context
        self._launch_and_attach()
        assert self.context is not None
        return self.context

    def _resolve_executable(self) -> tuple[str, str | None]:
        """Return (executable_path, error_message). No cross-channel fallback."""
        executable = self.executable_path or resolve_browser_executable(self.channel)
        if executable is None:
            self.effective_channel = self.channel
            pretty = {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}.get(
                self.channel, "Chromium"
            )
            return "", (
                f"Could not locate an installed browser for channel "
                f"{self.channel!r}. Install {pretty}, or "
                "set browser.executable_path in config/ny_ad2.yaml."
            )
        self.effective_channel = self.channel
        self._resolved_executable = str(executable)
        return str(executable), None

    def _launch_and_attach(self) -> None:
        """Attach priority: in-run registry -> persisted port -> fixed port -> fresh launch."""
        assert self.pw is not None
        assert self.profile_dir is not None
        executable, error = self._resolve_executable()
        if error is not None:
            self.shutdown_client()
            raise RuntimeError(error)

        profile_dir = self.profile_dir
        profile_key = str(profile_dir)
        from bpm_court_autoscan import manual_collect_dir
        download_dir = str(manual_collect_dir())

        preferred_port = self._preferred_cdp_port()
        session = _CDP_SESSIONS.get(profile_key)
        persisted_port = None
        fixed_version = ""
        if (
            session is not None
            and session["process"].poll() is None
            and cdp_endpoint_alive(session["port"])
        ):
            port = session["port"]
            self.process = session["process"]
            self.port = port
        elif (
            (fixed_version := chromium_cdp_version(preferred_port)) != ""
            and _cdp_is_headless(preferred_port) == self.headless
        ):
            # Attach only when the running browser on this profile's preferred
            # port matches the requested headed/headless mode.
            port = preferred_port
            self.process = None
            self.port = port
            logger.info(
                "Attaching to already-running browser on fixed CDP port %d "
                "(%s), profile: %s",
                port,
                fixed_version,
                self._profile_label_for_log(str(profile_dir)),
            )
        elif (persisted_port := read_persisted_cdp_port(profile_dir)) is not None:
            # A previous app run left a browser running on this profile; its
            # registry entry died with that process. Re-attach to it instead of
            # launching a second browser (which would hand off and exit).
            port = persisted_port
            self.process = None
            self.port = port
            logger.info(
                "Re-attaching to existing Chrome browser on profile %s. "
                "PDF preference changes (always_open_pdf_externally, "
                "prompt_for_download, default_directory) take effect on "
                "the next fresh launch; they are not applied while Chrome "
                "is running.",
                self._profile_label_for_log(str(profile_dir)),
            )
        else:
            if self.process is not None:
                _terminate_process(self.process)
            self.process = None
            _CDP_SESSIONS.pop(profile_key, None)
            # Prefer this profile's fixed CDP port (9222 headed, 9223 headless);
            # fall back to an ephemeral port if occupied by another process.
            port = preferred_port if _port_is_free(preferred_port) else free_tcp_port()
            _write_chrome_pdf_preferences(profile_dir, download_dir)
            self.process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                [
                    executable,
                    f"--remote-debugging-port={port}",
                    f"--user-data-dir={profile_dir}",
                    *_CLEAN_LAUNCH_FLAGS,
                    *(["--headless=new"] if self.headless else []),
                    *self.extra_args,
                ]
            )
            self.port = port
            _CDP_SESSIONS[profile_key] = {"process": self.process, "port": port}
            write_persisted_cdp_port(profile_dir, port)
        try:
            wait_for_cdp_endpoint(port)
            self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        except Exception as exc:
            if self.process is not None:
                _terminate_process(self.process)
            self.process = None
            _CDP_SESSIONS.pop(profile_key, None)
            clear_persisted_cdp_port(profile_dir)
            self.port = None
            self.shutdown_client()
            raise RuntimeError(
                f"Could not attach to the launched browser ({executable}). "
                f"Details: {exc}"
            ) from exc

        self.context = self.browser.contexts[0] if self.browser.contexts else None
        if self.context is None:
            if self.process is not None:
                _terminate_process(self.process)
            clear_persisted_cdp_port(profile_dir)
            self.port = None
            self.shutdown_client()
            raise RuntimeError(
                "The launched browser exposes no default context. "
                "It may have exited immediately after launch."
            )
        self._browser_cdp = self.browser.new_browser_cdp_session()
        self._browser_cdp.send(
            "Browser.setDownloadBehavior",
            {
                "behavior": "allow",
                "downloadPath": download_dir,
                "eventsEnabled": True,
            },
        )
        self._log_browser_info(str(profile_dir))

    # -- teardown -----------------------------------------------------------

    def disconnect(self) -> None:
        """Detach Playwright; the browser process and its windows stay running."""
        if hasattr(self, "_browser_cdp") and self._browser_cdp is not None:
            try:
                self._browser_cdp.detach()
            except Exception:
                pass
            self._browser_cdp = None
        for obj, method in ((self.browser, "close"), (self.pw, "stop")):
            if obj is None:
                continue
            try:
                getattr(obj, method)()
            except Exception as exc:
                logger.debug("Failed to %s: %s", method, exc)
        self.browser = None
        self.pw = None
        self.context = None

    def detach_client(self) -> None:
        """Stop the local Playwright client only — never touch the browser.

        ``disconnect()`` calls ``browser.close()`` before ``pw.stop()``. Over a
        CDP connection that closes the transport while the connection teardown
        is still in flight, which surfaces on the *next* connect as "browser
        was closed while connecting". This variant just stops the Playwright
        driver process and drops all references; the attached Chrome process
        and its windows keep running untouched. Used for the Cloudflare
        verification wait so the immediate ``connect_over_cdp`` re-attach
        succeeds first try.
        """
        if hasattr(self, "_browser_cdp") and self._browser_cdp is not None:
            try:
                self._browser_cdp.detach()
            except Exception:
                pass
            self._browser_cdp = None
        self.shutdown_client()

    def shutdown_client(self) -> None:
        """Stop only the local Playwright client (no browser interaction)."""
        if hasattr(self, "_browser_cdp") and self._browser_cdp is not None:
            try:
                self._browser_cdp.detach()
            except Exception:
                pass
            self._browser_cdp = None
        if self.pw is not None:
            try:
                self.pw.stop()
            except Exception as exc:
                logger.debug("Failed to stop Playwright: %s", exc)
        self.pw = None
        self.browser = None
        self.context = None

    def terminate(self) -> None:
        """Kill the launched browser and drop all references to it.

        Also clears the persisted CDP port and the module-level registry entry
        for this profile so the next open() starts a fresh browser instead of
        re-attaching to the terminated one.
        """
        if hasattr(self, "_browser_cdp") and self._browser_cdp is not None:
            try:
                self._browser_cdp.detach()
            except Exception:
                pass
            self._browser_cdp = None
        if self.process is not None:
            _terminate_process(self.process)
        self.process = None
        self.port = None
        self.shutdown_client()
        if self.profile_dir is not None:
            _CDP_SESSIONS.pop(str(self.profile_dir), None)
            clear_persisted_cdp_port(self.profile_dir)


def _wait_for_initial_tab(context, timeout_ms: int = 10000) -> None:
    """Poll until context.pages[0] is available; guards against race where
    CDP context is returned before Chrome's first tab has registered."""
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        pages = [p for p in context.pages if not p.is_closed()]
        if pages:
            return
        time.sleep(0.1)  # yield between polls (was a busy no-op loop)
    # If still nothing after timeout, let the caller decide; some code paths
    # tolerate an empty pages list at this layer.