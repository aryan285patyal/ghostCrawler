"""Taking a screenshot that the GUI is not in."""

from PySide6.QtCore import QEventLoop, Qt
from PySide6.QtWidgets import QApplication, QWidget

from ghostcrawler.backend import pause
from ghostcrawler.gui.shared import WindowControl
from ghostcrawler.screen import Screen, ScreenError, Screenshot, capture

GONE_AFTER_S = 0.5
"""How long after hiding the GUI to capture the screen.

Hiding a window returns at once, but a capture gets the picture that Windows last put together
from all windows. If animations are on, a hidden window fades out of it over about a quarter of a
second, and Windows does not say when that is over. The windows behind may also have paused
drawing while they were covered, and need a moment to catch up.

No test without a real screen can show that this is long enough. #66 has to confirm it, with
animations on: no trace of the GUI in its screenshots, on every monitor, also of the point
picker's window when another monitor is chosen in it.
"""


class HiddenCapture:
    """`ghostcrawler.capture` with the GUI hidden, for the Screenshot View and the point picker.

    The point picker calls it while its own window is open as well, so every visible window of
    the GUI is hidden and brought back, not only the main one.
    """

    def __init__(
        self, screen: Screen, window: WindowControl, wait_s: float = GONE_AFTER_S
    ) -> None:
        self._screen = screen
        self._window = window
        self._wait_s = wait_s

    def __call__(self, monitor: int) -> Screenshot:
        """Raises ScreenError and OSError as `ghostcrawler.capture` does, with the GUI back.

        Also ScreenError if a window of the GUI is shown again before the capture.

        Hiding a dialog ends its exec(), so one that calls this must wait in some other way.
        """
        in_front = QApplication.activeWindow()
        # Those that belong to another come after it, so that they are shown in front of it.
        showing = sorted(_on_screen(), key=_owners)
        try:
            for window in reversed(showing):
                self._hide(window)
            pause(self._wait_s, _let_qt_work)
            if _on_screen():
                raise ScreenError("GhostCrawler came back before the screenshot. Try again")
            return capture(monitor, self._screen)
        finally:
            for window in showing:
                self._bring_back(window)
            if in_front in showing and in_front.isVisible():
                in_front.activateWindow()

    def _hide(self, window: QWidget) -> None:
        if window is self._window.dialog_parent:
            self._window.hide()
        else:
            # Otherwise Qt centres a dialog again each time it is shown.
            window.setAttribute(Qt.WidgetAttribute.WA_Moved)
            window.hide()

    def _bring_back(self, window: QWidget) -> None:
        if window is self._window.dialog_parent:
            self._window.bring_back()
        # Qt takes tooltips and menus away by itself, but not once they are shown again like this.
        elif window.windowType() not in (Qt.WindowType.ToolTip, Qt.WindowType.Popup):
            window.show()


def _on_screen() -> list[QWidget]:
    return [
        window
        for window in QApplication.topLevelWidgets()
        if window.isVisible() and not window.isMinimized()
    ]


def _owners(window: QWidget) -> int:
    """How many windows this one belongs to, directly or through another."""
    owner = window.parentWidget()
    return 0 if owner is None else 1 + _owners(owner.window())


def _let_qt_work() -> None:
    QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
