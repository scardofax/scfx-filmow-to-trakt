from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

from filmow_to_trakt.paths import DATA_DIR, STORAGE_STATE_PATH, ensure_data_dirs

log = logging.getLogger(__name__)

FILMOW_BASE = "https://filmow.com"
LOGIN_URL = f"{FILMOW_BASE}/login/"
SESSION_COOKIE = "filmow_sessionid"
LOGIN_WAIT_SECONDS = 300
CHROME_PROFILE_DIR = DATA_DIR / "chrome_profile"
# Legacy Filmow signed sessions were >66 chars; newer centralized sessions are shorter.
MIN_SESSION_LEN = 16


class AuthError(RuntimeError):
    """Raised when Filmow session is missing or invalid."""


def storage_state_exists() -> bool:
    return STORAGE_STATE_PATH.is_file()


def interactive_login(timeout_seconds: int = LOGIN_WAIT_SECONDS) -> Path:
    """Open real Chrome for login; attach via CDP and save storage_state.

    Playwright-launched browsers are flagged by Cloudflare. Starting Chrome as a
    normal process and only attaching for cookie capture avoids that loop.
    """
    ensure_data_dirs()
    chrome = _find_chrome_executable()
    if chrome is None:
        raise AuthError(
            "Google Chrome not found. Install Chrome, then run: filmow-to-trakt login"
        )

    port = _pick_free_port()
    CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(chrome),
        f"--remote-debugging-port={port}",
        f"--user-data-dir={CHROME_PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=TranslateUI",
        LOGIN_URL,
    ]
    log.info(
        "Opening system Chrome for Filmow login. "
        "Complete Cloudflare if shown, then log in. Waiting for session cookie…"
    )

    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_for_cdp(port, timeout_seconds=30)
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            deadline = time.time() + timeout_seconds
            authenticated_context = None
            last_status_at = 0.0

            while time.time() < deadline:
                for context in browser.contexts:
                    session, url = _session_snapshot(context)
                    session_len = len(session) if session else 0
                    if _looks_authenticated(session, url):
                        authenticated_context = context
                        log.info(
                            "Session cookie detected (len=%d, url=%s).",
                            session_len,
                            url or "(unknown)",
                        )
                        break

                    now = time.time()
                    if now - last_status_at >= 10:
                        cookie_names = sorted(
                            {
                                c.get("name", "")
                                for c in _filmow_cookies(context)
                                if c.get("name")
                            }
                        )
                        log.info(
                            "Still waiting for login… session_len=%d url=%s cookies=%s",
                            session_len,
                            url or "(unknown)",
                            ",".join(cookie_names) or "(none)",
                        )
                        last_status_at = now

                if authenticated_context is not None:
                    break
                time.sleep(0.5)

            if authenticated_context is None:
                raise AuthError(
                    f"Login not completed within {timeout_seconds}s. "
                    "Complete Cloudflare + login in the Chrome window, then try again."
                )

            authenticated_context.storage_state(path=str(STORAGE_STATE_PATH))
            try:
                browser.close()
            except Exception:
                pass
    finally:
        _terminate_process(proc)

    log.info("Session saved to %s", STORAGE_STATE_PATH)
    return STORAGE_STATE_PATH


def _filmow_cookies(context) -> list[dict]:
    try:
        return list(context.cookies([FILMOW_BASE, LOGIN_URL]))
    except Exception:
        try:
            return list(context.cookies())
        except Exception:
            return []


def _session_snapshot(context) -> tuple[str | None, str]:
    cookies = _filmow_cookies(context)
    session = next((c for c in cookies if c.get("name") == SESSION_COOKIE), None)
    value = str(session.get("value", "")) if session else None
    if value == "":
        value = None

    url = ""
    try:
        for page in context.pages:
            if page.url:
                url = page.url
                break
    except Exception:
        pass
    return value, url


def _find_chrome_executable() -> Path | None:
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).is_file():
        return Path(env)

    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")),
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/google-chrome-stable"),
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_cdp(port: int, timeout_seconds: float = 30) -> None:
    deadline = time.time() + timeout_seconds
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1) as resp:
                if resp.status == 200:
                    return
        except (URLError, OSError) as exc:
            last_err = exc
            time.sleep(0.25)
    raise AuthError(f"Chrome CDP did not start on port {port}: {last_err}")


def _terminate_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _looks_authenticated(session_value: str | None, page_url: str = "") -> bool:
    if not session_value:
        return False
    length = len(session_value)
    if length > 66:
        # Legacy signed Filmow sessions
        return True
    if length < MIN_SESSION_LEN:
        return False
    # Newer shorter sessions: require that we left the login page
    path = page_url.split("?", 1)[0].rstrip("/")
    return not path.endswith("/login")


def require_storage_state() -> Path:
    if not storage_state_exists():
        raise AuthError(
            "Filmow session not found. Run first: filmow-to-trakt login"
        )
    return STORAGE_STATE_PATH


def load_session_cookies() -> list[dict]:
    """Load cookies from storage_state for use with requests."""
    path = require_storage_state()
    data = json.loads(path.read_text(encoding="utf-8"))
    cookies = data.get("cookies", [])
    session = next((c for c in cookies if c.get("name") == SESSION_COOKIE), None)
    value = str(session.get("value", "")) if session else ""
    # Stored sessions are already validated at login time; accept any non-trivial value.
    if not value or len(value) < MIN_SESSION_LEN:
        raise AuthError(
            "Filmow session invalid or expired. Run: filmow-to-trakt login"
        )
    return cookies


def verify_session() -> bool:
    """Hit Filmow with stored cookies and confirm we are logged in."""
    from filmow_to_trakt.filmow_client import FilmowClient

    try:
        client = FilmowClient.from_storage_state()
        return client.is_authenticated()
    except AuthError:
        return False
    except Exception:
        log.debug("Failed to verify session", exc_info=True)
        return False
