"""The View for taking a screenshot, looking at it and saving it."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.geometry import Area
from ghostcrawler.gui.image_display import ImageDisplay
from ghostcrawler.gui.shared import Shared, numbered_monitors
from ghostcrawler.screen import ScreenError, Screenshot


class ScreenshotView(QWidget):
    title = "Screenshot"

    def __init__(self, shared: Shared) -> None:
        super().__init__()
        self._shared = shared
        self._screenshot: Screenshot | None = None
        self._monitors = QComboBox()
        """Each one's data is its number in `_areas`."""
        self._areas: dict[int, Area] = {}
        self._monitors.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        label = QLabel("&Monitor")
        label.setBuddy(self._monitors)
        take = QPushButton("Take screenshot")
        take.clicked.connect(self._take)
        self._save_button = QPushButton("Save…")
        self._save_button.setEnabled(False)
        self._save_button.clicked.connect(self._save)
        self._message = QLabel("GhostCrawler hides while it takes a screenshot")
        self._message.setObjectName("message")
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)
        self._display = ImageDisplay()
        controls = QHBoxLayout()
        for each in (label, self._monitors, take, self._save_button):
            controls.addWidget(each)
        controls.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self._message)
        layout.addWidget(self._display, stretch=1)

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return False  # A screenshot is kept only if asked for, and is easily taken again.

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._list_monitors()

    def _list_monitors(self) -> bool:
        """List them as they are now, with the same one chosen. Gives whether that worked."""
        chosen = self._areas.get(self._monitors.currentData())
        try:
            self._areas = numbered_monitors(self._shared.screen)
        except OSError as failure:
            self._message.setText(str(failure))
            return False
        self._monitors.clear()
        for number, area in self._areas.items():
            primary = ", primary" if number == 1 else ""
            self._monitors.addItem(f"{number}: {area}{primary}", number)
            if area == chosen:
                self._monitors.setCurrentIndex(self._monitors.count() - 1)
        return True

    def _take(self) -> None:
        chosen = self._areas.get(self._monitors.currentData())
        # First, because the numbers change when a monitor comes or goes.
        if not self._list_monitors():
            return
        if chosen not in (None, *self._areas.values()):
            self._message.setText(f"The monitor at {chosen} is gone. Choose another")
            return
        try:
            screenshot = self._shared.capture(self._monitors.currentData())
        except (ScreenError, OSError) as failure:
            self._list_monitors()
            self._message.setText(str(failure))
            return
        self._screenshot = screenshot
        self._display.show_image(screenshot.image)
        self._save_button.setEnabled(True)
        self._message.setText(f"It shows {screenshot.area} of the desktop. It is not saved yet")

    def _save(self) -> None:
        assert self._screenshot is not None
        dialog = QFileDialog(self._shared.window.dialog_parent, "Save the screenshot")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("PNG image (*.png)")
        dialog.setDefaultSuffix("png")
        dialog.selectFile("screenshot.png")
        chosen = dialog.exec() == QDialog.DialogCode.Accepted
        path = Path(dialog.selectedFiles()[0]) if chosen else None
        dialog.deleteLater()
        if path is None:
            return
        try:
            self._screenshot.image.save(path, "PNG")
        except OSError as failure:
            self._message.setText(f"It could not be saved: {failure}")
        else:
            self._message.setText(f"Saved {path}")
