"""Runs the whole bench, with a script playing the part of the browser."""

import io
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from ghostcrawler import Area, FakeKeyboardBackend, FakeMouseBackend, Point
from ghostcrawler.bench import page as bench_page
from ghostcrawler.bench import run as bench_run
from ghostcrawler.bench.checks import CHECKS
from ghostcrawler.bench.judging import PageEvent, Seen
from ghostcrawler.cli import main
from ghostcrawler.settings import Button
from ghostcrawler.backend import StopCheck

SCALE = 2


@pytest.mark.parametrize(("gaps", "uneven"), [([80] * 6, False), ([40, 90, 50, 180, 60, 60], True)])
def test_the_bench_distinguishes_uneven_typing_from_steady_typing(
    gaps: list[int], uneven: bool
) -> None:
    times = [0]
    for gap in gaps:
        times.append(times[-1] + gap)
    events = [PageEvent(kind="text", x=0, y=0, t=t, text="a" * (i + 1))
              for i, t in enumerate(times)]
    seen = Seen(events, Point(0, 0), Point(0, 0), 1)
    assert seen.uneven_typing().ok is uneven


SCREEN = Area(-1920, 0, 0, 1080)
SECTIONS = {
    "Move A": (100.0, 60.0),
    "Move B": (700.0, 450.0),
    "Left": (650.0, 90.0),
    "Right": (400.0, 260.0),
    "Long click": (150.0, 450.0),
    "Tiny": (800.0, 260.0),
    "Text": (420.0, 90.0),
    "Edge": (0.0, 270.0),
}


class WatchedMouse(FakeMouseBackend):
    """A fake mouse on a monitor to the left of the primary one, seen by a scripted page."""

    def __init__(self, start: Point = Point(-100, 500)) -> None:
        super().__init__(start=start, monitors=(SCREEN, Area(0, 0, 1920, 1080)))
        self.seen: list[dict[str, Any]] = []
        self.skipped_s = 0.0

    def move_to(self, target: Point) -> None:
        super().move_to(target)
        self._show("move")

    def press(self, button: Button) -> None:
        super().press(button)
        self._show("down", button)

    def release(self, button: Button) -> None:
        super().release(button)
        self._show("up", button)

    def wait(self, seconds: float, check: StopCheck) -> None:
        self.skipped_s += seconds  # Exact, however busy the computer is.

    def _show(self, kind: str, button: Button | None = None) -> None:
        at = self.position()
        if at not in SCREEN:
            return
        x, y = (at.x - SCREEN.left) // SCALE, (at.y - SCREEN.top) // SCALE
        hit = [name for name, (left, top) in SECTIONS.items() if abs(x - left) + abs(y - top) < 9]
        self.seen.append(
            {
                "kind": kind,
                "x": x,
                "y": y,
                "t": (time.perf_counter() + self.skipped_s) * 1000,
                "button": button,
                "section": hit[0] if hit else None,
            }
        )


class WatchedKeyboard(FakeKeyboardBackend):
    """Types into the scripted page's text box."""

    def __init__(self, mouse: WatchedMouse) -> None:
        super().__init__()
        self.mouse = mouse

    def type_character(self, character: str) -> None:
        super().type_character(character)
        self._show_text()

    def _show_text(self) -> None:
        now = (time.perf_counter() + self.mouse.skipped_s) * 1000
        text = "".join(self.typed)
        self.mouse.seen.append({"kind": "text", "x": 0, "y": 0, "t": now, "text": text})

    def press_chord(self, keys: tuple[str, ...]) -> None:
        before = len(self.key_events)
        super().press_chord(keys)
        now = (time.perf_counter() + self.mouse.skipped_s) * 1000
        for direction, key in self.key_events[before:]:
            browser_key = "arrowleft" if key == "left" else key
            self.mouse.seen.append(
                {"kind": f"key{direction}", "x": 0, "y": 0, "t": now, "key": browser_key}
            )
            if direction == "down" and key == "backspace":
                self._show_text()


@pytest.mark.parametrize(("changes", "corrected"), [
    (["x", "", "a"], True), (["a"], False), (["x", "", "b"], False), (["a", "", "a"], False)
])
def test_the_bench_requires_a_wrong_letter_and_its_correction(
    changes: list[str], corrected: bool
) -> None:
    events = [PageEvent(kind="text", x=0, y=0, t=i, text="prefix" + value)
              for i, value in enumerate(changes)]
    events.insert(1, PageEvent(kind="keydown", x=0, y=0, t=1, key="backspace"))
    seen = Seen(events, Point(0, 0), Point(0, 0), 1)
    assert seen.corrected_typo("a").ok is corrected


class Browser:
    """Presses Start straight away and reports what the mouse did until the run is over."""

    def __init__(self, mouse: WatchedMouse, height: int = 540, focused: bool = True) -> None:
        self.mouse = mouse
        self.height = height
        self.focused = focused
        self.closed = threading.Event()
        self.views: list[dict[str, Any]] = [{"ping": 0, "phase": "ready"}]

    def open(self, url: str) -> bool:
        with urllib.request.urlopen(url) as page:
            self.html = page.read().decode()
        self.url = url
        threading.Thread(target=self._talk, daemon=True).start()
        return True

    def _talk(self) -> None:
        finished = False
        while not finished and not self.closed.is_set():
            finished = self.views[-1]["phase"] in ("done", "stopped")
            count = len(self.mouse.seen)
            events, self.mouse.seen[:count] = self.mouse.seen[:count], []
            message = {
                "events": events,
                "tab": "the one that pressed Start",
                "started": True,
                "ping": self.views[-1]["ping"],
                "scale": SCALE,
                "width": 960,
                "height": self.height,
                "focused": self.focused,
                "browser": "scripted",
                "sections": SECTIONS,
            }
            with urllib.request.urlopen(self.url, json.dumps(message).encode()) as reply:
                self.views.append(json.load(reply))
            time.sleep(0.005)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bench_run, "COUNTDOWN_S", 0)
    monkeypatch.setattr(bench_run, "PAUSE_S", 0.05)
    monkeypatch.setattr(bench_page, "SETTLE_S", 0.02)


@pytest.mark.parametrize("moment", ["COUNTDOWN_S", "PAUSE_S"])
def test_the_bench_can_be_stopped_between_checks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], moment: str
) -> None:
    class ImpatientMouse(WatchedMouse):
        def escape_pressed(self) -> bool:
            return time.perf_counter() - self.began > 0.6

        began = time.perf_counter()

    mouse = ImpatientMouse()
    browser = Browser(mouse)
    monkeypatch.setattr("webbrowser.open", browser.open)
    monkeypatch.setattr(bench_run, moment, 5)

    assert main(["bench"], mouse) == 3
    assert "Esc was pressed" in capsys.readouterr().err
    assert time.perf_counter() - mouse.began < 2


def test_every_check_passes_with_a_good_mouse(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mouse = WatchedMouse()
    browser = Browser(mouse)
    monkeypatch.setattr("webbrowser.open", browser.open)
    output = tmp_path / "bench.json"

    exit_code = main(["bench", "--output", str(output)], mouse, keyboard=WatchedKeyboard(mouse))

    printed = capsys.readouterr().out
    assert "WRONG" not in printed
    assert f"{len(CHECKS)} of {len(CHECKS)} checks passed" in printed
    assert exit_code == 0
    assert browser.views[-1]["phase"] == "done"
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert [check["status"] for check in saved["checks"]] == ["pass"] * len(CHECKS)
    assert len(saved["checks"][1]["trail"]) > 20


def test_results_with_an_emoji_can_be_printed_anywhere(monkeypatch: pytest.MonkeyPatch) -> None:
    mouse = WatchedMouse()
    monkeypatch.setattr("webbrowser.open", Browser(mouse).open)
    checks = [check for check in CHECKS if check.name == "Type text"]
    monkeypatch.setattr(bench_run, "CHECKS", checks)
    output = io.BytesIO()
    # What Windows gives a program whose output goes to another program.
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(output, encoding="cp1252"))

    assert main(["bench"], mouse, keyboard=WatchedKeyboard(mouse)) == 0
    sys.stdout.flush()
    assert b"1 of 1 checks passed" in output.getvalue()


def test_a_mouse_whose_clicks_are_lost_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class LostClicks(WatchedMouse):
        def _show(self, kind: str, button: Button | None = None) -> None:
            if kind == "move":
                super()._show(kind, button)

    mouse = LostClicks()
    monkeypatch.setattr("webbrowser.open", Browser(mouse).open)
    checks = [check for check in CHECKS if check.name in ("Go straight there", "Left click")]
    monkeypatch.setattr(bench_run, "CHECKS", checks)

    assert main(["bench"], mouse) == 1
    printed = capsys.readouterr().out
    assert "PASS  Go straight there" in printed
    assert "FAIL  Left click" in printed
    assert "WRONG: expected one press and release, saw nothing" in printed


@pytest.mark.parametrize(("height", "focused"), [(480, True), (540, False)])
def test_nothing_is_touched_unless_the_page_is_full_screen_and_in_front(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    height: int,
    focused: bool,
) -> None:
    mouse = WatchedMouse()
    browser = Browser(mouse, height, focused)
    monkeypatch.setattr("webbrowser.open", browser.open)

    assert main(["bench"], mouse) == 1
    assert "not full screen" in capsys.readouterr().err
    assert mouse.calls == []
    assert browser.views[-1]["phase"] == "stopped"


@pytest.mark.parametrize(
    ("start", "message"),
    [
        (Point(500, 500), "The page did not see the pointer"),  # The other, same-sized monitor.
        (Point(5000, 500), "The pointer is not on any monitor"),
    ],
)
def test_nothing_is_clicked_if_the_pointer_is_not_on_the_pages_monitor(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    start: Point,
    message: str,
) -> None:
    mouse = WatchedMouse(start)
    browser = Browser(mouse)
    monkeypatch.setattr("webbrowser.open", browser.open)

    assert main(["bench"], mouse) == 1
    assert message in capsys.readouterr().err
    assert [call for call in mouse.calls if call[0] != "move"] == []
    assert browser.views[-1]["phase"] == "stopped"


def test_results_are_shown_even_if_they_cannot_be_saved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mouse = WatchedMouse()
    monkeypatch.setattr("webbrowser.open", Browser(mouse).open)
    monkeypatch.setattr(bench_run, "CHECKS", CHECKS[:1])

    exit_code = main(["bench", "--output", str(tmp_path / "missing" / "bench.json")], mouse)

    shown = capsys.readouterr()
    assert exit_code == 1
    assert "1 of 1 checks passed" in shown.out
    assert shown.err.startswith("Error: ")


def test_a_second_tab_is_ignored() -> None:
    def message(tab: str, x: float, started: bool) -> bench_page.PageMessage:
        return bench_page.PageMessage(
            tab=tab,
            events=[PageEvent(kind="move", x=x, y=0, t=0)],
            started=started,
            ping=0,
            scale=1,
            width=1,
            height=1,
            focused=True,
            browser="",
            sections={},
        )

    with bench_page.Page() as page:
        page.receive(message("second", 1, started=False))
        page.receive(message("first", 2, started=True))
        page.receive(message("second", 3, started=True))

        assert [event.x for event in page.events] == [2]
        assert page.latest and page.latest.tab == "first"


def test_closing_the_page_stops_the_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class ClosedEarly(Browser):
        def _talk(self) -> None:
            self.views.append({"ping": 0, "phase": "done"})  # So that it sends one message only.
            super()._talk()

    mouse = WatchedMouse()
    monkeypatch.setattr("webbrowser.open", ClosedEarly(mouse).open)
    monkeypatch.setattr(bench_page, "ANSWER_TIMEOUT_S", 0.1)

    assert main(["bench"], mouse) == 1
    assert "The page stopped answering" in capsys.readouterr().err
    assert mouse.calls == []


def test_closing_the_page_part_way_says_when(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class ClosingMouse(WatchedMouse):
        def press(self, button: Button) -> None:
            super().press(button)
            browser.closed.set()

    mouse = ClosingMouse()
    browser = Browser(mouse)
    monkeypatch.setattr("webbrowser.open", browser.open)
    monkeypatch.setattr(bench_page, "ANSWER_TIMEOUT_S", 0.3)
    checks = [check for check in CHECKS if check.name in ("Go straight there", "Left click")]
    monkeypatch.setattr(bench_run, "CHECKS", checks)

    assert main(["bench"], mouse) == 1
    error = capsys.readouterr().err
    assert '"Left click": The page stopped answering' in error


def test_other_web_pages_cannot_start_the_bench() -> None:
    with bench_page.Page() as page:
        address = page.url.rsplit("/", 1)[0]
        for body in (None, b"{}"):
            with pytest.raises(urllib.error.HTTPError, match="404"):
                urllib.request.urlopen(f"{address}/", body)


def test_the_page_has_every_section_a_check_aims_at() -> None:
    html = bench_page.PAGE_FILE.read_text(encoding="utf-8")

    for check in CHECKS:
        assert f'data-section="{check.section}"' in html
