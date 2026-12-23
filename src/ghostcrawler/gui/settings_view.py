"""The View for changing the saved settings. Empty until #59 fills it in."""

from PySide6.QtWidgets import QWidget

from ghostcrawler.gui.shared import Shared


class SettingsView(QWidget):
    title = "Settings"

    def __init__(self, shared: Shared) -> None:
        super().__init__()

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return False
