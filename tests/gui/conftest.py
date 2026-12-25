"""The whole GUI, or one View of it, with a fake mouse, keyboard, screen and Apps and no display."""

import os
import sys
from collections.abc import Callable, Iterator
from types import TracebackType

import pytest
from PIL import Image

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # Read by Qt when the first window is made.

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from ghostcrawler import (
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    capture,
)
from ghostcrawler.gui.garbage import collected_in_main_thread
from ghostcrawler.gui.shared import (
    ActionList,
    FakePointPicker,
    FakeRunner,
    Guard,
    Shared,
    WindowControl,
)
from ghostcrawler.gui.window import MainWindow, build_window


@pytest.fixture(scope="session", autouse=True)
def application() -> QApplication:
    app = QApplication([])
    assert app.platformName() == "offscreen"
    return app


@pytest.fixture(scope="package", autouse=True)
def garbage_in_main_thread(application: QApplication) -> Iterator[None]:
    """As in the open GUI, because these tests use the same threads."""
    with collected_in_main_thread():
        yield


@pytest.fixture(autouse=True)
def no_hidden_errors(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fails a test if anything raised while Qt was calling it. Qt itself only prints that."""
    errors: list[BaseException] = []

    def note(_: type[BaseException], error: BaseException, __: TracebackType | None) -> None:
        errors.append(error)
        QApplication.exit(1)  # The test may be waiting for what now will not happen.

    monkeypatch.setattr(sys, "excepthook", note)
    yield
    if errors:
        # Otherwise Qt remembers the exit, and the dialogs of later tests end at once.
        QTimer.singleShot(0, QApplication.quit)
        QApplication.exec()
        raise errors[0]


@pytest.fixture(autouse=True)
def no_windows_left() -> Iterator[None]:
    yield
    for window in QApplication.topLevelWidgets():
        # A list that suggests names is destroyed by what opened it. Qt crashes if it is gone.
        if window.windowType() != Qt.WindowType.Popup:
            window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def mouse() -> FakeMouseBackend:
    return FakeMouseBackend()


@pytest.fixture
def keyboard() -> FakeKeyboardBackend:
    return FakeKeyboardBackend()


@pytest.fixture
def screen() -> FakeScreen:
    return FakeScreen(Image.new("RGB", (1920, 1080), "teal"))


@pytest.fixture
def apps() -> FakeAppsBackend:
    return FakeAppsBackend()


@pytest.fixture
def gui(
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
    screen: FakeScreen,
    apps: FakeAppsBackend,
) -> MainWindow:
    """The whole GUI with its real parts, not shown yet."""
    return build_window(mouse, keyboard, screen, apps)


@pytest.fixture
def guard() -> Guard:
    return Guard()


@pytest.fixture
def runner(guard: Guard) -> FakeRunner:
    return FakeRunner(guard)


@pytest.fixture
def point_picker() -> FakePointPicker:
    return FakePointPicker()


@pytest.fixture
def empty_window(guard: Guard) -> MainWindow:
    """The main window without any View, for tests that add their own."""
    return MainWindow(guard)


@pytest.fixture
def shared(
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
    screen: FakeScreen,
    apps: FakeAppsBackend,
    runner: FakeRunner,
    point_picker: FakePointPicker,
    guard: Guard,
    empty_window: MainWindow,
) -> Shared:
    """What a View is given, to test it alone. It is made of the other fixtures here."""
    return Shared(
        mouse=mouse,
        keyboard=keyboard,
        screen=screen,
        apps=apps,
        runner=runner,
        point_picker=point_picker,
        capture=lambda monitor: capture(monitor, screen),
        guard=guard,
        actions=ActionList(),
        window=WindowControl(empty_window),
    )


@pytest.fixture
def press_in_dialog() -> Iterator[Callable[[str], list[str]]]:
    """Presses the named button of the next message box, which would otherwise wait for ever.

    Call it before what opens the message box. It gives a list that then gets the message.
    """
    timers: list[QTimer] = []

    def press(button: str) -> list[str]:
        messages: list[str] = []
        timer = QTimer(interval=5)

        def look() -> None:
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, QMessageBox):
                return
            timer.stop()
            messages.append(dialog.text())
            buttons = {each.text().replace("&", ""): each for each in dialog.buttons()}
            if button not in buttons:
                dialog.done(QDialog.DialogCode.Rejected)
                raise AssertionError(f"There is no {button} among {list(buttons)}")
            buttons[button].click()

        timer.timeout.connect(look)
        timer.start()
        timers.append(timer)
        return messages

    yield press
    for timer in timers:
        timer.stop()
