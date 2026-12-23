"""The View for taking a screenshot and saving it. Empty until #61 fills it in."""

from PySide6.QtWidgets import QVBoxLayout, QWidget

from ghostcrawler.gui.image_display import ImageDisplay
from ghostcrawler.gui.shared import Shared


class ScreenshotView(QWidget):
    title = "Screenshot"

    def __init__(self, shared: Shared) -> None:
        super().__init__()
        QVBoxLayout(self).addWidget(ImageDisplay())

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return False
