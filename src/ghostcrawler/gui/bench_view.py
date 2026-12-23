"""The View for running the Bench. Empty until #60 fills it in."""

from PySide6.QtWidgets import QWidget

from ghostcrawler.gui.shared import Shared


class BenchView(QWidget):
    title = "Bench"

    def __init__(self, shared: Shared) -> None:
        super().__init__()

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return False
