"""An image that can be zoomed and scrolled. Empty until #61 fills it in."""

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from PIL import Image


class ImageDisplay(QWidget):
    """Used by the Screenshot View and the point picker.

    It knows only pixels of the image, which are not points on the desktop.
    """

    pointed_at = Signal(object)
    """The image pixel now under the pointer, as a tuple of x and y, or None if there is none."""
    clicked = Signal(object)
    """The image pixel that was clicked, as a tuple of x and y."""

    def show_image(self, image: "Image.Image") -> None:
        raise NotImplementedError
