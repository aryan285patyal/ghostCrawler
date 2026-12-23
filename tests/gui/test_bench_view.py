"""The Bench View, with a stand-in for `run_bench` in the real process. The Bench never runs."""

import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QLabel, QPushButton, QTreeWidget, QWidget

from ghostcrawler import Area, ClickAction, FakeMouseBackend
from ghostcrawler.bench import BenchReport, CheckReport
from ghostcrawler.bench.judging import Finding
from ghostcrawler.gui.bench_view import BENCH, BenchView
from ghostcrawler.gui.shared import Busy, FakeRunner, Shared
from ghostcrawler.gui.window import MainWindow

PATIENCE_S = 30
"""Starting a process can take seconds on a busy PC."""


def standing_in(body: str) -> str:
    """The real command, but with this as the body of `run_bench`."""
    lines = "\n".join(f"    {line}" for line in body.strip().splitlines())
    return f"""
import os, sys, time
from pathlib import Path
import ghostcrawler.bench
from ghostcrawler.bench import BenchError, BenchReport
from ghostcrawler.stopping import MouseStopped

def run_bench(mouse, keyboard):
{lines}

ghostcrawler.bench.run_bench = run_bench
{BENCH}
"""


def reporting(*checks: CheckReport) -> str:
    report = BenchReport(screen=Area(0, 0, 100, 100), scale=1, browser="none", checks=list(checks))
    return standing_in(f"return BenchReport.model_validate_json({report.model_dump_json()!r})")


WAITING = "print('Press Start on http://bench', flush=True)\ntime.sleep(60)"
PASSED = CheckReport(name="Left click", asks="", status="pass", findings=[Finding(True, "héld 🙂")])
FAILED = CheckReport(
    name="Trace a circle",
    asks="",
    status="fail",
    findings=[Finding(True, "took 3 s"), Finding(False, "landed 9 px from the target")],
)


@pytest.fixture(autouse=True)
def temporary_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def view_of(shared: Shared, empty_window: MainWindow) -> Callable[[str], BenchView]:
    """Shows a Bench View that runs the given code instead of the Bench."""

    def make(code: str) -> BenchView:
        view = BenchView(shared, code)
        empty_window.add_view(view)
        empty_window.show()
        return view

    return make


def button(view: QWidget, text: str) -> QPushButton:
    [found] = [b for b in view.findChildren(QPushButton) if b.text().replace("&", "") == text]
    return found


def press(view: QWidget, text: str) -> None:
    pressed: QAbstractButton = button(view, text)
    assert pressed.isEnabled()
    QTest.mouseClick(pressed, Qt.MouseButton.LeftButton)


def text_of(view: QWidget) -> str:
    return "\n".join(label.text() for label in view.findChildren(QLabel) if label.isVisible())


def wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + PATIENCE_S
    while not condition():
        assert time.monotonic() < deadline
        QTest.qWait(10)


def wait_for_text(view: QWidget, text: str) -> None:
    wait_for(lambda: text in text_of(view))


def wait_for_end(shared: Shared) -> None:
    wait_for(lambda: shared.guard.refusal is None)


def results(view: QWidget) -> list[tuple[str, str, list[tuple[str, str]]]]:
    [tree] = view.findChildren(QTreeWidget)
    top = [tree.topLevelItem(n) for n in range(tree.topLevelItemCount())]
    return [
        (
            check.text(0),
            check.text(1),
            [
                (finding.text(0), finding.text(1))
                for finding in (check.child(n) for n in range(check.childCount()))
                if finding
            ],
        )
        for check in top
        if check
    ]


def test_each_check_is_shown_with_its_findings(
    shared: Shared, view_of: Callable[[str], BenchView]
) -> None:
    view = view_of(reporting(PASSED, FAILED))

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert results(view) == [
        ("Left click", "Passed", [("héld 🙂", "Passed")]),
        (
            "Trace a circle",
            "Failed",
            [("took 3 s", "Passed"), ("landed 9 px from the target", "Failed")],
        ),
    ]
    assert "Failed: 1 of 2 checks passed" in text_of(view)


def test_it_passes_only_if_every_check_did(
    shared: Shared, view_of: Callable[[str], BenchView], temporary_folder: Path
) -> None:
    view = view_of(reporting(PASSED, PASSED))

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert "Passed: 2 of 2 checks passed" in text_of(view)
    assert list(temporary_folder.iterdir()) == []


@pytest.mark.parametrize(
    "body, shown",
    [
        ("raise MouseStopped('Esc was pressed')", "Stopped: Esc was pressed"),
        ("raise BenchError('No answer')", "Could not run: No answer"),
        ("raise OSError('no mouse')", "Could not run: no mouse"),
        ("raise ValueError('a bug')", "Could not run: ValueError: a bug"),
        ("os._exit(7)", "Could not run: It ended unexpectedly (code 7)"),
        ("os._exit(0)", "Could not run: It passed, but its report could not be read"),
    ],
)
def test_an_end_without_results_says_how_and_why(
    shared: Shared,
    view_of: Callable[[str], BenchView],
    temporary_folder: Path,
    body: str,
    shown: str,
) -> None:
    view = view_of(standing_in(body))

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert shown in text_of(view).splitlines()
    assert results(view) == []
    assert list(temporary_folder.iterdir()) == []


SERVER_ERROR = """
print('-' * 40, 'Exception occurred', 'Traceback (most recent call last):',
    'ConnectionResetError: closed', '-' * 40, sep='\\n', file=sys.stderr, flush=True)
"""
"""What the page's server prints when the browser drops a connection."""


@pytest.mark.parametrize(
    "body, shown, buttons_released",
    [
        ("raise MouseStopped('Esc was pressed')", "Stopped: Esc was pressed", False),
        ("raise BenchError('No answer')", "Could not run: No answer", False),
        ("raise ValueError('a bug')", "Could not run: ValueError: a bug", False),
        ("os._exit(1)", "Could not run: It ended unexpectedly (code 1)", True),
        ("os._exit(3)", "Could not run: It ended unexpectedly (code 3)", True),
        ("os._exit(7)", "Could not run: It ended unexpectedly (code 7)", True),
    ],
)
def test_errors_from_the_pages_server_do_not_hide_how_it_ended(
    shared: Shared,
    mouse: FakeMouseBackend,
    view_of: Callable[[str], BenchView],
    body: str,
    shown: str,
    buttons_released: bool,
) -> None:
    view = view_of(standing_in(SERVER_ERROR + body))

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert shown in text_of(view).splitlines()
    released = [("release", "left"), ("release", "right")]
    assert mouse.calls == (released if buttons_released else [])


def test_a_damaged_report_is_not_shown(shared: Shared, view_of: Callable[[str], BenchView]) -> None:
    view = view_of("import sys; from pathlib import Path; Path(sys.argv[-1]).write_text('{\"scr')")

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert "its report could not be read" in text_of(view)


def test_a_process_that_cannot_start_is_explained(
    shared: Shared, view_of: Callable[[str], BenchView], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise OSError("not enough memory")

    view = view_of(standing_in(WAITING))
    monkeypatch.setattr(subprocess, "Popen", refuse)

    press(view, "Start the Bench")

    assert "Could not run: not enough memory" in text_of(view)
    assert shared.guard.refusal is None and button(view, "Start the Bench").isEnabled()


def test_the_view_says_beforehand_what_not_to_do(view_of: Callable[[str], BenchView]) -> None:
    view = view_of(standing_in(WAITING))

    assert "keep your hands off the mouse and keyboard" in text_of(view)
    assert "pause anything that shares the mouse" in text_of(view)


def test_it_can_be_cancelled_while_it_waits_and_started_again(
    shared: Shared,
    mouse: FakeMouseBackend,
    view_of: Callable[[str], BenchView],
    temporary_folder: Path,
    tmp_path: Path,
) -> None:
    pid = tmp_path / "pid"
    view = view_of(standing_in(f"Path({str(pid)!r}).write_text(str(os.getpid()))\n{WAITING}"))
    assert not button(view, "Cancel").isEnabled()

    for _ in range(2):
        press(view, "Start the Bench")
        assert not button(view, "Start the Bench").isEnabled()
        wait_for_text(view, "Press Start on http://bench")
        assert is_running(int(pid.read_text()))

        press(view, "Cancel")
        wait_for_end(shared)

        assert "Cancelled" in text_of(view).splitlines()
        assert not is_running(int(pid.read_text()))
        assert list(temporary_folder.iterdir()) == []
        assert not button(view, "Cancel").isEnabled()
    assert mouse.calls == []


def test_it_can_be_cancelled_before_the_process_has_got_going(
    shared: Shared, view_of: Callable[[str], BenchView]
) -> None:
    view = view_of(standing_in(WAITING))

    press(view, "Start the Bench")
    press(view, "Cancel")
    wait_for_end(shared)

    assert "Cancelled" in text_of(view).splitlines()


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has this mouse")
def test_a_cancel_just_after_start_was_pressed_leaves_no_button_pressed(
    shared: Shared, view_of: Callable[[str], BenchView], tmp_path: Path
) -> None:
    """With the real mouse's own code in the process, except that what it would send to Windows
    is only noted."""
    sent = tmp_path / "sent"
    view = view_of(
        standing_in(
            f"""
from ghostcrawler import windows
def note(flags, dx=0, dy=0):
    with Path({str(sent)!r}).open("a") as file:
        file.write(f"{{flags}} ")
windows._send = note
windows._buttons_are_swapped = lambda: False
mouse = windows.WindowsMouseBackend()
mouse.press("left")
mouse.press("right")
print("pressed", flush=True)
time.sleep(60)
"""
        )
    )
    press(view, "Start the Bench")
    wait_for_text(view, "pressed")

    press(view, "Cancel")
    wait_for_end(shared)

    # Left down, right down, left up, right up, as Windows numbers them.
    assert sent.read_text().split() == ["2", "8", "4", "16"]


IGNORING = "import signal\nsignal.signal(signal.SIGBREAK, signal.SIG_IGN)\n" + WAITING


def test_a_process_that_does_not_end_is_killed_and_the_buttons_released(
    shared: Shared,
    mouse: FakeMouseBackend,
    view_of: Callable[[str], BenchView],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ghostcrawler.gui.bench_view.KILL_AFTER_MS", 200)
    released_before_the_end: list[bool] = []
    view = view_of(standing_in(IGNORING))
    press(view, "Start the Bench")
    wait_for_text(view, "Press Start on http://bench")
    shared.guard.changed.connect(lambda: released_before_the_end.append(bool(mouse.calls)))

    press(view, "Cancel")
    wait_for_end(shared)

    assert "Cancelled" in text_of(view).splitlines()
    assert mouse.calls == [("release", "left"), ("release", "right")]
    assert released_before_the_end == [True]


def test_the_user_is_told_if_the_buttons_cannot_be_released(
    shared: Shared,
    mouse: FakeMouseBackend,
    view_of: Callable[[str], BenchView],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_: str) -> None:
        raise OSError("not accepted")

    monkeypatch.setattr(mouse, "release", refuse)
    view = view_of(standing_in("os._exit(7)"))

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert "The left mouse button may still be pressed" in text_of(view)
    assert "The right mouse button may still be pressed" in text_of(view)


def test_closing_the_gui_ends_the_process_first(
    shared: Shared, empty_window: MainWindow, view_of: Callable[[str], BenchView], tmp_path: Path
) -> None:
    pid = tmp_path / "pid"
    view = view_of(standing_in(f"Path({str(pid)!r}).write_text(str(os.getpid()))\n{WAITING}"))
    press(view, "Start the Bench")
    wait_for_text(view, "Press Start on http://bench")

    empty_window.close()
    assert empty_window.isVisible()
    wait_for(lambda: not empty_window.isVisible())

    assert not is_running(int(pid.read_text()))


def test_the_window_goes_on_responding_meanwhile(
    shared: Shared, view_of: Callable[[str], BenchView]
) -> None:
    view = view_of(standing_in(WAITING))
    ticks: list[float] = []
    timer = QTimer(view, interval=10)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    press(view, "Start the Bench")
    timer.start()
    wait_for_text(view, "Press Start on http://bench")
    press(view, "Cancel")
    wait_for_end(shared)

    assert len(ticks) > 10
    assert max(later - earlier for earlier, later in pairwise(ticks)) < 1


def test_much_output_does_not_block_it(
    shared: Shared, view_of: Callable[[str], BenchView]
) -> None:
    view = view_of(standing_in("print('x' * 1_000_000)\nraise MouseStopped('Esc was pressed')"))

    press(view, "Start the Bench")
    wait_for_end(shared)

    assert "Stopped: Esc was pressed" in text_of(view)


def test_it_cannot_start_during_a_run_nor_a_run_during_it(
    shared: Shared, runner: FakeRunner, view_of: Callable[[str], BenchView]
) -> None:
    view = view_of(standing_in(WAITING))
    runner.run([ClickAction()], 0)
    assert not button(view, "Start the Bench").isEnabled()
    assert not button(view, "Cancel").isEnabled()
    assert "Cannot start while a run is going on" in text_of(view)

    runner.end()
    assert "Cannot start" not in text_of(view)
    press(view, "Start the Bench")
    with pytest.raises(Busy, match="while the Bench is going on"):
        runner.run([ClickAction()], 0)

    press(view, "Cancel")
    wait_for_end(shared)
    runner.run([ClickAction()], 0)
    assert len(runner.runs) == 2


def test_starting_again_clears_the_old_results(
    shared: Shared, view_of: Callable[[str], BenchView]
) -> None:
    view = view_of(reporting(PASSED))
    press(view, "Start the Bench")
    wait_for_end(shared)
    assert len(results(view)) == 1

    press(view, "Start the Bench")
    assert results(view) == []
    wait_for_end(shared)
    assert len(results(view)) == 1


def is_running(pid: int) -> bool:
    if sys.platform != "win32":
        return Path(f"/proc/{pid}").exists()
    listed = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=True
    )
    return str(pid) in listed.stdout
