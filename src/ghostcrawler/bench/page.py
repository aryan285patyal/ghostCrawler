"""Serves the bench page to this PC's browser and collects what the page sees."""

import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Self

from pydantic import BaseModel, ValidationError

from ghostcrawler.bench.judging import PageEvent

PAGE_FILE = Path(__file__).with_name("page.html")
SETTLE_S = 0.15
"""Time for the browser to hear of the last input. Windows and the browser both lag a little."""
ANSWER_TIMEOUT_S = 5.0


class BenchError(Exception):
    """The bench could not run. The message is shown to the user."""


class PageMessage(BaseModel):
    """What the page sends, about 25 times a second."""

    tab: str
    """Different for each browser tab the page is open in."""
    events: list[PageEvent]
    started: bool
    ping: int
    """The last ping the page was given. Events before it have all been sent."""
    scale: float
    """Physical pixels per page pixel."""
    width: float
    height: float
    focused: bool
    browser: str
    sections: dict[str, tuple[float, float]]
    """Where to aim in each named part of the page, in page pixels."""


class Page:
    """The page's other end. Whatever is shown goes out in reply to its next message."""

    def __init__(self) -> None:
        self.events: list[PageEvent] = []
        self.latest: PageMessage | None = None
        self._ping = 0
        self._reply = b"{}"
        self.show({"phase": "ready", "checks": []})
        # Other web pages can also reach this address, but cannot guess the path.
        path = f"/{secrets.token_urlsafe(16)}"
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self, path))
        self.url = f"http://127.0.0.1:{self._server.server_port}{path}"

    def __enter__(self) -> Self:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def show(self, view: dict[str, Any]) -> None:
        """Replace everything the page shows."""
        self._view = view
        self._reply = _View(ping=self._ping, **view).model_dump_json().encode()

    def receive(self, message: PageMessage) -> bytes:
        # The tab where Start was pressed is the one to watch.
        if self.latest is None and message.started:
            self.latest = message
        elif self.latest and message.tab == self.latest.tab:
            self.latest = message
        else:
            return self._reply
        self.events += message.events
        return self._reply

    def wait_for_start(self) -> None:
        while self.latest is None:
            time.sleep(0.05)

    def catch_up(self, view: dict[str, Any] | None = None) -> PageMessage:
        """Wait until the page has sent everything it has seen so far, and shown any new view.

        The page stops listening after a final view, so that must be passed here, not to `show`.
        """
        time.sleep(SETTLE_S)
        self._ping += 1
        self.show(view or self._view)
        deadline = time.monotonic() + ANSWER_TIMEOUT_S
        while self.latest is None or self.latest.ping != self._ping:
            if time.monotonic() > deadline:
                raise BenchError("The page stopped answering. Was it closed?")
            time.sleep(0.01)
        return self.latest


class _View(BaseModel, extra="allow"):
    ping: int


def _handler(page: Page, path: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == path:
                self._send(200, "text/html; charset=utf-8", PAGE_FILE.read_bytes())
            else:
                self._send(404, "text/plain", b"")

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path != path:
                return self._send(404, "text/plain", b"")
            try:
                message = PageMessage.model_validate_json(body)
            except ValidationError as invalid:
                return self._send(400, "text/plain", str(invalid).encode())
            self._send(200, "application/json", page.receive(message))

        def _send(self, status: int, kind: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            """Say nothing: the page sends 25 messages a second."""

    return Handler
