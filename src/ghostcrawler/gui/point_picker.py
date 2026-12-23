"""Picking a point on a screenshot. Does nothing until #64 fills it in."""

from collections.abc import Callable

from ghostcrawler.geometry import Point
from ghostcrawler.gui.shared import WindowControl
from ghostcrawler.screen import Screen, Screenshot


class ScreenshotPointPicker:
    """The real `PointPicker`.

    capture hides this picker's own window too. That would end a QDialog's exec(), so `pick` has
    to wait in a QEventLoop of its own if another monitor can be chosen meanwhile.
    """

    def __init__(
        self, screen: Screen, capture: Callable[[int], Screenshot], window: WindowControl
    ) -> None:
        self._screen = screen
        self._capture = capture
        self._window = window

    def pick(self) -> Point | None:
        raise NotImplementedError
