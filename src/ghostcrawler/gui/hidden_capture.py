"""Taking a screenshot that the GUI is not in. Does nothing until #61 fills it in."""

from ghostcrawler.gui.shared import WindowControl
from ghostcrawler.screen import Screen, Screenshot


class HiddenCapture:
    """`ghostcrawler.capture` with the GUI hidden, for the Screenshot View and the point picker.

    The point picker calls it while its own window is open as well, so every visible window of
    the GUI has to be hidden and brought back, not only the main one.
    """

    def __init__(self, screen: Screen, window: WindowControl) -> None:
        self._screen = screen
        self._window = window

    def __call__(self, monitor: int) -> Screenshot:
        """Raises ScreenError and OSError as `ghostcrawler.capture` does, with the GUI back."""
        raise NotImplementedError
