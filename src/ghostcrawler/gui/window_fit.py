"""Opening a window where the whole of it can be seen."""

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QWidget

TITLE = 48
"""Room for the title bar and the edges, which Windows adds to a window. It is more than enough."""
EDGES = 16


def room_for(window: QWidget) -> QRect:
    """The part of its screen that the taskbar leaves free."""
    return window.screen().availableGeometry()


def open_within_screen(window: QWidget, width: int, height: int) -> None:
    """Give a window that is not shown yet this size, or less on a small screen or one that shows
    everything large, and put it in the middle."""
    room = room_for(window)
    width, height = min(width, room.width() - EDGES), min(height, room.height() - TITLE)
    window.resize(width, height)
    window.move(
        room.left() + (room.width() - EDGES - width) // 2,
        room.top() + (room.height() - TITLE - height) // 2,
    )
