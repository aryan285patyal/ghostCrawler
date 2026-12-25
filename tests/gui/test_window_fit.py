"""Windows of the GUI open where the whole of them can be seen."""

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QWidget

from ghostcrawler.gui import window_fit
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.gui.window_fit import open_within_screen


@pytest.mark.parametrize(
    ("room", "size"),
    [
        (QRect(0, 0, 1920, 1040), (1000, 700)),
        # A laptop of 2560 by 1600 at 225%, and one with the taskbar at the left.
        (QRect(0, 0, 1137, 663), (1000, 615)),
        (QRect(60, 0, 900, 1000), (884, 700)),
    ],
)
def test_a_window_is_no_larger_than_the_room_on_the_screen(
    monkeypatch: pytest.MonkeyPatch, room: QRect, size: tuple[int, int]
) -> None:
    monkeypatch.setattr(window_fit, "room_for", lambda window: room)
    window = QWidget()

    open_within_screen(window, 1000, 700)

    assert (window.width(), window.height()) == size
    whole = QRect(window.pos(), window.size()).adjusted(0, 0, window_fit.EDGES, window_fit.TITLE)
    assert room.contains(whole)


def test_the_main_window_can_be_as_small_as_a_scaled_laptop_needs(gui: MainWindow) -> None:
    gui.show()

    assert gui.minimumSizeHint().height() <= 600
