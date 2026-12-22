"""PROTOTYPE, throwaway. A web page that watches GhostCrawler and says whether it worked.

Question: can a web page record enough to confirm a Move or click without judging by eye?

    uv run python tests/prototype_bench/run.py

Your browser opens the page. Press Start and take your hand off the mouse. The page goes
full screen, so its top-left is the monitor's and its positions convert to physical pixels:
monitor corner + page position * scale. What the page saw is then compared with what was asked.
Everything recorded is saved to bench_result.json.
"""

import json
import math
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ghostcrawler import (
    Action,
    ActionResult,
    Area,
    ClickAction,
    MouseBackend,
    MoveAction,
    Point,
    perform,
)
from ghostcrawler.backend import real_mouse

HERE = Path(__file__).parent
RESULT_FILE = Path("bench_result.json")

Event = dict[str, Any]  # kind (move, down, up), x, y (page pixels), t (ms), button, section
Verdict = tuple[bool, str]


# --- Judging: pure functions from what the page saw to verdicts ---


@dataclass(frozen=True)
class Seen:
    """What the page saw during one check, in physical pixels and seconds."""

    events: list[Event]
    start: Point
    target: Point
    tolerance: float

    @property
    def trail(self) -> list[Event]:
        return [e for e in self.events if e["kind"] == "move"]

    def landed(self) -> Verdict:
        if not self.trail:
            return False, "the page saw no movement"
        last = self.trail[-1]
        off = max(abs(last["x"] - self.target.x), abs(last["y"] - self.target.y))
        return off <= self.tolerance, f"landed {off:.1f} px from the target"

    def took(self, asked_s: float) -> Verdict:
        if len(self.trail) < 2:
            return False, "too little movement to time"
        # The first and last pixels of a natural Move are slow, so the page sees a bit less.
        seen = (self.trail[-1]["t"] - self.trail[0]["t"]) / 1000
        return 0.8 * asked_s <= seen <= asked_s + 0.1, f"moved for {seen:.2f} s of {asked_s:g} s"

    def _along_and_aside(self) -> list[tuple[float, float]]:
        dx, dy = self.target.x - self.start.x, self.target.y - self.start.y
        length = math.hypot(dx, dy) or 1
        return [
            (
                ((e["x"] - self.start.x) * dx + (e["y"] - self.start.y) * dy) / length**2,
                ((e["y"] - self.start.y) * dx - (e["x"] - self.start.x) * dy) / length,
            )
            for e in self.trail
        ]

    def route(self, straight: bool) -> Verdict:
        widest = max((abs(aside) for _, aside in self._along_and_aside()), default=0.0)
        detail = f"strayed up to {widest:.0f} px from the straight line"
        return bool(self.trail) and (widest <= self.tolerance) == straight, detail

    def speed(self, natural: bool, asked_s: float) -> Verdict:
        """How far it had got after a fifth of the time: 6% if natural, 20% if constant."""
        if len(self.trail) < 2:
            return False, "too little movement to judge the speed"
        end = self.trail[-1]["t"]
        route = zip(self.trail, self._along_and_aside(), strict=True)
        early = [along for e, (along, _) in route if e["t"] <= end - 800 * asked_s]
        covered = early[-1] if early else 0.0
        ok = covered < 0.12 if natural else 0.14 < covered < 0.26
        return ok, f"covered {covered:.0%} of the way in the first fifth of the time"

    def clicked(self, button: str, section: str, hold_s: float) -> list[Verdict]:
        presses = [e for e in self.events if e["kind"] != "move"]
        if [e["kind"] for e in presses] != ["down", "up"]:
            kinds = ", ".join(e["kind"] for e in presses) or "nothing"
            return [(False, f"expected one press and release, saw {kinds}")]
        down, up = presses
        held = (up["t"] - down["t"]) / 1000
        off = max(abs(down["x"] - self.target.x), abs(down["y"] - self.target.y))
        return [
            (down["button"] == up["button"] == button, f"{down['button']} button"),
            (down["section"] == section, f"pressed in section: {down['section'] or 'none'}"),
            (off <= self.tolerance, f"pressed {off:.1f} px from the target"),
            (abs(held - hold_s) <= 0.05, f"held for {held:.2f} s of {hold_s:g} s"),
        ]

    def no_clicks(self) -> Verdict:
        count = sum(e["kind"] != "move" for e in self.events)
        return count == 0, "no buttons pressed" if not count else f"{count} unexpected presses"


# --- The checks ---


@dataclass(frozen=True)
class Check:
    name: str
    asks: str
    section: str
    action: Callable[[Point], Action]
    judge: Callable[[Seen, ActionResult], list[Verdict]]


def arrived(seen: Seen, result: ActionResult) -> list[Verdict]:
    return [(result.ok, result.error or "GhostCrawler reports success"), seen.landed()]


def move(**options: Any) -> Callable[[Point], Action]:
    return lambda to: MoveAction(x=to.x, y=to.y, **options)


def click(**options: Any) -> Callable[[Point], Action]:
    return lambda to: ClickAction(x=to.x, y=to.y, **options)


def refused(seen: Seen, result: ActionResult) -> list[Verdict]:
    still = not seen.trail
    return [
        (not result.ok, "refused" if not result.ok else "was not refused"),
        (still, "pointer stayed still" if still else "the pointer moved"),
        seen.no_clicks(),
    ]


CHECKS = [
    Check(
        "Go straight there",
        "A Move that takes no time",
        "Move A",
        move(duration_s=0),
        lambda s, r: [*arrived(s, r), s.no_clicks()],
    ),
    Check(
        "Move like a hand",
        "1 second, curved, slow at both ends",
        "Move B",
        move(duration_s=1, seed=1),
        lambda s, r: [
            *arrived(s, r), s.took(1), s.route(straight=False), s.speed(True, 1), s.no_clicks()
        ],
    ),
    Check(
        "Move in a straight line",
        "1 second, no Curve or Jitter, constant speed",
        "Move A",
        move(duration_s=1, curve_std=0, jitter_std_px=0, speed="constant"),
        lambda s, r: [
            *arrived(s, r), s.took(1), s.route(straight=True), s.speed(False, 1), s.no_clicks()
        ],
    ),
    Check(
        "Left click",
        "Move there, then click",
        "Left",
        click(),
        lambda s, r: [*arrived(s, r), *s.clicked("left", "Left", 0.08)],
    ),
    Check(
        "Click without moving",
        "Click where the pointer already is",
        "Left",
        lambda _: ClickAction(),
        lambda s, r: [
            (r.ok, r.error or "GhostCrawler reports success"),
            *s.clicked("left", "Left", 0.08),
        ],
    ),
    Check(
        "Right click",
        "Move there, then right-click",
        "Right",
        click(button="right"),
        lambda s, r: [*arrived(s, r), *s.clicked("right", "Right", 0.08)],
    ),
    Check(
        "Hold the click longer",
        "Button down for half a second",
        "Long click",
        click(click_hold_s=0.5),
        lambda s, r: [*arrived(s, r), *s.clicked("left", "Long click", 0.5)],
    ),
    Check(
        "Click something tiny",
        "A button 10 page pixels wide",
        "Tiny",
        click(),
        lambda s, r: [*arrived(s, r), *s.clicked("left", "Tiny", 0.08)],
    ),
    Check(
        "Reach the left edge",
        "The very first column of pixels",
        "Edge",
        move(),
        lambda s, r: [*arrived(s, r), s.no_clicks()],
    ),
    Check(
        "Refuse an impossible click",
        "A point that is on no monitor",
        "Edge",
        lambda _: ClickAction(x=999_999, y=999_999),
        refused,
    ),
]


# --- Talking to the page ---


class Page:
    """The page sends what it saw about 25 times a second and gets the state to show back."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.info: dict[str, Any] = {}
        self.starts = 0
        self.state: dict[str, Any] = {"ping": 0, "phase": "ready", "checks": []}
        page = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self._reply("text/html; charset=utf-8", (HERE / "page.html").read_bytes())

            def do_POST(self) -> None:
                sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                page.events += sent.pop("events")
                page.starts += sent.pop("start")
                page.info = sent
                self._reply("application/json", json.dumps(page.state).encode())

            def _reply(self, kind: str, body: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def sync(self) -> None:
        """Wait until the page has sent everything it has seen so far."""
        time.sleep(0.15)
        self.state["ping"] += 1
        deadline = time.monotonic() + 5
        while self.info.get("ping") != self.state["ping"]:
            if time.monotonic() > deadline:
                raise RuntimeError("the page stopped answering")
            time.sleep(0.01)


def run_checks(page: Page, mouse: MouseBackend) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = [
        {"name": c.name, "asks": c.asks, "status": "waiting"} for c in CHECKS
    ]
    page.state |= {"phase": "running", "checks": checks, "error": None}
    time.sleep(3)  # The page counts down, so the user can let go of the mouse.
    page.sync()
    scale = page.info["scale"]
    here = mouse.position()
    monitor = next(m for m in mouse.monitors() if here in m)
    _require_full_screen(page, monitor)

    def physical(x: float, y: float) -> Point:
        return Point(monitor.left + math.floor(x * scale), monitor.top + math.floor(y * scale))

    for number, (check, shown) in enumerate(zip(CHECKS, checks, strict=True)):
        _require_full_screen(page, monitor)
        target = physical(*page.info["sections"][check.section])
        shown |= {"status": "running"}
        page.state["current"] = number
        time.sleep(0.5)
        page.sync()
        began = len(page.events)

        action = check.action(target)
        start = mouse.position()
        result = perform(action, mouse)

        page.sync()
        raw = page.events[began:]
        events = [
            e | {"x": monitor.left + e["x"] * scale, "y": monitor.top + e["y"] * scale}
            for e in raw
        ]
        if action.x is None:
            target = start
        # The page can only see to its own pixel, which is `scale` physical pixels wide.
        verdicts = check.judge(Seen(events, start, target, tolerance=scale + 1), result)
        shown |= {
            "status": "pass" if all(ok for ok, _ in verdicts) else "fail",
            "verdicts": verdicts,
            "trail": [[e["kind"], e["x"], e["y"], e["t"]] for e in raw],
            "asked": action.model_dump(exclude_none=True),
            "reported": result.model_dump(mode="json"),
        }
    page.state |= {"phase": "done", "current": None}
    page.sync()
    return checks


def _require_full_screen(page: Page, monitor: Area) -> None:
    info = page.info
    width, height = info["width"] * info["scale"], info["height"] * info["scale"]
    if abs(width - monitor.width) > 4 or abs(height - monitor.height) > 4 or not info["focused"]:
        raise RuntimeError(
            "stopped, because the page was not full screen and in front "
            f"(page {width:.0f}x{height:.0f}, monitor {monitor.width}x{monitor.height})"
        )


def report(checks: list[dict[str, Any]]) -> None:
    for check in checks:
        print(f"{check['status'].upper():5} {check['name']}")
        for ok, detail in check["verdicts"]:
            print(f"        {'ok ' if ok else 'BAD'} {detail}")
    passed = sum(check["status"] == "pass" for check in checks)
    print(f"\n{passed} of {len(checks)} checks passed")


def main(mouse: MouseBackend | None = None) -> None:
    mouse = mouse or real_mouse()
    page = Page()
    print(f"Opening {page.url}\nPress Start on the page. Ctrl+C here to finish.\n", flush=True)
    webbrowser.open(page.url)
    handled = 0
    while True:
        while page.starts == handled:
            time.sleep(0.05)
        handled = page.starts
        page.events.clear()
        try:
            checks = run_checks(page, mouse)
        except RuntimeError as problem:
            page.state |= {"phase": "stopped", "error": str(problem), "current": None}
            print(f"Run {problem}\n", flush=True)
            continue
        report(checks)
        saved = {"screen": page.info, "checks": checks}
        RESULT_FILE.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        print(f"Saved {RESULT_FILE.resolve()}\n", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
