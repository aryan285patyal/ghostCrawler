"""Picking a point on a screenshot."""

from collections.abc import Callable

from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, Signal
from PySide6.QtGui import QHideEvent, QWheelEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.action_error import ActionError
from ghostcrawler.apps import AppsBackend
from ghostcrawler.geometry import Area, Point
from ghostcrawler.gui.image_display import ImageDisplay
from ghostcrawler.gui.shared import ListedAction, PickedPoint, WindowControl, numbered_monitors
from ghostcrawler.gui.window_fit import open_within_screen
from ghostcrawler.gui.window_of_app import MeasuredWindow, look_for_window
from ghostcrawler.screen import Screen, ScreenError, Screenshot

HINT = "Click the point you want. For an exact pixel, zoom in first, also with Ctrl and the wheel"


class ScreenshotPointPicker:
    """The real `PointPicker`.

    It starts with the primary monitor, and after that with the one last picked from.
    """

    def __init__(
        self,
        screen: Screen,
        capture: Callable[[int], Screenshot],
        window: WindowControl,
        apps: AppsBackend,
    ) -> None:
        self._screen = screen
        self._apps = apps
        self._capture = capture
        self._window = window
        self._last: Area | None = None

    def pick(self) -> Point | None:
        return self._pick(None)

    def pick_below(self, above: ListedAction) -> PickedPoint | None:
        parent = self._window.dialog_parent
        try:
            measured = look_for_window(above, self._apps, parent)
            point = self._pick(measured) if measured else None
        except ActionError as problem:
            if not _wants_desktop(parent, str(problem)):
                return None
            point = self._pick(None)
            return PickedPoint(point, in_window=False) if point else None
        return PickedPoint(point, in_window=True) if point else None

    def _pick(self, measured: MeasuredWindow | None) -> Point | None:
        """Counted from the measured window if there is one.

        Raises ActionError if that is not to be seen when the first screenshot is taken.
        """
        parent = self._window.dialog_parent
        window = _PickerWindow(self._screen, self._capture, parent, measured)
        try:
            try:
                window.open_on(self._last)
            except (ScreenError, OSError) as failure:
                self._last = None  # Otherwise no other could be chosen while this one fails.
                _explain(parent, str(failure))
                return None
            # Not exec(), because each capture hides the window, which would end that. This one
            # also ends when the whole GUI does.
            loop = QEventLoop()
            window.gone.connect(loop.quit)
            window.show()
            loop.exec()
            if window.picked is None:
                return None
            self._last, point = window.picked
            return point
        finally:
            window.hide()
            window.deleteLater()


class _PickerWindow(QDialog):
    gone = Signal()
    """It went away for good, whatever closed it, and not only for a capture."""

    def __init__(
        self,
        screen: Screen,
        capture: Callable[[int], Screenshot],
        parent: QWidget,
        measured: MeasuredWindow | None,
    ) -> None:
        super().__init__(parent)
        self.picked: tuple[Area, Point] | None = None
        """The monitor the user picked a point on, and that point."""
        self._measured = measured
        """The window to count points from. None counts them from the primary monitor."""
        self._measured_area: Area | None = None
        """Where that window is on the screenshot that is shown."""
        self._screen = screen
        self._capture = capture
        self._capturing = False
        self._screenshot: Screenshot | None = None
        """What is shown now. None if its monitor is gone, so nothing on it can be picked."""
        self._pixel: tuple[int, int] | None = None
        """The pixel of the image under the pointer."""
        self._areas: dict[int, Area] = {}
        self.setWindowTitle("Pick a point")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._monitors = _MonitorChoice()
        """Each one's data is its number in `_areas`."""
        self._monitors.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._monitors.activated.connect(self._change_monitor)
        label = QLabel("&Monitor")
        label.setBuddy(self._monitors)
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)  # Enter should not press it.
        cancel.clicked.connect(self.reject)
        self._message = _plain_label("message")
        self._message.setWordWrap(True)
        self._point = _plain_label("point")
        self._display = ImageDisplay()
        self._display.pointed_at.connect(self._point_at)
        self._display.clicked.connect(self._pick)
        controls = QHBoxLayout()
        for each in (label, self._monitors, cancel):
            controls.addWidget(each)
        controls.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self._message)
        layout.addWidget(self._point)
        layout.addWidget(self._display, stretch=1)
        cancel.setFocus()  # Not the monitors, where an arrow key takes a screenshot.
        # As large as it can be at first, because the image is then shrunk the least.
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        open_within_screen(self, 1000, 700)
        self.setWindowState(Qt.WindowState.WindowMaximized)
        parent.installEventFilter(self)

    def open_on(self, area: Area | None) -> None:
        """Take the first screenshot, of the primary monitor if there is none at area now.

        For a window to measure from, it is the monitor with the largest part of it.
        Raises ScreenError and OSError, and ActionError if that window is not to be seen.
        """
        areas = numbered_monitors(self._screen)
        if not areas:
            raise ScreenError("There is no monitor")
        if self._measured:
            window = self._measured.area()
            area = max(areas.values(), key=lambda each: _shared_pixels(each, window))
            if not _shared_pixels(area, window):
                raise ActionError(f'The window "{self._measured.title}" is on no monitor')
        self._take(area if area is not None and area in areas.values() else areas[1])
        self._list_monitors()

    def _change_monitor(self) -> None:
        try:
            self._take(self._areas[self._monitors.currentData()])
        except (ScreenError, OSError, ActionError) as failure:
            self._message.setText(str(failure))
        self._list_monitors()

    def _take(self, area: Area) -> None:
        """Show a new screenshot of the monitor at area. Keeps the old one if it raises."""
        # Read again, because the numbers change when a monitor comes or goes.
        numbers = {each: number for number, each in numbered_monitors(self._screen).items()}
        if area not in numbers:
            raise ScreenError(f"The monitor at {area} is gone. Choose another")
        self._capturing = True
        try:
            screenshot = self._capture(numbers[area])
        finally:
            self._capturing = False
        if area != screenshot.area:
            raise ScreenError("The monitors changed during the screenshot. Try again")
        hint = HINT
        if self._measured:
            # Now, because it may have moved since the last time.
            window = self._measured_area = self._measured.area()
            hint = (
                f'The point counts from the window "{self._measured.title}", which is outlined. '
                "If another window covers it, cancel and bring it to the front first. " + HINT
            )
            self._display.show_boxes([_seen_from(area, window)])
        self._screenshot = screenshot
        self._display.show_image(screenshot.image)
        self._message.setText(hint)

    def _list_monitors(self) -> None:
        """List them as they are now, with the one that is shown chosen."""
        try:
            self._areas = numbered_monitors(self._screen)
        except OSError:
            pass  # The old list stays. Choosing from it reads them again, and explains this.
        if self._screenshot and self._screenshot.area not in self._areas.values():
            self._screenshot = None
        self._display.setEnabled(self._screenshot is not None)
        self._show_point()
        self._monitors.clear()
        for number, area in self._areas.items():
            primary = ", primary" if number == 1 else ""
            self._monitors.addItem(f"{number}: {area}{primary}", number)
        shown = self._screenshot.area if self._screenshot else None
        rows = [row for row, area in enumerate(self._areas.values()) if area == shown]
        self._monitors.setCurrentIndex(rows[0] if rows else -1)

    def _on_desktop(self, pixel: tuple[int, int]) -> Point | None:
        if self._screenshot is None:
            return None
        area = self._screenshot.area
        return Point(area.left + pixel[0], area.top + pixel[1])

    def _point_at(self, pixel: tuple[int, int] | None) -> None:
        self._pixel = pixel
        self._show_point()

    def _show_point(self) -> None:
        point = self._on_desktop(self._pixel) if self._pixel else None
        where = str(point or "nothing")
        if point and self._measured_area:
            if point in self._measured_area:
                where = f"{_counted_from(self._measured_area, point)} in the window"
            else:
                where = "outside the window"
        self._point.setText(f"Under the pointer: {where}")

    def _pick(self, pixel: tuple[int, int]) -> None:
        point = self._on_desktop(pixel)
        if point is None or self._screenshot is None:
            return
        if self._measured and self._measured_area:
            if point not in self._measured_area:
                self._message.setText(
                    f'{point} is outside the window "{self._measured.title}", which is at '
                    f"{self._measured_area}. Click inside its outline"
                )
                return
            point = _counted_from(self._measured_area, point)
        self.picked = self._screenshot.area, point
        self.accept()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # The main window goes away without a capture when the GUI is closed. Windows itself, not
        # GhostCrawler, hides it when it is only minimised, such as to show the desktop.
        if event.type() == QEvent.Type.Hide and not (self._capturing or event.spontaneous()):
            self.hide()
        return super().eventFilter(watched, event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if not (self._capturing or event.spontaneous()):
            self.gone.emit()


class _MonitorChoice(QComboBox):
    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()  # It is meant for the image, and each step would take a screenshot.


def _counted_from(area: Area, point: Point) -> Point:
    return Point(point.x - area.left, point.y - area.top)


def _seen_from(monitor: Area, window: Area) -> Area:
    """Where a window is on a monitor's image. Parts can be outside it."""
    return Area(
        window.left - monitor.left,
        window.top - monitor.top,
        window.right - monitor.left,
        window.bottom - monitor.top,
    )


def _shared_pixels(one: Area, other: Area) -> int:
    width = min(one.right, other.right) - max(one.left, other.left)
    height = min(one.bottom, other.bottom) - max(one.top, other.top)
    return max(width, 0) * max(height, 0)


def _plain_label(name: str) -> QLabel:
    label = QLabel()
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _wants_desktop(parent: QWidget, problem: str) -> bool:
    """Tell why no point can be measured from a window, and ask what to do."""
    box = QMessageBox(
        QMessageBox.Icon.Question,
        "Pick a point",
        f"No point can be measured from the window. {problem}\n\n"
        "Pick a point on the desktop instead?",
        QMessageBox.StandardButton.Cancel,
        parent,
    )
    box.setTextFormat(Qt.TextFormat.PlainText)
    desktop = box.addButton("Pick on the desktop", QMessageBox.ButtonRole.AcceptRole)
    box.exec()
    chosen = box.clickedButton() is desktop
    box.deleteLater()
    return chosen


def _explain(parent: QWidget, failure: str) -> None:
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        "No screenshot",
        f"No point can be picked without a screenshot. {failure}",
        QMessageBox.StandardButton.Ok,
        parent,
    )
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()
    box.deleteLater()
