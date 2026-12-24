import time
from collections.abc import Callable, Sequence

import pytest
from PIL import Image
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QWidget

from ghostcrawler import Area, FakeScreen, ScreenError
from ghostcrawler.gui.hidden_capture import HiddenCapture
from ghostcrawler.gui.shared import WindowControl
from ghostcrawler.gui.window import MainWindow


def visible_windows() -> set[QWidget]:
    return {window for window in QApplication.topLevelWidgets() if window.isVisible()}


class WatchingScreen(FakeScreen):
    """Notes which windows show, and when, each time it is captured."""

    def __init__(self, monitors: Sequence[Area] = (), failure: Exception | None = None) -> None:
        super().__init__(Image.new("RGB", (300, 200), "teal"), monitors)
        self.seen: list[set[QWidget]] = []
        self.grabbed_at = 0.0
        self._failure = failure

    def grab(self, area: Area) -> Image.Image:
        self.seen.append(visible_windows())
        self.grabbed_at = time.perf_counter()
        if self._failure:
            raise self._failure
        return super().grab(area)


def hidden_capture(screen: FakeScreen, window: QWidget) -> HiddenCapture:
    return HiddenCapture(screen, WindowControl(window), wait_s=0.02)


def test_every_window_is_hidden_during_the_capture_and_only_those_come_back(
    empty_window: MainWindow,
) -> None:
    screen = WatchingScreen()
    dialog, unshown = QDialog(empty_window), QDialog(empty_window)
    separate = QWidget()
    for window in (empty_window, dialog, separate):
        window.show()

    screenshot = hidden_capture(screen, empty_window)(1)

    assert screen.seen == [set()]
    assert visible_windows() == {empty_window, dialog, separate}
    assert not unshown.isVisible()
    assert screenshot.area == Area(0, 0, 300, 200)
    assert screenshot.image.size == (300, 200)


@pytest.mark.parametrize("failure", [OSError("The screen is locked"), KeyboardInterrupt()])
def test_the_windows_come_back_after_an_error(
    empty_window: MainWindow, failure: BaseException
) -> None:
    screen = WatchingScreen(failure=failure)  # type: ignore[arg-type]
    dialog = QDialog(empty_window)
    empty_window.show()
    dialog.show()

    with pytest.raises(type(failure)):
        hidden_capture(screen, empty_window)(1)

    assert screen.seen == [set()]
    assert visible_windows() == {empty_window, dialog}


def test_a_monitor_that_is_gone_is_refused_with_the_window_back(empty_window: MainWindow) -> None:
    empty_window.show()

    with pytest.raises(ScreenError, match="There is no monitor 2"):
        hidden_capture(WatchingScreen(), empty_window)(2)

    assert empty_window.isVisible()


def test_windows_gets_time_to_remove_the_window_first(empty_window: MainWindow) -> None:
    screen = WatchingScreen()
    empty_window.show()
    began = time.perf_counter()

    HiddenCapture(screen, WindowControl(empty_window))(1)

    # Longer than the quarter of a second for which Windows fades a window out.
    assert screen.grabbed_at - began >= 0.4


def test_nothing_is_captured_if_the_window_came_back_meanwhile(empty_window: MainWindow) -> None:
    """As it does at the end of a run, if the user got it back to take a screenshot meanwhile."""
    screen = WatchingScreen()
    empty_window.show()
    QTimer.singleShot(5, empty_window.show)

    with pytest.raises(ScreenError, match="Try again"):
        hidden_capture(screen, empty_window)(1)

    assert screen.seen == []
    assert visible_windows() == {empty_window}


def test_a_window_that_was_not_showing_stays_away(empty_window: MainWindow) -> None:
    minimised = QWidget()
    minimised.showMinimized()

    hidden_capture(WatchingScreen(), empty_window)(1)

    assert not empty_window.isVisible()
    assert minimised.isMinimized()


@pytest.mark.parametrize("show", [QWidget.show, QWidget.showMaximized, QWidget.showFullScreen])
def test_a_dialog_comes_back_as_it_was_and_in_front(
    empty_window: MainWindow, show: Callable[[QWidget], None]
) -> None:
    dialog = QDialog(empty_window)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    empty_window.show()
    show(dialog)
    dialog.activateWindow()
    handle = dialog.windowHandle()
    assert handle is not None
    if show is QWidget.show:
        handle.setPosition(QPoint(37, 41))  # As when the user drags it.
    QApplication.processEvents()
    before = (dialog.geometry(), dialog.windowState())

    hidden_capture(WatchingScreen(), empty_window)(1)
    QApplication.processEvents()

    assert (dialog.geometry(), dialog.windowState()) == before
    assert QApplication.activeWindow() is dialog


def test_the_main_window_comes_back_in_front_if_it_was(empty_window: MainWindow) -> None:
    dialog = QDialog(empty_window)
    empty_window.show()
    dialog.show()
    empty_window.activateWindow()
    QApplication.processEvents()

    hidden_capture(WatchingScreen(), empty_window)(1)
    QApplication.processEvents()

    assert QApplication.activeWindow() is empty_window


def test_a_tooltip_is_hidden_and_does_not_come_back(empty_window: MainWindow) -> None:
    """Qt would not take it away again."""
    screen = WatchingScreen()
    tip = QLabel("Takes a screenshot", empty_window, Qt.WindowType.ToolTip)
    empty_window.show()
    tip.show()

    hidden_capture(screen, empty_window)(1)

    assert screen.seen == [set()]
    assert visible_windows() == {empty_window}


def test_a_picker_waiting_in_its_own_event_loop_goes_on(empty_window: MainWindow) -> None:
    """As the point picker does when another monitor is chosen while its window is open."""
    dialog = QDialog(empty_window)
    empty_window.show()
    dialog.show()
    waiting = QEventLoop()
    steps: list[str] = []

    def choose_another_monitor() -> None:
        hidden_capture(WatchingScreen(), empty_window)(1)
        steps.append("captured")
        QTimer.singleShot(0, pick)

    def pick() -> None:
        steps.append("picked")
        waiting.quit()

    QTimer.singleShot(0, choose_another_monitor)
    waiting.exec()

    assert steps == ["captured", "picked"]
    assert dialog.isVisible()
