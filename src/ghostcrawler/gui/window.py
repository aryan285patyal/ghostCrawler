"""The GUI's main window, and the command that opens it."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QWidget,
)

from ghostcrawler.apps import AppsBackend, real_apps
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.bench_view import BenchView
from ghostcrawler.gui.garbage import collected_in_main_thread
from ghostcrawler.gui.hidden_capture import HiddenCapture
from ghostcrawler.gui.point_picker import ScreenshotPointPicker
from ghostcrawler.gui.runner import ActionRunner
from ghostcrawler.gui.screenshot_view import ScreenshotView
from ghostcrawler.gui.settings_view import SettingsView
from ghostcrawler.gui.shared import ActionList, Guard, Shared, View, WindowControl
from ghostcrawler.gui.window_fit import open_within_screen
from ghostcrawler.keyboard import KeyboardBackend, real_keyboard
from ghostcrawler.screen import Screen, real_screen

SIDEBAR_WIDTH = 140


def open_gui(
    mouse: MouseBackend | None = None,
    screen: Screen | None = None,
    keyboard: KeyboardBackend | None = None,
    apps: AppsBackend | None = None,
) -> int:
    """Open the window, on the real PC unless given others, and return once it is closed.

    Raises OSError if this PC has no mouse, keyboard or screen that can be used.
    """
    # Before Qt starts, so that they set the DPI awareness that they need. Qt wants the same.
    mouse, screen, keyboard, apps = (
        mouse or real_mouse(),
        screen or real_screen(),
        keyboard or real_keyboard(),
        apps or real_apps(),
    )
    app = application()
    # The main window is hidden during a screenshot, and closing another must not end it all.
    app.setQuitOnLastWindowClosed(False)
    with collected_in_main_thread():
        return _show_until_closed(app, mouse, keyboard, screen, apps)


def application() -> QApplication:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    if app.style().name() == "windowsvista":
        app.setStyle("Fusion")  # What Windows 10 gets by default has no dark mode.
    return app


def _show_until_closed(
    app: QApplication,
    mouse: MouseBackend,
    keyboard: KeyboardBackend,
    screen: Screen,
    apps: AppsBackend,
) -> int:
    """On its own, so that garbage is last collected with no reference left here."""
    window = build_window(mouse, keyboard, screen, apps)
    window.closed.connect(lambda: app.exit(0))
    window.show()
    return app.exec()


def build_window(
    mouse: MouseBackend, keyboard: KeyboardBackend, screen: Screen, apps: AppsBackend
) -> "MainWindow":
    """The whole GUI, joined up but not shown yet."""
    guard = Guard()
    window = MainWindow(guard)
    control = WindowControl(window)
    capture = HiddenCapture(screen, control)
    shared = Shared(
        mouse=mouse,
        keyboard=keyboard,
        screen=screen,
        apps=apps,
        runner=ActionRunner(mouse, keyboard, guard, control, apps),
        point_picker=ScreenshotPointPicker(screen, capture, control, apps),
        capture=capture,
        guard=guard,
        actions=ActionList(),
        window=control,
    )
    for view in (ActionsView, SettingsView, ScreenshotView, BenchView):
        window.add_view(view(shared))
    return window


class MainWindow(QMainWindow):
    """A sidebar that switches between Views. It opens on the first one added."""

    closed = Signal()

    def __init__(self, guard: Guard) -> None:
        super().__init__()
        self._guard = guard
        self._closing = False
        """Whether it is only waiting for a run or the Bench to end before it closes."""
        guard.changed.connect(self._carry_on_closing)
        self.setWindowTitle("GhostCrawler")
        open_within_screen(self, 1000, 700)
        self._views: list[View] = []
        self._sidebar = QListWidget()
        self._sidebar.setObjectName("sidebar")
        self._sidebar.setAccessibleName("Views")
        self._sidebar.setFixedWidth(SIDEBAR_WIDTH)
        self._stack = QStackedWidget()
        self._sidebar.currentRowChanged.connect(self._stack.setCurrentIndex)
        content = QWidget()
        layout = QHBoxLayout(content)
        layout.addWidget(self._sidebar)
        layout.addWidget(self._stack)
        self.setCentralWidget(content)

    def add_view(self, view: View) -> None:
        self._views.append(view)
        self._stack.addWidget(view.widget)
        self._sidebar.addItem(view.title)
        if len(self._views) == 1:
            self._sidebar.setCurrentRow(0)
            self._sidebar.setFocus()

    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()  # First, so that the window stays if anything here raises.
        # Stopping comes first: a run that goes on could click in the question that follows.
        if self._guard.refusal:
            self._closing = True
            self._guard.stop()
        elif self._may_discard_changes():
            event.accept()
            self.closed.emit()

    def _carry_on_closing(self) -> None:
        if self._closing and not self._guard.refusal:
            self._closing = False
            # Once whatever ended has finished reporting it and has brought this window back.
            QTimer.singleShot(0, self.close)

    def _may_discard_changes(self) -> bool:
        changed = [view.title for view in self._views if view.has_unsaved_changes]
        if not changed:
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved changes",
            f"There are unsaved changes in: {', '.join(changed)}. Close and lose them?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard
