"""The small window that counts down before a run. Empty until #62 fills it in."""

from PySide6.QtWidgets import QWidget


class Countdown(QWidget):
    """A window of its own, which must never take the focus."""
