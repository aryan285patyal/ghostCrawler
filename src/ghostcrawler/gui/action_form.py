"""The form for one Action. Empty until #63 fills it in."""

from PySide6.QtWidgets import QWidget

from ghostcrawler.gui.shared import PointPicker


class ActionForm(QWidget):
    def __init__(self, point_picker: PointPicker) -> None:
        super().__init__()
