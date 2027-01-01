"""Read controls in a dedicated Chrome through its loopback DevTools connection."""

import json
import os
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ghostcrawler.browser_finder import BrowserPage, browser_finder
from ghostcrawler.find import FindError
from ghostcrawler.looking import Finder
from ghostcrawler.screen import Screen

_UNAVAILABLE = "Cannot reach GhostCrawler's Chrome. Start it with ghostcrawler browser open"


def profile() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return local / "ghostcrawler" / "chrome"


def open_chrome(address: str) -> None:
    """Let Chrome allocate a free port, using a profile separate from the user's own."""
    if sys.platform != "win32":
        raise FindError("Opening GhostCrawler's Chrome requires Windows")
    try:
        url = urlsplit(address)
    except ValueError as failure:
        raise FindError("Give a valid address for Chrome") from failure
    web = url.scheme in ("http", "https") and bool(url.hostname)
    local_file = (
        url.scheme == "file" and not url.netloc and len(url.path) >= 4
        and url.path[0] == "/" and url.path[1].isascii() and url.path[1].isalpha()
        and url.path[2:4] == ":/"
    )
    if not (web or local_file) or url.username or url.password:
        raise FindError("Give an HTTP, HTTPS or local file address without credentials")
    if find_spec("websocket") is None:
        raise FindError("Install the browser extra with uv sync --extra browser")
    paths = [
        Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe"
        for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if key in os.environ
    ]
    exe = next((path for path in paths if path.is_file()), None)
    if exe is None:
        raise FindError("Google Chrome is not installed in a standard location")
    folder = profile()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        _endpoint()
    except FindError:
        pass
    else:
        raise FindError("GhostCrawler's Chrome is already open. Close it before starting another")
    port_file = folder / "DevToolsActivePort"
    old = port_file.read_bytes() if port_file.exists() else None
    process = subprocess.Popen([
        str(exe), f"--user-data-dir={folder}", "--remote-debugging-address=127.0.0.1",
        "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check",
        "--disable-background-mode", address,
    ])
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline and process.poll() is None:
        if port_file.exists() and port_file.read_bytes() != old:
            try:
                _endpoint()
            except FindError:
                pass
            else:
                (folder / "ghostcrawler.pid").write_text(str(process.pid), encoding="ascii")
                return
        time.sleep(0.05)
    raise FindError("Chrome did not open its local debugging port. Close its window and try again")


def _json(port: int, path: str) -> Any:
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            raise FindError(_UNAVAILABLE)
        return json.loads(response.read())
    finally:
        connection.close()


def _endpoint() -> int:
    """Verify the browser identifier as well as the port, which can be reused."""
    try:
        port, identifier = (profile() / "DevToolsActivePort").read_text("ascii").splitlines()
        number = int(port)
        if not 1 <= number <= 65535 or not identifier.startswith("/devtools/browser/"):
            raise FindError(_UNAVAILABLE)
        version = _json(number, "/json/version")
        if version["webSocketDebuggerUrl"] != f"ws://127.0.0.1:{number}{identifier}":
            raise FindError(_UNAVAILABLE)
        return number
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as failure:
        raise FindError(_UNAVAILABLE) from failure


def read_browser_page(*, listing: bool = True) -> BrowserPage:
    port = _endpoint()
    from ghostcrawler.chrome_page import read_page

    try:
        pid = int((profile() / "ghostcrawler.pid").read_text("ascii"))
        pages = [tab for tab in _json(port, "/json/list") if tab["type"] == "page"]
        if len(pages) != 1:
            raise FindError("Keep exactly one tab open in GhostCrawler's Chrome")
        url = pages[0]["webSocketDebuggerUrl"]
        if url != f"ws://127.0.0.1:{port}/devtools/page/{pages[0]['id']}":
            raise FindError(_UNAVAILABLE)
        return read_page(url, pid, listing=listing)
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as failure:
        raise FindError(_UNAVAILABLE) from failure


def chrome_finder(screen: Screen | None = None) -> Finder:
    """Use a fresh read for every lookup, without changing the user's page."""
    return browser_finder(lambda: read_browser_page(listing=False), screen)
