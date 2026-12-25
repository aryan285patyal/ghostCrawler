"""The scaling test runs this whole file again, because Qt reads the scale only when it starts."""

import os
import random
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QPushButton,
    QTreeWidget,
    QWidget,
)

from ghostcrawler import (
    Area,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    Point,
    capture,
)
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.hidden_capture import HiddenCapture
from ghostcrawler.gui.point_picker import ScreenshotPointPicker
from ghostcrawler.gui.shared import WindowControl
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.screen import crop

PRIMARY, LEFT, RIGHT = Area(0, 0, 250, 200), Area(-230, -90, 0, 80), Area(250, 0, 400, 100)
DESKTOP = Area(-230, -90, 400, 200)
BLUE = {PRIMARY: 77, LEFT: 78, RIGHT: 79}
"""The blue of every pixel of each monitor, which nothing else in the window has.

Red is how far the pixel is from the left of its monitor, and green how far from the top."""


class ColouredScreen(FakeScreen):
    """Three monitors where the colour tells the pixel. They can fail or be unplugged."""

    def __init__(self) -> None:
        desktop = Image.new("RGB", (DESKTOP.width, DESKTOP.height))
        for area, blue in BLUE.items():
            image = Image.new("RGB", (area.width, area.height))
            image.putdata([(x, y, blue) for y in range(area.height) for x in range(area.width)])
            desktop.paste(image, (area.left - DESKTOP.left, area.top - DESKTOP.top))
        super().__init__(desktop, [RIGHT, LEFT, PRIMARY])
        self.failure: OSError | None = None
        self.grabbed: list[Area] = []
        self.on_grab: Callable[[], None] = lambda: None

    def monitors(self) -> list[Area]:
        return list(self._monitors)

    def unplug(self, area: Area) -> None:
        self._monitors = [each for each in self._monitors if each != area]

    def grab(self, area: Area) -> Image.Image:
        self.on_grab()
        if self.failure:
            raise self.failure
        self.grabbed.append(area)
        return crop(self._desktop, DESKTOP, area)  # Also right once a monitor is unplugged.


class PickerWindow:
    """The picker's window while it is open, used in physical pixels like a real mouse."""

    def __init__(self, window: QWidget) -> None:
        self.window = window
        self.scale = window.devicePixelRatio()

    def picture(self) -> QImage:
        QApplication.processEvents()
        return self.window.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)

    def find(self, area: Area, x: int, y: int) -> tuple[int, int]:
        """The first place in the window where that pixel of a monitor's image is seen."""
        picture = self.picture()
        content, colour = bytes(picture.constBits()), bytes([BLUE[area], y, x])
        at = content.find(colour)
        while at % 4 and at >= 0:
            at = content.find(colour, at + 1)
        assert at >= 0, f"({x}, {y}) is not to be seen"
        return at % picture.bytesPerLine() // 4, at // picture.bytesPerLine()

    def mouse(self, kind: QEvent.Type, x: int, y: int, *buttons: Qt.MouseButton) -> None:
        where = QPointF(x / self.scale, y / self.scale)
        handle = self.window.windowHandle()
        assert handle is not None
        button, held = buttons or (Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
        everywhere = QPointF(handle.position()) + where
        no_key = Qt.KeyboardModifier.NoModifier
        event = QMouseEvent(kind, where, everywhere, button, held, no_key)
        QApplication.sendEvent(handle, event)

    def move(self, x: int, y: int) -> None:
        self.mouse(QEvent.Type.MouseMove, x, y)

    def click(self, x: int, y: int) -> None:
        left = Qt.MouseButton.LeftButton
        self.move(x, y)
        self.mouse(QEvent.Type.MouseButtonPress, x, y, left, left)
        self.mouse(QEvent.Type.MouseButtonRelease, x, y, left, Qt.MouseButton.NoButton)

    def button(self, name: str) -> QPushButton:
        [button] = [b for b in self.window.findChildren(QPushButton) if b.text() == name]
        return button

    def zoom_to(self, zoom: str) -> None:
        self.button("100%").click()
        way = "Zoom in" if int(zoom.removesuffix("%")) > 100 else "Zoom out"
        while zoom not in [label.text() for label in self.window.findChildren(QLabel)]:
            assert self.button(way).isEnabled()
            self.button(way).click()

    def scroll_towards(self, right: bool, bottom: bool) -> None:
        QApplication.processEvents()  # Until then the window may not have its real size.
        found = self.window.findChildren(QAbstractScrollArea)
        [area] = [each for each in found if each.accessibleName() == "Image"]
        across, down = area.horizontalScrollBar(), area.verticalScrollBar()
        across.setValue(across.maximum() if right else 0)
        down.setValue(down.maximum() if bottom else 0)

    @property
    def monitors(self) -> QComboBox:
        [choice] = self.window.findChildren(QComboBox)
        return choice

    def choose(self, text: str) -> None:
        """Choose a monitor with the keyboard, by the start of its name."""
        while not self.monitors.currentText().startswith(text):
            QTest.keyClick(self.monitors, Qt.Key.Key_Down)

    def text(self, name: str) -> str:
        [label] = self.window.findChildren(QLabel, name)
        return label.text()

    @property
    def point(self) -> str:
        """The coordinates it shows, or "" if there are none."""
        shown = re.search(r"\(-?\d+, -?\d+\)", self.text("point"))
        return shown.group() if shown else ""


def pick(picker: ScreenshotPointPicker, use: Callable[[PickerWindow], object]) -> Point | None:
    points: list[Point | None] = []
    use_picker(lambda: points.append(picker.pick()), use)
    return points[0]


def use_picker(
    start: Callable[[], object], use: Callable[[PickerWindow], object], showing: str = ""
) -> None:
    """Call start, which picks a point, and use the picker's window once it is open.

    That is the first dialog with a label that has the text showing in it.
    """
    timer = QTimer(interval=1)

    def look() -> None:
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            return
        if not any(showing in label.text() for label in dialog.findChildren(QLabel)):
            return
        timer.stop()
        try:
            use(PickerWindow(dialog))
        except BaseException:
            dialog.close()
            raise
        if dialog.isVisible():
            dialog.close()
            raise AssertionError("Nothing ended the picking")

    timer.timeout.connect(look)
    timer.start()
    try:
        start()
    finally:
        timer.stop()


@pytest.fixture
def screen() -> ColouredScreen:
    return ColouredScreen()


@pytest.fixture
def picker(screen: ColouredScreen, empty_window: MainWindow) -> ScreenshotPointPicker:
    empty_window.show()
    control = WindowControl(empty_window)
    return ScreenshotPointPicker(
        screen, HiddenCapture(screen, control, wait_s=0), control, FakeAppsBackend()
    )


def test_a_click_on_the_screenshot_gives_that_point_of_the_desktop(
    picker: ScreenshotPointPicker,
) -> None:
    assert pick(picker, lambda open: open.click(*open.find(PRIMARY, 120, 45))) == Point(120, 45)


ZOOMS = "12% 16% 25% 33% 50% 100% 200% 300% 400% 600% 800% 1200% 1600% 2400% 3200%".split()


@pytest.mark.parametrize("zoom", ZOOMS)
def test_at_every_zoom_a_click_gives_the_coordinates_shown_and_the_pixel_seen(
    picker: ScreenshotPointPicker, zoom: str
) -> None:
    chance = random.Random(zoom)
    percent = int(zoom.removesuffix("%"))
    # Zoomed out, a place shows a mix of the pixels around it.
    near = 0 if percent >= 100 else 0.5 * 100 / percent + 1

    for right, bottom in [(False, False), (True, True)]:
        shown: list[str] = []
        seen: list[Point] = []

        def click_somewhere(open: PickerWindow) -> None:
            if open.monitors.currentIndex() != 1:
                open.choose("2:")
            open.zoom_to(zoom)
            open.scroll_towards(right, bottom)
            picture = open.picture()
            while True:
                x, y = chance.randrange(picture.width()), chance.randrange(picture.height())
                colour = picture.pixelColor(x, y)
                if colour.blue() == BLUE[LEFT]:
                    break
            open.move(x, y)
            shown.append(open.point)
            seen.append(Point(colour.red() - 230, colour.green() - 90))
            open.click(x, y)

        point = pick(picker, click_somewhere)

        assert point is not None and shown == [str(point)]
        assert abs(point.x - seen[0].x) <= near and abs(point.y - seen[0].y) <= near


@pytest.mark.parametrize("zoom", ["100%", "300%", "3200%"])
@pytest.mark.parametrize(
    "monitor, area, corners",
    [
        ("1:", PRIMARY, [Point(0, 0), Point(249, 0), Point(0, 199), Point(249, 199)]),
        ("2:", LEFT, [Point(-230, -90), Point(-1, -90), Point(-230, 79), Point(-1, 79)]),
        ("3:", RIGHT, [Point(250, 0), Point(399, 0), Point(250, 99), Point(399, 99)]),
    ],
)
def test_every_corner_of_a_monitor_can_be_picked_and_nothing_beyond_it(
    picker: ScreenshotPointPicker, monitor: str, area: Area, corners: list[Point], zoom: str
) -> None:
    size = int(zoom.removesuffix("%")) // 100
    for number, corner in enumerate(corners):
        right, bottom = number % 2, number // 2

        def click(open: PickerWindow) -> None:
            open.choose(monitor)
            open.zoom_to(zoom)
            open.scroll_towards(bool(right), bool(bottom))
            x, y = open.find(area, right * (area.width - 1), bottom * (area.height - 1))
            for outside in [
                (x + size if right else x - 1, y),
                (x, y + size if bottom else y - 1),
            ]:
                open.click(*outside)
                assert open.window.isVisible() and open.point == ""
            open.click(x + right * (size - 1), y + bottom * (size - 1))

        assert pick(picker, click) == corner


def test_the_coordinates_follow_the_pointer_and_what_is_under_it(
    picker: ScreenshotPointPicker,
) -> None:
    def look(open: PickerWindow) -> None:
        assert open.point == ""
        open.zoom_to("800%")
        open.scroll_towards(False, False)
        x, y = open.find(PRIMARY, 5, 6)
        open.move(x, y)
        assert open.point == "(5, 6)"
        open.move(x + 8, y)
        assert open.point == "(6, 6)"
        open.scroll_towards(True, True)
        colour = open.picture().pixelColor(x + 8, y)
        assert open.point == f"({colour.red()}, {colour.green()})" != "(6, 6)"
        open.move(1, 1)
        assert open.point == ""
        open.window.close()

    assert pick(picker, look) is None


def test_the_coordinates_are_right_at_once_when_another_monitor_is_shown(
    screen: ColouredScreen, empty_window: MainWindow
) -> None:
    """Also if the pointer never left the image, as when nothing is hidden for the capture."""
    picker = ScreenshotPointPicker(
        screen,
        lambda number: capture(number, screen),
        WindowControl(empty_window),
        FakeAppsBackend(),
    )

    def look(open: PickerWindow) -> None:
        open.move(*open.find(PRIMARY, 124, 99))
        assert open.point == "(124, 99)"
        open.choose("2:")
        x, y = open.find(LEFT, 114, 84)
        open.move(x, y)
        assert open.point == "(-116, -6)"
        open.click(x, y)

    assert pick(picker, look) == Point(-116, -6)


def test_it_tells_that_zooming_in_gives_an_exact_pixel(picker: ScreenshotPointPicker) -> None:
    def look(open: PickerWindow) -> None:
        assert "exact pixel, zoom in" in open.text("message")
        open.window.close()

    pick(picker, look)


def main_window() -> MainWindow:
    [window] = [each for each in QApplication.topLevelWidgets() if isinstance(each, MainWindow)]
    return window


CANCELS: dict[str, Callable[[PickerWindow], object]] = {
    "Esc": lambda open: QTest.keyClick(open.window, Qt.Key.Key_Escape),
    "Cancel": lambda open: open.button("Cancel").click(),
    "closing its window": lambda open: open.window.close(),
    "hiding its window": lambda open: open.window.hide(),
    "closing the GUI": lambda open: main_window().close(),
}


@pytest.mark.parametrize("cancel", CANCELS.values(), ids=CANCELS)
@pytest.mark.parametrize("changed", [False, True])
def test_cancelling_gives_no_point_also_after_another_monitor(
    picker: ScreenshotPointPicker, cancel: Callable[[PickerWindow], object], changed: bool
) -> None:
    def use(open: PickerWindow) -> None:
        if changed:
            open.choose("2:")
        open.zoom_to("200%")
        open.move(*open.find(LEFT if changed else PRIMARY, 100, 80))
        assert open.point
        cancel(open)

    assert pick(picker, use) is None


def test_esc_cancels_wherever_the_focus_is(picker: ScreenshotPointPicker) -> None:
    names: list[str] = []

    def use(open: PickerWindow) -> None:
        focused = open.window.focusWidget()
        for _ in range(len(names) + 1):
            QTest.keyClick(focused, Qt.Key.Key_Tab)
            focused = open.window.focusWidget()
        names.append(type(focused).__name__)
        QTest.keyClick(focused, Qt.Key.Key_Escape)

    for _ in range(7):
        assert pick(picker, use) is None
    assert len(set(names)) >= 3


def test_enter_does_not_cancel(picker: ScreenshotPointPicker) -> None:
    def use(open: PickerWindow) -> None:
        QTest.keyClick(open.window.focusWidget(), Qt.Key.Key_Return)
        assert open.window.isVisible()
        open.window.close()

    pick(picker, use)


def test_picking_goes_on_if_the_gui_is_only_minimised(
    picker: ScreenshotPointPicker, empty_window: MainWindow
) -> None:
    def use(open: PickerWindow) -> None:
        empty_window.showMinimized()
        QApplication.processEvents()
        open.click(*open.find(PRIMARY, 3, 4))

    assert pick(picker, use) == Point(3, 4)


def test_nothing_of_the_gui_shows_during_any_of_the_screenshots(
    picker: ScreenshotPointPicker, screen: ColouredScreen, empty_window: MainWindow
) -> None:
    visible: list[QWidget] = []

    def note() -> None:
        visible.extend(each for each in QApplication.topLevelWidgets() if each.isVisible())

    screen.on_grab = note

    def use(open: PickerWindow) -> None:
        open.choose("3:")
        assert open.window.isVisible() and open.window.isMaximized()
        assert empty_window.isVisible()
        open.click(*open.find(RIGHT, 7, 8))

    assert pick(picker, use) == Point(257, 8)
    assert screen.grabbed == [PRIMARY, LEFT, RIGHT] and visible == []


def test_the_next_pick_starts_on_the_monitor_last_picked_from_if_it_is_still_there(
    picker: ScreenshotPointPicker, screen: ColouredScreen
) -> None:
    def pick_on_the_right(open: PickerWindow) -> None:
        open.choose("3:")
        open.click(*open.find(RIGHT, 7, 8))

    def pick_there_again(open: PickerWindow) -> None:
        assert open.monitors.currentText().startswith("2: (250, 0)")
        open.click(*open.find(RIGHT, 7, 9))

    def cancel(open: PickerWindow) -> None:
        assert open.monitors.currentText().startswith("1: (0, 0)")
        open.window.close()

    assert pick(picker, pick_on_the_right) == Point(257, 8)
    screen.unplug(LEFT)  # The one on the right now has its number.
    assert pick(picker, pick_there_again) == Point(257, 9)
    screen.unplug(RIGHT)
    assert pick(picker, cancel) is None


def test_the_wheel_over_the_monitors_takes_no_screenshot(
    picker: ScreenshotPointPicker, screen: ColouredScreen
) -> None:
    def use(open: PickerWindow) -> None:
        event = QWheelEvent(
            QPointF(5, 5),
            QPointF(5, 5),
            QPoint(),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(open.monitors, event)
        assert open.monitors.currentIndex() == 0
        open.window.close()

    pick(picker, use)
    assert screen.grabbed == [PRIMARY]


def test_a_failed_first_screenshot_is_explained_and_gives_no_point(
    picker: ScreenshotPointPicker,
    screen: ColouredScreen,
    empty_window: MainWindow,
    press_in_dialog: Callable[[str], list[str]],
) -> None:
    screen.failure = OSError("The screen is locked")
    messages = press_in_dialog("OK")

    assert picker.pick() is None

    assert len(messages) == 1 and "The screen is locked" in messages[0]
    assert empty_window.isVisible()
    screen.failure = None
    assert pick(picker, lambda open: open.click(*open.find(PRIMARY, 1, 2))) == Point(1, 2)


def test_after_a_failure_on_the_monitor_last_picked_from_the_primary_one_is_next(
    picker: ScreenshotPointPicker,
    screen: ColouredScreen,
    press_in_dialog: Callable[[str], list[str]],
) -> None:
    def pick_on_the_right(open: PickerWindow) -> None:
        open.choose("3:")
        open.click(*open.find(RIGHT, 7, 8))

    pick(picker, pick_on_the_right)
    screen.failure = OSError("This monitor is asleep")
    press_in_dialog("OK")
    assert picker.pick() is None
    screen.failure = None

    assert pick(picker, lambda open: open.click(*open.find(PRIMARY, 1, 2))) == Point(1, 2)


def test_without_any_monitor_it_is_explained(
    picker: ScreenshotPointPicker,
    screen: ColouredScreen,
    press_in_dialog: Callable[[str], list[str]],
) -> None:
    for area in BLUE:
        screen.unplug(area)
    messages = press_in_dialog("OK")

    assert picker.pick() is None
    assert "There is no monitor" in messages[0]


def test_a_failed_screenshot_of_another_monitor_is_explained_and_keeps_the_one_shown(
    picker: ScreenshotPointPicker, screen: ColouredScreen
) -> None:
    def use(open: PickerWindow) -> None:
        screen.failure = OSError("This monitor is asleep")
        QTest.keyClick(open.monitors, Qt.Key.Key_Down)
        assert "This monitor is asleep" in open.text("message")
        assert open.monitors.currentText().startswith("1:")
        open.click(*open.find(PRIMARY, 30, 40))

    assert pick(picker, use) == Point(30, 40)


def test_choosing_a_monitor_that_is_gone_is_explained_and_never_shows_another(
    picker: ScreenshotPointPicker, screen: ColouredScreen
) -> None:
    def use(open: PickerWindow) -> None:
        screen.unplug(LEFT)  # The one on the right now has its number.
        QTest.keyClick(open.monitors, Qt.Key.Key_Down)
        assert "(-230, -90) to (-1, 79) is gone" in open.text("message")
        assert open.monitors.count() == 2 and open.monitors.currentText().startswith("1:")
        open.click(*open.find(PRIMARY, 30, 40))

    assert pick(picker, use) == Point(30, 40)
    assert screen.grabbed == [PRIMARY]


def test_the_chosen_monitor_is_shown_though_its_number_has_changed(
    picker: ScreenshotPointPicker, screen: ColouredScreen
) -> None:
    def use(open: PickerWindow) -> None:
        open.choose("2:")
        screen.unplug(LEFT)
        QTest.keyClick(open.monitors, Qt.Key.Key_Down)
        assert open.monitors.currentText() == "2: (250, 0) to (399, 99)"
        open.click(*open.find(RIGHT, 30, 40))

    assert pick(picker, use) == Point(280, 40)


def test_nothing_can_be_picked_on_a_screenshot_of_a_monitor_that_is_gone(
    picker: ScreenshotPointPicker, screen: ColouredScreen
) -> None:
    def use(open: PickerWindow) -> None:
        open.choose("2:")
        x, y = open.find(LEFT, 30, 40)
        open.move(x, y)
        assert open.point == "(-200, -50)"
        screen.unplug(LEFT)
        screen.unplug(RIGHT)
        QTest.keyClick(open.monitors, Qt.Key.Key_Down)
        assert open.point == "" and open.monitors.currentIndex() == -1
        open.click(x, y)
        assert open.window.isVisible() and open.point == ""
        open.choose("1:")
        open.click(*open.find(PRIMARY, 30, 40))

    assert pick(picker, use) == Point(30, 40)


def test_the_monitors_changing_during_a_screenshot_never_shows_another_than_chosen(
    picker: ScreenshotPointPicker, screen: ColouredScreen, empty_window: MainWindow
) -> None:
    def use(open: PickerWindow) -> None:
        # Between reading the monitors and the capture, which hides the windows first.
        empty_window.windowHandle().visibleChanged.connect(lambda _: screen.unplug(LEFT))
        QTest.keyClick(open.monitors, Qt.Key.Key_Down)
        assert screen.grabbed == [PRIMARY, RIGHT]
        assert "Try again" in open.text("message")
        open.click(*open.find(PRIMARY, 30, 40))

    assert pick(picker, use) == Point(30, 40)


def test_nothing_is_written_and_the_mouse_is_never_used(
    gui: MainWindow,
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In the whole GUI, with the button of the Action's form."""
    monkeypatch.chdir(tmp_path)
    written: list[object] = []
    monkeypatch.setattr(Image.Image, "save", lambda *given, **_: written.append(given))
    monkeypatch.setattr(QImage, "save", lambda *given: written.append(given))
    gui.show()
    [menu] = [each.menu() for each in gui.findChildren(QPushButton) if each.text() == "Add"]
    next(each for each in menu.actions() if each.text() == "Move").trigger()
    [button] = [each for each in gui.findChildren(QPushButton) if each.text() == "Pick..."]
    use_picker(button.click, lambda open: open.click(*open.find(PRIMARY, 100, 80)))

    [view] = gui.findChildren(ActionsView)
    [tree] = view.findChildren(QTreeWidget)
    item = tree.topLevelItem(0)
    assert item is not None and item.text(1) == "Move (100, 80)"
    assert mouse.calls == [] and keyboard.typed == []
    assert written == [] and list(tmp_path.iterdir()) == []


@pytest.mark.skipif("QT_SCALE_FACTOR" not in os.environ, reason="Only when run again below")
def test_this_run_is_at_the_scale_asked_for(picker: ScreenshotPointPicker) -> None:
    def use(open: PickerWindow) -> None:
        assert open.scale == float(os.environ["QT_SCALE_FACTOR"])
        open.window.close()

    pick(picker, use)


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
