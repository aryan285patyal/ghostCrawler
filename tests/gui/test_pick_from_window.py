"""Picking a point below an Open or Switch, in the whole GUI. It is measured from that window.

The scaling test runs this whole file again, because Qt reads the scale only when it starts.
"""

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence

import pytest
from gui.test_point_picker import LEFT, PRIMARY, RIGHT, ColouredScreen, PickerWindow, use_picker
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTreeWidget,
)

from ghostcrawler import (
    Action,
    App,
    Area,
    ClickAction,
    CloseAction,
    FakeAppsBackend,
    FakeMouseBackend,
    FakeWindow,
    MoveAction,
    OpenAction,
    Point,
    SwitchAction,
)
from ghostcrawler.gui.action_form import new_action
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.shared import ListedAction
from ghostcrawler.gui.window import MainWindow

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
BLANK = ClickAction(duration_s=0)
ON_DESKTOP, CANCEL = "Pick on the desktop", "Cancel"


@pytest.fixture
def notes() -> FakeWindow:
    return FakeWindow(NOTES, "List", area=Area(20, 30, 220, 180))


@pytest.fixture
def apps(notes: FakeWindow) -> FakeAppsBackend:
    return FakeAppsBackend([NOTES, BROWSER], [notes])


@pytest.fixture
def screen() -> ColouredScreen:
    return ColouredScreen()


@pytest.fixture
def mouse() -> FakeMouseBackend:
    return FakeMouseBackend(monitors=[PRIMARY, LEFT, RIGHT])


class Used:
    """The GUI while it is used as a person does, with the last Action of the list selected."""

    def __init__(self, gui: MainWindow) -> None:
        self.gui = gui
        [self.view] = gui.findChildren(ActionsView)
        [self.tree] = self.view.findChildren(QTreeWidget)
        gui.show()

    def load(self, *actions: Action | ListedAction) -> None:
        self.view._actions.edit(
            each if isinstance(each, ListedAction) else ListedAction.of(each) for each in actions
        )
        self.select(len(actions))

    def select(self, number: int) -> None:
        row = self.tree.topLevelItem(number - 1)
        assert row
        self.tree.setCurrentItem(row)

    def press(self, name: str) -> None:
        [button] = [each for each in self.gui.findChildren(QPushButton) if each.text() == name]
        button.click()

    def pick(self, use: Callable[[PickerWindow], object]) -> None:
        use_picker(lambda: self.press("Pick..."), use, "Under the pointer")

    @property
    def measured_from(self) -> QComboBox:
        [choice] = [
            each for each in self.view.findChildren(QComboBox) if each.accessibleName() == "From"
        ]
        return choice

    @property
    def shown_from(self) -> str:
        """What the point control says that the point is measured from."""
        choice = self.measured_from
        return choice.currentText() if choice.currentIndex() >= 0 else choice.placeholderText()

    @property
    def shown_point(self) -> tuple[str, ...]:
        entries = {each.accessibleName(): each.text() for each in self.view.findChildren(QLineEdit)}
        return entries["X"], entries["Y"]

    @property
    def actions(self) -> Sequence[Action | None]:
        return [item.action for item in self.view._actions.items]

    def run_all(self) -> list[str]:
        [countdown] = self.view.findChildren(QSpinBox)
        countdown.setValue(0)
        self.press("Run all")
        [button] = [e for e in self.view.findChildren(QPushButton) if e.text() == "Run all"]
        deadline = time.perf_counter() + 5
        while not button.isEnabled():
            assert time.perf_counter() < deadline
            QTest.qWait(5)
        rows = [self.tree.topLevelItem(row) for row in range(self.tree.topLevelItemCount())]
        return [row.text(2) for row in rows if row]


@pytest.fixture
def used(gui: MainWindow) -> Used:
    return Used(gui)


def click(area: Area, x: int, y: int) -> Callable[[PickerWindow], object]:
    return lambda open: open.click(*open.find(area, x, y))


@pytest.mark.parametrize("above", [SwitchAction(app="Notes"), OpenAction(app="notes")])
def test_a_point_picked_below_an_open_or_switch_counts_from_its_window(
    used: Used, above: Action
) -> None:
    used.load(above, BLANK)
    assert used.shown_from == "desktop"

    used.pick(click(PRIMARY, 120, 45))

    assert used.actions[1] == ClickAction(from_="window", x=100, y=15, duration_s=0)
    assert used.shown_from == "window" and used.shown_point == ("100", "15")


def test_it_hits_the_same_spot_after_the_window_has_moved(
    used: Used, notes: FakeWindow, mouse: FakeMouseBackend
) -> None:
    used.load(SwitchAction(app="Notes"), BLANK)
    used.pick(click(PRIMARY, 60, 45))

    notes.area = Area(-230, -80, -30, 70)

    assert [each[:4] for each in used.run_all()] == ["Done", "Done"]
    assert mouse.position() == Point(-190, -65)


def test_on_a_monitor_with_negative_coordinates_and_zoomed_in(
    used: Used, notes: FakeWindow
) -> None:
    notes.area = Area(-240, -100, -40, 50)  # Its corner is off the monitor.
    used.load(SwitchAction(app="Notes"), MoveAction(x=1, y=2))

    def use(open: PickerWindow) -> None:
        assert open.monitors.currentText().startswith("2: (-230, -90)")
        open.zoom_to("300%")
        open.scroll_towards(False, False)
        x, y = open.find(LEFT, 7, 9)
        open.move(x, y)
        assert open.text("point") == "Under the pointer: (17, 19) in the window"
        open.click(x + 2, y + 2)

    used.pick(use)

    assert used.actions[1] == MoveAction(from_="window", x=17, y=19)


def test_a_point_outside_the_window_is_refused_and_another_can_be_picked(used: Used) -> None:
    used.load(SwitchAction(app="Notes"), BLANK)

    def use(open: PickerWindow) -> None:
        assert '"List"' in open.text("message")
        open.zoom_to("100%")
        for (x, y), (across, down) in {
            (219, 100): (1, 0),
            (100, 179): (0, 1),
            (20, 100): (-1, 0),
            (100, 30): (0, -1),
        }.items():
            # The last pixel inside, because its outline is drawn over those next to it.
            at = open.find(PRIMARY, x, y)
            open.move(*at)
            assert "in the window" in open.text("point")
            beyond = at[0] + across, at[1] + down
            open.move(*beyond)
            assert "outside the window" in open.text("point")
            open.click(*beyond)
            assert open.window.isVisible()
            refusal = f'({x + across}, {y + down}) is outside the window "List"'
            assert refusal in open.text("message")
        open.click(*open.find(PRIMARY, 219, 179))

    used.pick(use)

    assert used.actions[1] == ClickAction(from_="window", x=199, y=149, duration_s=0)


def second_window(used: Used, apps: FakeAppsBackend, notes: FakeWindow) -> None:
    apps.open.append(FakeWindow(NOTES, "List of birds"))


def minimised(used: Used, apps: FakeAppsBackend, notes: FakeWindow) -> None:
    notes.minimised = True


def off_every_monitor(used: Used, apps: FakeAppsBackend, notes: FakeWindow) -> None:
    notes.area = Area(0, 500, 200, 650)


def refused(used: Used, apps: FakeAppsBackend, notes: FakeWindow) -> None:
    def refuse() -> Sequence[App]:
        raise OSError("Windows is busy")

    apps.apps = refuse  # type: ignore[method-assign]


def nothing(used: Used, apps: FakeAppsBackend, notes: FakeWindow) -> None:
    pass


@pytest.mark.parametrize(
    "above, change, reason",
    [
        (SwitchAction(app="Browser"), nothing, "Browser has no window"),
        (OpenAction(app="Browser"), nothing, "Browser has no window"),
        (SwitchAction(app="Notes", title="Map"), nothing, 'has "Map" in its title'),
        (SwitchAction(app="Notes"), second_window, "one has:\nList\nList of birds"),
        (OpenAction(app="Notes"), second_window, "several windows"),
        (SwitchAction(app="Nots"), nothing, 'no App called "Nots"'),
        (SwitchAction(app="Notes"), minimised, '"List" is minimised'),
        (SwitchAction(app="Notes"), off_every_monitor, '"List" is on no monitor'),
        (SwitchAction(app="Notes"), refused, "Windows is busy"),
        (new_action("open"), nothing, "The Open above has a mistake"),
    ],
)
def test_without_one_window_to_measure_from_the_desktop_is_offered(
    used: Used,
    apps: FakeAppsBackend,
    notes: FakeWindow,
    press_in_dialog: Callable[[str], list[str]],
    above: Action | ListedAction,
    change: Callable[[Used, FakeAppsBackend, FakeWindow], None],
    reason: str,
) -> None:
    before = ClickAction(from_="window", x=1, y=2, duration_s=0)
    used.load(above, before)
    change(used, apps, notes)

    messages = press_in_dialog(CANCEL)
    used.press("Pick...")
    assert len(messages) == 1 and reason in messages[0]
    assert used.actions[1] == before

    press_in_dialog(ON_DESKTOP)
    used.pick(click(PRIMARY, 120, 45))
    assert used.actions[1] == ClickAction(x=120, y=45, duration_s=0)
    assert used.shown_from == "desktop"


@pytest.mark.parametrize("above", [[], [SwitchAction(app="Notes"), CloseAction()]])
def test_a_point_with_no_window_above_it_is_one_on_the_desktop(
    used: Used, above: Sequence[Action]
) -> None:
    used.load(*above, ClickAction(from_="window", x=1, y=2), SwitchAction(app="Notes"))
    used.select(len(above) + 1)

    used.pick(click(PRIMARY, 120, 45))

    assert used.actions[len(above)] == ClickAction(x=120, y=45)


def test_the_nearest_open_or_switch_above_counts(used: Used, apps: FakeAppsBackend) -> None:
    apps.open.append(FakeWindow(BROWSER, "News", area=Area(100, 40, 200, 100)))
    used.load(SwitchAction(app="Notes"), SwitchAction(app="Browser"), BLANK, BLANK)

    used.pick(click(PRIMARY, 120, 45))

    assert used.actions[3] == ClickAction(from_="window", x=20, y=5, duration_s=0)


def test_cancelling_the_picker_changes_nothing(used: Used) -> None:
    before = ClickAction(x=1, y=2)
    used.load(SwitchAction(app="Notes"), before)

    used.pick(lambda open: open.button("Cancel").click())

    assert used.actions[1] == before and used.shown_from == "desktop"


def test_changing_what_a_point_counts_from_keeps_the_numbers(used: Used) -> None:
    used.load(SwitchAction(app="Notes"), ClickAction(x=1, y=2))

    for choice, from_ in (("window", "window"), ("desktop", None)):
        row = used.measured_from.findText(choice)
        used.measured_from.setCurrentIndex(row)
        used.measured_from.activated.emit(row)

        assert used.actions[1] == ClickAction.model_validate({"from": from_, "x": 1, "y": 2})
        assert used.shown_from == choice and used.shown_point == ("1", "2")


def test_a_window_that_moves_before_the_screenshot_is_measured_where_it_is_seen(
    used: Used, screen: ColouredScreen, notes: FakeWindow
) -> None:
    def move() -> None:
        notes.area = Area(50, 40, 250, 190)

    screen.on_grab = move
    used.load(SwitchAction(app="Notes"), BLANK)

    used.pick(click(PRIMARY, 120, 45))

    assert used.actions[1] == ClickAction(from_="window", x=70, y=5, duration_s=0)


def test_a_window_minimised_before_another_screenshot_keeps_the_one_shown(
    used: Used, notes: FakeWindow
) -> None:
    used.load(SwitchAction(app="Notes"), BLANK)

    def use(open: PickerWindow) -> None:
        notes.minimised = True
        open.monitors.setCurrentIndex(1)
        open.monitors.activated.emit(1)
        assert "is minimised" in open.text("message")
        assert open.monitors.currentText().startswith("1:")
        open.click(*open.find(PRIMARY, 120, 45))

    used.pick(use)

    assert used.actions[1] == ClickAction(from_="window", x=100, y=15, duration_s=0)


def test_a_window_that_goes_before_the_first_screenshot_is_explained(
    used: Used,
    screen: ColouredScreen,
    notes: FakeWindow,
    press_in_dialog: Callable[[str], list[str]],
) -> None:
    def go() -> None:
        notes.showing = False

    screen.on_grab = go
    used.load(SwitchAction(app="Notes"), BLANK)
    messages = press_in_dialog(CANCEL)

    used.press("Pick...")

    assert "is not there any more" in messages[0] and used.actions[1] == BLANK


def test_the_gui_stays_responsive_while_windows_lists_its_apps(
    used: Used, apps: FakeAppsBackend, screen: ColouredScreen
) -> None:
    answer = threading.Event()
    asked_in: list[threading.Thread] = []

    def slow() -> Sequence[App]:
        asked_in.append(threading.current_thread())
        answer.wait(10)
        return [NOTES]

    apps.apps = slow  # type: ignore[method-assign]
    used.load(SwitchAction(app="Notes"), BLANK)
    said: list[str] = []

    def cancel() -> None:  # Called by Qt, so it can only be if the GUI still answers.
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QDialog)
        said.extend(label.text() for label in dialog.findChildren(QLabel))
        [button] = dialog.findChildren(QPushButton)
        button.click()

    QTimer.singleShot(100, cancel)
    used.press("Pick...")
    answer.set()

    assert said == ["Looking for the window of Notes..."]
    assert used.actions[1] == BLANK and screen.grabbed == []
    # The form lists them too, to choose from.
    [thread] = [each for each in asked_in if each.name == "look for a window"]
    thread.join(5)
    assert not thread.is_alive()


@pytest.mark.skipif("QT_SCALE_FACTOR" in os.environ, reason="It is being run again already")
@pytest.mark.parametrize("scale", ["1.5", "2.25"])
def test_all_of_this_holds_at_other_display_scalings(scale: str) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__],
        env={**os.environ, "QT_SCALE_FACTOR": scale},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout
