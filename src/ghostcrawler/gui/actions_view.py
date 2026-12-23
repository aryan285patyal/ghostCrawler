"""The View for building a list of Actions and running them. Empty until #63 fills it in."""

from PySide6.QtWidgets import QVBoxLayout, QWidget

from ghostcrawler.gui.action_files import ActionFiles
from ghostcrawler.gui.action_form import ActionForm
from ghostcrawler.gui.shared import Shared


class ActionsView(QWidget):
    title = "Actions"

    def __init__(self, shared: Shared) -> None:
        super().__init__()
        self._actions = shared.actions
        layout = QVBoxLayout(self)
        layout.addWidget(ActionFiles(shared.actions))
        layout.addWidget(ActionForm(shared.point_picker))

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return self._actions.has_unsaved_changes
