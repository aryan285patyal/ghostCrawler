"""An image that can be zoomed and scrolled."""

import math
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QHideEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.geometry import Area

if TYPE_CHECKING:
    from PIL import Image

ZOOMS = (1 / 8, 1 / 6, 1 / 4, 1 / 3, 1 / 2, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32)
"""Physical pixels of the screen for each image pixel. Whole numbers keep every pixel square."""
SCROLL_STEP = 40
WHEEL_NOTCH = 120
"""What Qt reports for one notch of a mouse wheel."""


class ImageDisplay(QWidget):
    """Used by the Screenshot View, the point picker and the marking window.

    It knows only pixels of the image, which are not points on the desktop. An image is shown
    whole at first. It has its own buttons for zooming, and Ctrl with the wheel zooms too.
    """

    pointed_at = Signal(object)
    """The image pixel now under the pointer, as a tuple of x and y, or None if there is none.

    Also when it changes without the pointer moving, by scrolling, zooming or another image."""
    clicked = Signal(object)
    """The image pixel that was clicked, as a tuple of x and y.

    That is where the left button was released, and `pointed_at` has always told it before."""
    box_drawn = Signal(object)
    """The `Area` of the image from where the left button was pressed to where it was released.

    Only if draws_boxes. A press that stays on one pixel draws none."""

    def __init__(self, parent: QWidget | None = None, *, draws_boxes: bool = False) -> None:
        super().__init__(parent)
        self._canvas = _Canvas(draws_boxes)
        self._canvas.box_drawn.connect(self.box_drawn)
        self._canvas.pointed_at.connect(self.pointed_at)
        self._canvas.clicked.connect(self.clicked)
        self._canvas.zoomed.connect(self._show_zoom)
        self._zoom_out = _button("Zoom out", lambda: self._canvas.zoom_step(-1))
        self._zoom_in = _button("Zoom in", lambda: self._canvas.zoom_step(1))
        self._fit = _button("Fit", self._canvas.zoom_to_fit)
        self._full_size = _button("100%", lambda: self._canvas.zoom_to(1))
        self._zoom = QLabel()
        controls = QHBoxLayout()
        for each in (self._zoom_out, self._zoom_in, self._fit, self._full_size, self._zoom):
            controls.addWidget(each)
        controls.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self._canvas, stretch=1)

    def show_image(self, image: "Image.Image") -> None:
        """Show another image, or the first one. Later changes to image are not shown."""
        pixels = image.convert("RGB").tobytes("raw", "BGRX")
        shown = QImage(
            pixels, image.width, image.height, 4 * image.width, QImage.Format.Format_RGB32
        )
        self._canvas.show_image(shown.copy())  # The copy no longer needs pixels to stay.
        for button in (self._fit, self._full_size):
            button.setEnabled(True)

    def show_boxes(self, boxes: Sequence[Area]) -> None:
        """Outline these areas of the image, in place of any shown before."""
        self._canvas.show_boxes(boxes)

    def _show_zoom(self, zoom: float) -> None:
        self._zoom.setText(f"{math.floor(zoom * 100)}%")
        self._zoom_out.setEnabled(zoom > ZOOMS[0])
        self._zoom_in.setEnabled(zoom < ZOOMS[-1])


class _Canvas(QAbstractScrollArea):
    """The image itself and its scroll bars.

    Everything here is in physical pixels of the screen, counted from the corner of the window
    as whole numbers, because the window starts on a whole one. The canvas may not: Qt places
    it in scaled units, so at 150% it can start halfway through a pixel. Lining the image up
    with the window's pixels makes what is under the pointer the same as what is seen there.
    """

    pointed_at = Signal(object)
    clicked = Signal(object)
    box_drawn = Signal(object)
    zoomed = Signal(float)

    def __init__(self, draws_boxes: bool) -> None:
        super().__init__()
        self._draws_boxes = draws_boxes
        self._boxes: tuple[Area, ...] = ()
        self._drawn_from: tuple[int, int] | None = None
        """The pixel where the box that is being drawn began."""
        self._drawn_to: tuple[int, int] | None = None
        """The last pixel the pointer was on since then, as it can leave the image."""
        self._image: QImage | None = None
        self._shrunk: QImage | None = None
        """The image as shown while zoomed out, made when it is first painted."""
        self._zoom: float = 1
        self._fits = True
        """Whether the zoom follows the size of the window, to show the whole image."""
        self._pointer: tuple[int, int] | None = None
        self._told: tuple[int, int] | None = None
        """What `pointed_at` said last."""
        self._pressed = False
        self._turned = 0
        """How far the wheel has turned with Ctrl since the last step of the zoom."""
        self._arranging = False
        self.viewport().setMouseTracking(True)
        self.setAccessibleName("Image")

    def show_image(self, image: QImage) -> None:
        self._image = image
        self._pressed = False
        self._drawn_from = None
        self.zoom_to_fit()

    def show_boxes(self, boxes: Sequence[Area]) -> None:
        self._boxes = tuple(boxes)
        self.viewport().update()

    def zoom_to_fit(self) -> None:
        self._fits = True
        self._arrange()

    def zoom_step(self, direction: int, around: tuple[int, int] | None = None) -> None:
        """Go to the next zoom that is larger, or smaller for -1."""
        if direction > 0:
            zoom = next((zoom for zoom in ZOOMS if zoom > self._zoom), None)
        else:
            zoom = next((zoom for zoom in reversed(ZOOMS) if zoom < self._zoom), None)
        if zoom is not None:
            self.zoom_to(zoom, around)

    def zoom_to(self, zoom: float, around: tuple[int, int] | None = None) -> None:
        """Keep what is at around where it is, or in the middle of the canvas if not given."""
        if self._image is None:
            return
        sizes, corner = self._shown_size(), self._corner()
        seen = self._seen()
        fixed = around or tuple((first + end) // 2 for first, end in seen)
        self._fits = False
        self._zoom = zoom
        self._arrange()
        for bar, at, start, old, new, (first, _) in zip(
            self._bars(), fixed, corner, sizes, self._shown_size(), self._seen(), strict=True
        ):
            bar.setValue((2 * (at - start) + 1) * new // (2 * old) - (at - first))
        self._tell()

    def _arrange(self) -> None:
        """Set the scroll bars, and the zoom if it is to fit, for the size of the canvas."""
        if self._image is None:
            return
        room = self.maximumViewportSize()  # Without scroll bars.
        # The least that `_seen` can give for this size, wherever in the window it starts.
        most = [
            max(math.floor((size - 1) * self.devicePixelRatio()), 1)
            for size in (room.width(), room.height())
        ]
        if self._fits:
            self._zoom = min(1, most[0] / self._image.width(), most[1] / self._image.height())
        shown = self._shown_size()
        self._arranging = True
        # Left to itself, Qt adds them a moment later, and what is under the pointer moves.
        policy = (
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if shown[0] <= most[0] and shown[1] <= most[1]
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        )
        self.setHorizontalScrollBarPolicy(policy)
        self.setVerticalScrollBarPolicy(policy)
        for bar, size, (first, end) in zip(self._bars(), shown, self._seen(), strict=True):
            bar.setSingleStep(SCROLL_STEP)
            bar.setPageStep(max(end - first, 1))
            bar.setRange(0, max(size - (end - first), 0))
        self._arranging = False
        self._shrunk = None
        self.viewport().update()
        self.zoomed.emit(self._zoom)
        self._tell()

    def _bars(self) -> tuple[QScrollBar, QScrollBar]:
        return self.horizontalScrollBar(), self.verticalScrollBar()

    def _shown_size(self) -> tuple[int, int]:
        """The size of the whole image on the screen, at this zoom."""
        assert self._image is not None
        return (
            max(round(self._image.width() * self._zoom), 1),
            max(round(self._image.height() * self._zoom), 1),
        )

    def _seen(self) -> list[tuple[int, int]]:
        """The first pixel of the canvas and the one after its last, across and down.

        Qt gives a widget the pointer only up to the start of its last scaled unit. The pixels in
        the rest of that unit are left out here, and nothing is painted on them.
        """
        scale = self.devicePixelRatio()
        start = self.viewport().mapTo(self.window(), QPoint(0, 0))
        size = self.viewport().size()
        return [
            # A little is allowed for rounding, as 1.1 * 10 is more than 11.
            (math.ceil(at * scale - 1e-6), math.floor((at + length - 1) * scale + 1e-6) + 1)
            for at, length in ((start.x(), size.width()), (start.y(), size.height()))
        ]

    def _corner(self) -> tuple[int, int]:
        """Where the top left of the image is. It can be scrolled out of sight."""
        x, y = (
            first + max(end - first - size, 0) // 2 - bar.value()
            for (first, end), size, bar in zip(
                self._seen(), self._shown_size(), self._bars(), strict=True
            )
        )
        return x, y

    def _pixel_under_pointer(self) -> tuple[int, int] | None:
        if self._image is None or self._pointer is None:
            return None
        pixel = []
        for at, (first, end), start, size, length in zip(
            self._pointer,
            self._seen(),
            self._corner(),
            self._shown_size(),
            (self._image.width(), self._image.height()),
            strict=True,
        ):
            if not (first <= at < end and start <= at < start + size):
                return None
            # The image pixel at the middle of this one.
            pixel.append((2 * (at - start) + 1) * length // (2 * size))
        return pixel[0], pixel[1]

    def _tell(self) -> None:
        if self._arranging:
            return
        pixel = self._pixel_under_pointer()
        if pixel != self._told:
            self._told = pixel
            if self._drawn_from is not None and pixel is not None:
                self._drawn_to = pixel
                self.viewport().update()
            self.pointed_at.emit(pixel)

    def _follow(self, position: QPointF) -> None:
        """Note where the pointer is. Qt gives the exact place, but in scaled units."""
        scale = self.devicePixelRatio()
        in_window = self.viewport().mapTo(self.window(), position)
        self._pointer = (round(in_window.x() * scale), round(in_window.y() * scale))
        self._tell()

    def _lose_pointer(self) -> None:
        self._pointer = None
        self._tell()

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._image is None:
            return
        scale = self.devicePixelRatio()
        start = self.viewport().mapTo(self.window(), QPoint(0, 0))
        painter = QPainter(self.viewport())
        painter.translate(-start.x(), -start.y())
        painter.scale(1 / scale, 1 / scale)
        (first_x, end_x), (first_y, end_y) = self._seen()
        painter.setClipRect(QRect(first_x, first_y, end_x - first_x, end_y - first_y))
        x, y = self._corner()
        if self._zoom < 1:
            if self._shrunk is None:
                self._shrunk = self._image.scaled(
                    *self._shown_size(),
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            painter.drawImage(QPointF(x, y), self._shrunk)
        else:
            # Only the part in sight. Qt loses precision over a whole image at a high zoom.
            zoom = int(self._zoom)
            left, top = max((first_x - x) // zoom, 0), max((first_y - y) // zoom, 0)
            width = min((end_x - x - 1) // zoom + 1, self._image.width()) - left
            height = min((end_y - y - 1) // zoom + 1, self._image.height()) - top
            painter.drawImage(
                QRectF(x + left * zoom, y + top * zoom, width * zoom, height * zoom),
                self._image,
                QRectF(left, top, width, height),
            )
        for box in self._boxes:
            self._outline(painter, box, x, y, "#ff2d95")
        if drawn := self._drawn():
            self._outline(painter, drawn, x, y, "#ffeb00")
        painter.end()

    def _outline(self, painter: QPainter, box: Area, x: int, y: int, colour: str) -> None:
        """Around the box, so that the pixels in it can still be seen. (x, y) is the image's."""
        assert self._image is not None
        across, down = (
            size / length
            for size, length in zip(
                self._shown_size(), (self._image.width(), self._image.height()), strict=True
            )
        )
        around = QRectF(
            x + box.left * across, y + box.top * down, box.width * across, box.height * down
        )
        # A dark line outside the bright one shows on any image.
        for distance, line in ((3.0, QColor("black")), (1.0, QColor(colour))):
            painter.setPen(QPen(line, 2))
            painter.drawRect(around.adjusted(-distance, -distance, distance, distance))

    def _drawn(self) -> Area | None:
        """The box that is being drawn, if it is more than one pixel."""
        if self._drawn_from is None or self._drawn_to in (None, self._drawn_from):
            return None
        assert self._drawn_to is not None
        (x1, y1), (x2, y2) = self._drawn_from, self._drawn_to
        return Area(min(x1, x2), min(y1, y2), max(x1, x2) + 1, max(y1, y2) + 1)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self.viewport().update()
        self._tell()

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._arrange()

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self._arrange()  # The window is now on a monitor with another scaling.
        return handled

    def hideEvent(self, event: QHideEvent) -> None:
        self._pressed = False
        self._drawn_from = None
        self._lose_pointer()

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Leave:
            self._lose_pointer()
        return super().viewportEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._follow(event.position())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._follow(event.position())
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = self._told is not None
            if self._draws_boxes:
                self._drawn_from = self._drawn_to = self._told

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.mousePressEvent(event)  # What Qt sends in place of the second press.

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._follow(event.position())
        if event.button() == Qt.MouseButton.LeftButton:
            drawn, self._drawn_from = self._drawn(), None
            pressed, self._pressed = self._pressed, False
            self.viewport().update()
            if drawn:
                self.box_drawn.emit(drawn)
            if pressed and self._told is not None:
                self.clicked.emit(self._told)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(event)
            return
        self._follow(event.position())
        self._turned += event.angleDelta().y()  # A touchpad sends less than a notch at a time.
        while abs(self._turned) >= WHEEL_NOTCH:
            direction = 1 if self._turned > 0 else -1
            self._turned -= direction * WHEEL_NOTCH
            self.zoom_step(direction, self._pointer)
        event.accept()


def _button(text: str, action: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.setEnabled(False)  # Until there is an image.
    button.setAutoDefault(False)  # Enter should not press it in a dialog.
    button.clicked.connect(lambda: action())
    return button
