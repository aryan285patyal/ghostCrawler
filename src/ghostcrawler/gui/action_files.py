"""The controls for opening and saving Action files. Empty until #65 fills them in."""

from PySide6.QtWidgets import QWidget

from ghostcrawler.gui.shared import ActionList


class ActionFiles(QWidget):
    """A row of controls at the top of the Actions View. It needs only the list they share."""

    def __init__(self, actions: ActionList) -> None:
        super().__init__()
