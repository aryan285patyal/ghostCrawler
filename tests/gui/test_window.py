import os
import subprocess
import sys
from collections.abc import Callable

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QListWidget, QMainWindow, QWidget

from ghostcrawler import (
    Area,
    ClickAction,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    HoldAction,
    MoveAction,
    TypeAction,
    capture,
)
from ghostcrawler.cli import main
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.bench_view import BenchView
from ghostcrawler.gui.screenshot_view import ScreenshotView
from ghostcrawler.gui.settings_view import SettingsView
from ghostcrawler.gui.shared import (
    ActionList,
    Busy,
    FakeRunner,
    ListedAction,
    RunEnd,
    Shared,
    View,
    WindowControl,
    numbered_monitors,
)
from ghostcrawler.gui.window import MainWindow


class StandInView:
    has_unsaved_changes = False

    def __init__(self, title: str) -> None:
        self.title = title
        self.widget = QLineEdit()


def sidebar_of(window: QWidget) -> QListWidget:
    [sidebar] = window.findChildren(QListWidget, "sidebar")
    return sidebar


def views_showing(window: QWidget) -> list[str]:
    views: list[View] = [
        *window.findChildren(ActionsView),
        *window.findChildren(SettingsView),
        *window.findChildren(ScreenshotView),
        *window.findChildren(BenchView),
    ]
    return [view.title for view in views if view.widget.isVisible()]


def choose(window: QWidget, title: str) -> None:
    """Click a View in the sidebar."""
    sidebar = sidebar_of(window)
    [item] = sidebar.findItems(title, Qt.MatchFlag.MatchExactly)
    where: QPoint = sidebar.visualItemRect(item).center()
    QTest.mouseClick(sidebar.viewport(), Qt.MouseButton.LeftButton, pos=where)


def test_the_command_opens_the_window_on_the_actions_view(
    mouse: FakeMouseBackend, keyboard: FakeKeyboardBackend, screen: FakeScreen
) -> None:
    seen: list[tuple[bool, list[str], str]] = []

    def look_and_close() -> None:
        [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMainWindow)]
        sidebar = sidebar_of(window)
        titles = [sidebar.item(row).text() for row in range(sidebar.count())]
        seen.append((window.isVisible(), titles, sidebar.currentItem().text()))
        window.close()

    QTimer.singleShot(0, look_and_close)

    assert main(["gui"], mouse, screen, keyboard) == 0
    assert seen == [(True, ["Actions", "Settings", "Screenshot", "Bench"], "Actions")]
    assert mouse.calls == [] and keyboard.typed == []


def test_without_pyside6_the_command_names_the_extra_to_install(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "PySide6", None)  # As if it were not installed.

    assert main(["gui"], FakeMouseBackend()) == 1
    assert "uv sync --extra gui" in capsys.readouterr().err
    assert main(["mouse", "position"], FakeMouseBackend()) == 0


def test_nothing_outside_the_gui_loads_pyside6() -> None:
    code = """
import importlib, pkgutil, sys
import ghostcrawler
from ghostcrawler.cli import main
main(["settings", "show"])
for module in pkgutil.walk_packages(ghostcrawler.__path__, "ghostcrawler."):
    windows_only = "windows" in module.name and sys.platform != "win32"
    if not windows_only and module.name.split(".")[1] not in ("gui", "__main__"):
        importlib.import_module(module.name)
assert not [name for name in sys.modules if name.startswith(("PySide6", "shiboken6"))]
"""
    subprocess.run([sys.executable, "-c", code], check=True, stdout=subprocess.DEVNULL)


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has DPI awareness")
@pytest.mark.parametrize("first", ["Qt", "the mouse"])
def test_the_real_mouse_backend_starts_with_qt_loaded(first: str) -> None:
    # In a program of its own, because this can only be set once. It opens no window, and only
    # makes the backend, which neither reads nor moves the mouse.
    steps = ["app = QApplication([])", "WindowsMouseBackend()"]
    code = "\n".join(
        [
            "from PySide6.QtWidgets import QApplication",
            "from ghostcrawler.windows import WindowsMouseBackend",
            *(steps if first == "Qt" else reversed(steps)),
            "WindowsMouseBackend()",
            "assert app.platformName() == 'windows'",
        ]
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "QT_QPA_PLATFORM": "windows"},
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stderr) == (0, "")


@pytest.mark.parametrize("title", ["Actions", "Settings", "Screenshot", "Bench"])
def test_each_view_can_be_reached_with_the_mouse_and_with_the_keyboard(
    gui: MainWindow, title: str
) -> None:
    gui.show()
    sidebar = sidebar_of(gui)
    row = ["Actions", "Settings", "Screenshot", "Bench"].index(title)
    last = 3 - row  # From the far end, so that every View is really switched to.
    sidebar.setCurrentRow(last)
    before = views_showing(gui)

    choose(gui, title)
    with_mouse = views_showing(gui)
    sidebar.setCurrentRow(last)
    for _ in range(abs(row - last)):
        QTest.keyClick(sidebar, Qt.Key.Key_Down if row > last else Qt.Key.Key_Up)
    with_keyboard = views_showing(gui)

    assert len(before) == 1 and before != [title]
    assert with_mouse == with_keyboard == [title]


def test_the_sidebar_has_the_focus_at_first(gui: MainWindow) -> None:
    gui.show()

    assert gui.focusWidget() is sidebar_of(gui)


def test_what_was_entered_in_a_view_is_still_there_after_switching_away_and_back(
    empty_window: MainWindow,
) -> None:
    first, second = StandInView("First"), StandInView("Second")
    empty_window.add_view(first)
    empty_window.add_view(second)
    empty_window.show()
    QTest.keyClicks(first.widget, "hello")

    choose(empty_window, "Second")
    assert second.widget.isVisible() and not first.widget.isVisible()
    choose(empty_window, "First")

    assert first.widget.isVisible() and first.widget.text() == "hello"


def test_closing_without_unsaved_changes_does_not_ask(empty_window: MainWindow) -> None:
    empty_window.add_view(StandInView("First"))
    empty_window.show()

    assert empty_window.close()
    assert not empty_window.isVisible()


@pytest.mark.parametrize("button, stays_open", [("Cancel", True), ("Discard", False)])
def test_closing_with_unsaved_changes_asks_first(
    empty_window: MainWindow,
    press_in_dialog: Callable[[str], list[str]],
    button: str,
    stays_open: bool,
) -> None:
    changed, unchanged = StandInView("First"), StandInView("Second")
    changed.has_unsaved_changes = True
    empty_window.add_view(changed)
    empty_window.add_view(unchanged)
    empty_window.show()
    asked = press_in_dialog(button)

    empty_window.close()

    [question] = asked
    assert "First" in question and "Second" not in question
    assert empty_window.isVisible() == stays_open


def test_an_edited_list_of_actions_counts_as_unsaved(
    shared: Shared, empty_window: MainWindow, press_in_dialog: Callable[[str], list[str]]
) -> None:
    empty_window.add_view(ActionsView(shared))
    empty_window.show()
    shared.actions.edit([ListedAction.of(MoveAction(x=1, y=2))])
    asked = press_in_dialog("Discard")

    empty_window.close()

    assert len(asked) == 1 and "Actions" in asked[0]


def test_closing_during_a_run_stops_it_and_waits_for_its_end(
    shared: Shared, runner: FakeRunner, empty_window: MainWindow
) -> None:
    empty_window.show()
    runner.run([HoldAction(hold_s=60)], countdown_s=0)

    empty_window.close()
    QApplication.processEvents()
    assert runner.stops_asked == 1
    assert empty_window.isVisible()

    runner.end(RunEnd("stopped", "Esc was pressed", 1))
    QApplication.processEvents()
    assert not empty_window.isVisible()


def test_closing_during_a_run_asks_about_unsaved_changes_only_once_it_has_ended(
    runner: FakeRunner, empty_window: MainWindow, press_in_dialog: Callable[[str], list[str]]
) -> None:
    """Otherwise the Actions still going on could click in the dialog."""
    view = StandInView("First")
    view.has_unsaved_changes = True
    empty_window.add_view(view)
    empty_window.show()
    runner.run([HoldAction(hold_s=60)], countdown_s=0)
    asked = press_in_dialog("Cancel")

    empty_window.close()
    QTest.qWait(30)
    assert asked == []

    runner.end(RunEnd("stopped", "Esc was pressed", 1))
    QTest.qWait(30)
    assert len(asked) == 1
    assert empty_window.isVisible()

    # It was a single request to close, which is over now.
    runner.run([HoldAction(hold_s=60)], countdown_s=0)
    runner.end()
    QTest.qWait(30)
    assert empty_window.isVisible()


def test_the_window_stays_open_if_what_is_going_on_cannot_be_asked_to_stop(
    shared: Shared, empty_window: MainWindow
) -> None:
    def fail() -> None:
        raise OSError("no such process")

    empty_window.show()
    shared.guard.begin("the Bench", fail)

    with pytest.raises(OSError, match="no such process"):
        empty_window.close()

    assert empty_window.isVisible()


def test_the_command_goes_on_while_no_window_shows(
    mouse: FakeMouseBackend, keyboard: FakeKeyboardBackend, screen: FakeScreen
) -> None:
    """Such as during a screenshot, when closing another window must not end it."""
    steps: list[str] = []

    def hide() -> None:
        [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMainWindow)]
        window.hide()
        other = QWidget()
        other.show()
        other.close()
        steps.append("hidden")
        QTimer.singleShot(50, window.show)
        QTimer.singleShot(60, lambda: steps.append("back"))
        QTimer.singleShot(70, window.close)

    QTimer.singleShot(0, hide)

    assert main(["gui"], mouse, screen, keyboard) == 0
    assert steps == ["hidden", "back"]


def test_only_one_thing_can_go_on_at_a_time(shared: Shared, runner: FakeRunner) -> None:
    changes: list[str | None] = []
    shared.guard.changed.connect(lambda: changes.append(shared.guard.refusal))
    shared.guard.begin("the Bench", lambda: None)

    with pytest.raises(Busy, match="Cannot start while the Bench is going on"):
        shared.runner.run([ClickAction()], 3)
    assert runner.runs == []

    shared.guard.end()
    shared.runner.run([ClickAction()], 3)
    assert runner.runs == [([ClickAction()], 3)]
    assert changes == [
        "Cannot start while the Bench is going on",
        None,
        "Cannot start while a run is going on",
    ]


@pytest.mark.parametrize("maximised", [False, True])
@pytest.mark.parametrize("away", [WindowControl.minimise, WindowControl.hide])
def test_the_window_comes_back_as_it_was(
    empty_window: MainWindow, away: Callable[[WindowControl], None], maximised: bool
) -> None:
    control = WindowControl(empty_window)
    empty_window.showMaximized() if maximised else empty_window.show()

    away(control)
    assert empty_window.isMinimized() or not empty_window.isVisible()
    control.bring_back()

    assert empty_window.isVisible() and not empty_window.isMinimized()
    assert empty_window.isMaximized() == maximised


def test_the_list_of_actions_knows_whether_it_has_unsaved_changes() -> None:
    actions = ActionList()
    states: list[bool] = []
    actions.changed.connect(lambda: states.append(actions.has_unsaved_changes))

    actions.load([MoveAction(x=1, y=2), ClickAction()])
    actions.edit(actions.items[1:])
    actions.mark_saved()

    assert states == [False, True, False]
    assert actions.actions == [ClickAction()]


def test_a_listed_action_has_only_the_fields_that_were_filled_in() -> None:
    listed = ListedAction.of(MoveAction(x=1, y=2, speed=None))

    assert listed.fields == {"type": "move", "x": 1, "y": 2}


def test_a_list_with_a_mistake_has_no_actions_to_run() -> None:
    actions = ActionList()

    actions.edit([ListedAction.of(ClickAction()), ListedAction({"type": "move", "x": "ten"}, None)])

    assert actions.actions is None


def test_text_to_type_is_not_in_what_a_listed_action_prints() -> None:
    assert "hunter2" not in repr(ListedAction.of(TypeAction(text="hunter2")))


def test_monitors_have_the_numbers_that_a_capture_takes() -> None:
    areas = [Area(1920, 0, 2020, 100), Area(-100, -50, 0, 50), Area(0, 0, 1920, 1080)]
    screen = FakeScreen(Image.new("RGB", (2120, 1130)), areas)

    monitors = numbered_monitors(screen)

    assert monitors == {1: areas[2], 2: areas[1], 3: areas[0]}
    assert all(capture(number, screen).area == area for number, area in monitors.items())
