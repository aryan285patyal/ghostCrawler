"""Types with the real keyboard, into its own window. Run with: uv run pytest -m real_keyboard"""

import ctypes
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from statistics import mean, pstdev
from typing import Any, TypeVar

import pytest

from ghostcrawler import ActionResult, ClickAction, MouseStopped, Point, TypeAction, perform, perform_all
from ghostcrawler.backend import real_mouse
from ghostcrawler.bench.checks import CHECKS
from ghostcrawler.bench.judging import PageEvent, Seen
from ghostcrawler.keyboard import real_keyboard

T = TypeVar("T")

pytestmark = [
    pytest.mark.real_keyboard,
    pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows keyboard"),
]


def user32() -> Any:
    return getattr(ctypes, "windll").user32


class TextBox:
    """A text box of the test's own, so that nothing is typed anywhere else.

    A plain Windows one, because tkinter's added characters of its own under Wine.
    """

    def __init__(self, title: str, shown: bool = True) -> None:
        # On top of others; an ordinary window; of several lines, where Enter starts a new one.
        styles = 0x8, 0x00CF0000 | 0x4 | 0x1000
        self.title = title
        place = [200, 200, 500, 300]
        create = user32().CreateWindowExW
        create.restype = ctypes.c_void_p
        window = create(styles[0], "EDIT", title, styles[1], *place, None, None, None, None)
        assert window
        self.window = ctypes.c_void_p(window)
        user32().SetWindowTextW(self.window, title)
        if shown:
            self.show()

    def show(self) -> None:
        user32().ShowWindow(self.window, 5)
        user32().SetForegroundWindow(self.window)

    def clear(self) -> None:
        user32().SetWindowTextW(self.window, "")

    def text(self) -> str:
        text = ctypes.create_unicode_buffer(500)
        user32().GetWindowTextW(self.window, text, len(text))
        return text.value.replace("\r\n", "\n")

    def close(self) -> None:
        user32().DestroyWindow(self.window)


def watch(act: Callable[[], T], on_key: Callable[[int, int, int], None] | None = None) -> T:
    """Do something in the background while the test's windows receive what is typed."""
    from ctypes import wintypes

    message = wintypes.MSG()
    with ThreadPoolExecutor() as background:
        acting = background.submit(act)
        settled = 0
        while settled < 200:  # A little longer, for the last keys to arrive.
            while user32().PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user32().TranslateMessage(ctypes.byref(message))
                user32().DispatchMessageW(ctypes.byref(message))
                if on_key and message.message in (0x0100, 0x0102):  # WM_KEYDOWN, WM_CHAR
                    on_key(message.message, message.wParam, message.time)
            time.sleep(0.001)
            settled += acting.done()
        return acting.result()


# A click brings the window to the front, which Windows may not let a program do by itself.
CLICK = ClickAction(x=450, y=350, duration_s=0)


@pytest.fixture
def box() -> Iterator[TextBox]:
    real_mouse()  # Makes positions physical pixels, before the window is placed.
    box = TextBox("GhostCrawler typing test")
    try:
        assert watch(lambda: perform(CLICK)).ok
        front = real_keyboard().front_window()
        if front is None or front.id != box.window.value:
            pytest.skip("another window is in front of the test window")
        box.clear()
        yield box
    finally:
        box.close()


def test_text_arrives_exactly(box: TextBox) -> None:
    text = "Héllo, Wörld! ñ ß € Ω я 🙂 [@#{}\\]\n\tSecond line"

    result = watch(lambda: perform(TypeAction(text=text, words_per_minute=600)))

    assert result.ok, result.error
    assert box.text() == text


def test_a_click_and_typing_in_one_go(box: TextBox) -> None:
    typing = TypeAction(text="abc", words_per_minute=600)

    results = watch(lambda: list(perform_all([CLICK, typing])))

    assert [result.error for result in results] == [None, None]
    assert box.text() == "abc"


def test_typing_takes_the_requested_time(box: TextBox) -> None:
    result = watch(lambda: perform(TypeAction(text="x" * 51, words_per_minute=300)))

    assert result.ok, result.error
    assert result.duration_s == pytest.approx(2, rel=0.05)


@pytest.mark.parametrize("variation", [0.0, 0.5])
def test_real_key_intervals_follow_the_requested_rhythm(box: TextBox, variation: float) -> None:
    text = "abc def. ghi jkl. mno pqr. stu vwx."
    times: list[int] = []
    action = TypeAction(text=text, words_per_minute=150, gap_variation=variation, typos=0, seed=12)
    def observe(message: int, key: int, timestamp: int) -> None:
        if message == 0x0102:
            times.append(timestamp)

    result = watch(lambda: perform(action), observe)
    assert result.ok and box.text() == text
    assert len(times) == len(text)
    gaps = [b - a for a, b in pairwise(times)]
    assert mean(gaps) == pytest.approx(80, rel=0.1)
    spread = pstdev(gaps) / mean(gaps)
    print(f"variation {variation}, mean {mean(gaps):.1f} ms, spread {spread:.1%}")
    if variation:
        assert spread > 0.2
        words = [gap for c, gap in zip(text, gaps) if c == " "]
        inside = [gap for c, gap in zip(text, gaps) if c.isalpha()]
        assert mean(words) > mean(inside)
    else:
        assert spread < 0.2


def test_real_backspaces_correct_typos_before_enter_and_tab(box: TextBox) -> None:
    text = "Write\nNotes\tDone"
    events: list[str] = []

    def observe(message: int, key: int, timestamp: int) -> None:
        if message != 0x0102:
            return
        character = chr(key)
        if character in ("\r", "\t"):
            assert box.text() == text[:len(box.text())]
        events.append(character)

    action = TypeAction(text=text, words_per_minute=100, typos=100, seed=21)
    result = watch(lambda: perform(action), observe)
    assert result.ok and result.typed_characters == len(text)
    assert box.text() == text
    assert events.count("\b") == sum(c.isalpha() for c in text)
    assert events.count("\r") == events.count("\t") == 1
    print(f"{events.count(chr(8))} real Backspaces and exact final text")


def test_the_bench_judges_real_windows_typing_and_correction(box: TextBox) -> None:
    """Feed the Bench the changes received by a real edit control, including Backspace."""
    events: list[PageEvent] = []
    point = Point(0, 0)

    def observe(message: int, key: int, timestamp: int) -> None:
        if message == 0x0100 and key == 8:
            events.append(PageEvent(kind="keydown", x=0, y=0, t=timestamp, key="backspace"))
        elif message == 0x0102:
            # Windows can deliver the halves of an emoji separately.
            text = box.text()
            if not text or not 0xD800 <= ord(text[-1]) <= 0xDFFF:
                events.append(PageEvent(kind="text", x=0, y=0, t=timestamp, text=text))

    for name in ("Type text", "Correct a typo"):
        check = next(check for check in CHECKS if check.name == name)
        events.clear()
        result = watch(lambda: perform(check.action(point)), observe)
        findings = check.judge(Seen(events, point, point, 1), result)
        assert all(finding.ok for finding in findings), findings
        print(name, [finding.detail for finding in findings])


def press_escape() -> None:
    for flags in (0, 2):
        user32().keybd_event(0x1B, 0, flags, 0)
        time.sleep(0.03)


def push_the_mouse() -> None:
    for _ in range(30):
        user32().mouse_event(1, 5, 5, 0, 0)
        time.sleep(0.007)


@pytest.mark.parametrize(
    ("act", "reason"), [(press_escape, "Esc"), (push_the_mouse, "by hand")]
)
def test_the_user_can_stop_typing(box: TextBox, act: Callable[[], None], reason: str) -> None:
    def act_soon() -> None:
        time.sleep(0.5)
        act()

    def run() -> None:
        with ThreadPoolExecutor() as user:
            user.submit(act_soon)
            with pytest.raises(MouseStopped, match=reason):
                perform(TypeAction(text="x" * 60, words_per_minute=120, typos=0))

    watch(run)

    assert 2 <= len(box.text()) <= 10  # 0.1 seconds for each.


def test_nothing_is_typed_into_a_window_that_comes_to_the_front(box: TextBox) -> None:
    other = TextBox("Another window", shown=False)
    try:

        def run() -> ActionResult:
            with ThreadPoolExecutor() as program:
                program.submit(lambda: time.sleep(0.55)).add_done_callback(lambda _: other.show())
                return perform(TypeAction(text="x" * 40, words_per_minute=120, typos=0))

        result = watch(run)
        # Its title is its text. It appears half-way between two characters, but on a busy
        # computer that can still be the moment that one is typed.
        extra = other.text().replace(other.title, "")
    finally:
        other.close()

    assert not result.ok
    assert 'Another window" came to the front' in (result.error or "")
    assert 2 <= result.typed_characters <= 10
    assert len(extra) <= 1
