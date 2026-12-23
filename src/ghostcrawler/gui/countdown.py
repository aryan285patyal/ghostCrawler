"""The small window that counts down before a run."""

import math
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from ghostcrawler.backend import StopCheck

LOOK_EVERY_MS = 20
TOP_MARGIN = 40


class Countdown(QWidget):
    """A window of its own, which must never take the focus."""

    ended = Signal(object)
    """Comes once for each `start`, with this window hidden again. It has the exception that
    ended the countdown early, or None if the time is up."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool  # Not in the taskbar.
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            # So that a click goes to what is behind it, which may be the window to bring forward.
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._seconds = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        font = self._seconds.font()
        font.setPointSize(font.pointSize() * 2)
        self._seconds.setFont(font)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 20, 30, 20)
        layout.addWidget(self._seconds)
        layout.addWidget(QLabel("Press Esc to cancel", alignment=Qt.AlignmentFlag.AlignCenter))
        self._until = 0.0
        self._check: StopCheck = lambda: None
        self._timer = QTimer(self, interval=LOOK_EVERY_MS)
        self._timer.timeout.connect(self._look)

    def start(self, seconds: float, check: StopCheck) -> None:
        """Count down, calling check often. Whatever it raises ends the countdown."""
        self._until = time.perf_counter() + seconds
        self._check = check
        self._show_left(seconds)
        self.adjustSize()
        room = QApplication.primaryScreen().availableGeometry()
        self.move(room.center().x() - self.width() // 2, room.top() + TOP_MARGIN)
        self.show()
        self._timer.start()

    def _look(self) -> None:
        try:
            self._check()
            left = self._until - time.perf_counter()
            if left > 0:
                self._show_left(left)
                return
            why = None
        except Exception as problem:
            why = problem
        self._timer.stop()
        self.hide()
        self.ended.emit(why)

    def _show_left(self, seconds: float) -> None:
        self._seconds.setText(f"Starting in {math.ceil(seconds)}")
