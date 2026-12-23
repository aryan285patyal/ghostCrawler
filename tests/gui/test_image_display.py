"""The scaling tests run this whole file again, because Qt reads the scale only when it starts."""

import os
import random
import subprocess
import sys

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QLabel, QPushButton, QWidget

from ghostcrawler.gui.image_display import ImageDisplay

Pixel = tuple[int, int]

WIDTH, HEIGHT = 250, 200
CORNERS = [(0, 0), (WIDTH - 1, 0), (0, HEIGHT - 1), (WIDTH - 1, HEIGHT - 1)]
MARK = 77
"""The blue of every pixel of the image, which nothing else in the window has."""


def image_that_tells_its_pixels() -> Image.Image:
    """Red is the x and green the y of each pixel."""
    image = Image.new("RGB", (WIDTH, HEIGHT))
    image.putdata([(x, y, MARK) for y in range(HEIGHT) for x in range(WIDTH)])
    return image


class Desk:
    """A window with an image display in it, used in physical pixels like a real mouse."""

    def __init__(self) -> None:
        self.window = QWidget()
        self.window.resize(231, 263)
        self.display = ImageDisplay(self.window)
        # At an odd place, which is between two physical pixels at 150% and 225%.
        self.display.setGeometry(11, 7, 203, 239)
        self.pointed: list[Pixel | None] = []
        self.clicked: list[Pixel] = []
        self.display.pointed_at.connect(self.pointed.append)
        self.display.clicked.connect(self.clicked.append)
        self.window.show()
        self.scale = self.window.devicePixelRatio()

    def picture(self) -> QImage:
        QApplication.processEvents()
        return self.window.grab().toImage()

    def pixel_in(self, picture: QImage, x: int, y: int) -> Pixel | None:
        """Which pixel of the image is seen there, going only by its colour."""
        colour = picture.pixelColor(x, y)
        return (colour.red(), colour.green()) if colour.blue() == MARK else None

    def find(self, pixel: Pixel) -> Pixel:
        """A place in the window where that pixel of the image is seen."""
        picture = self.picture().convertToFormat(QImage.Format.Format_RGB32)
        colour = bytes([MARK, pixel[1], pixel[0]])
        content = bytes(picture.constBits())
        for y in range(picture.height()):
            for x in range(picture.width()):
                at = y * picture.bytesPerLine() + 4 * x
                if content[at : at + 3] == colour:
                    return x, y
        raise AssertionError(f"{pixel} is not to be seen")

    def mouse(
        self,
        kind: QEvent.Type,
        x: int,
        y: int,
        button: Qt.MouseButton = Qt.MouseButton.NoButton,
        held: Qt.MouseButton = Qt.MouseButton.NoButton,
    ) -> None:
        where = QPointF(x / self.scale, y / self.scale)
        handle = self.window.windowHandle()
        assert handle is not None
        everywhere = QPointF(handle.position()) + where
        event = QMouseEvent(
            kind, where, everywhere, button, held, Qt.KeyboardModifier.NoModifier
        )
        QApplication.sendEvent(handle, event)

    def move(self, x: int, y: int) -> None:
        self.mouse(QEvent.Type.MouseMove, x, y)

    def press(self, x: int, y: int, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
        self.move(x, y)  # As a real mouse, which cannot press where it has not gone.
        self.mouse(QEvent.Type.MouseButtonPress, x, y, button, button)

    def release(self, x: int, y: int, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
        self.mouse(QEvent.Type.MouseButtonRelease, x, y, button)

    @property
    def told(self) -> Pixel | None:
        return self.pointed[-1] if self.pointed else None

    def button(self, name: str) -> QPushButton:
        [button] = [b for b in self.display.findChildren(QPushButton) if b.text() == name]
        return button

    def zoom_in(self, times: int = 1) -> None:
        for _ in range(times):
            QTest.mouseClick(self.button("Zoom in"), Qt.MouseButton.LeftButton)

    def full_size(self) -> None:
        QTest.mouseClick(self.button("100%"), Qt.MouseButton.LeftButton)

    @property
    def zoom(self) -> str:
        [label] = self.display.findChildren(QLabel)
        return label.text()

    def scroll_towards(self, corner: Pixel) -> None:
        area = self.display.findChild(QAbstractScrollArea)
        assert area is not None
        across, down = area.horizontalScrollBar(), area.verticalScrollBar()
        across.setValue(across.maximum() if corner[0] else 0)
        down.setValue(down.maximum() if corner[1] else 0)


@pytest.fixture
def desk() -> Desk:
    desk = Desk()
    desk.display.show_image(image_that_tells_its_pixels())
    return desk


def test_the_pixel_told_is_the_one_seen_there_at_every_zoom(desk: Desk) -> None:
    chance = random.Random(1)
    zooms: list[str] = []
    while desk.button("Zoom out").isEnabled():
        QTest.mouseClick(desk.button("Zoom out"), Qt.MouseButton.LeftButton)
    while True:
        zooms.append(desk.zoom)
        percent = int(desk.zoom.removesuffix("%"))
        # Zoomed out, a place shows a mix of the pixels around it.
        near = 0 if percent >= 100 else 0.5 * 100 / percent + 1
        for corner in CORNERS:
            desk.scroll_towards(corner)
            picture = desk.picture()
            seen = 0
            for _ in range(150):
                x, y = chance.randrange(picture.width()), chance.randrange(picture.height())
                # From outside each time, because Qt does not notice that the pointer has left if
                # it goes straight to the very edge of a scroll bar.
                desk.move(1, 1)
                desk.move(x, y)
                pixel = desk.pixel_in(picture, x, y)
                if pixel is None or desk.told is None:
                    assert desk.told == pixel, (desk.zoom, x, y)
                else:
                    seen += 1
                    assert abs(desk.told[0] - pixel[0]) <= near, (desk.zoom, x, y)
                    assert abs(desk.told[1] - pixel[1]) <= near, (desk.zoom, x, y)
            assert seen or percent <= 25
        if not desk.button("Zoom in").isEnabled():
            break
        desk.zoom_in()
    assert zooms[0] == "12%" and "100%" in zooms and zooms[-1] == "3200%"


@pytest.mark.parametrize("corner", CORNERS)
@pytest.mark.parametrize("zoomed_in", [0, 1, 4, 9])
def test_every_corner_can_be_clicked_and_nothing_beyond_it(
    desk: Desk, corner: Pixel, zoomed_in: int
) -> None:
    desk.full_size()
    desk.zoom_in(zoomed_in)
    desk.scroll_towards(corner)
    x, y = desk.find(corner)
    size = int(desk.zoom.removesuffix("%")) // 100

    # `find` gives the first place, at the top left of what may be many that show this pixel.
    for across, down in [(0, 0), (size - 1, size - 1)]:
        desk.press(x + across, y + down)
        desk.release(x + across, y + down)
    assert desk.clicked == [corner, corner]

    beyond_x = x + size if corner[0] else x - 1
    beyond_y = y + size if corner[1] else y - 1
    for outside in [(beyond_x, y), (x, beyond_y)]:
        desk.press(*outside)
        desk.release(*outside)
        assert desk.told is None
    assert desk.clicked == [corner, corner]


def test_zoomed_in_every_pixel_is_a_square_with_sharp_edges(desk: Desk) -> None:
    desk.full_size()
    desk.zoom_in(5)
    assert desk.zoom == "800%"
    desk.scroll_towards((0, 0))
    left, top = desk.find((0, 0))
    picture = desk.picture()

    for y in range(40):
        for x in range(40):
            assert desk.pixel_in(picture, left + x, top + y) == (x // 8, y // 8)


def test_at_100_percent_an_image_pixel_is_one_physical_pixel(desk: Desk) -> None:
    desk.full_size()
    desk.scroll_towards((0, 0))
    left, top = desk.find((0, 0))
    picture = desk.picture()

    row = [desk.pixel_in(picture, left + x, top) for x in range(100)]
    assert row == [(x, 0) for x in range(100)]


def test_an_image_is_shown_whole_at_first_and_when_the_window_is_resized(desk: Desk) -> None:
    def whole() -> bool:
        area = desk.display.findChild(QAbstractScrollArea)
        assert area is not None
        bars = (area.horizontalScrollBar(), area.verticalScrollBar())
        return not any(bar.maximum() or bar.isVisible() for bar in bars)

    at_first = desk.zoom
    assert whole()
    desk.display.resize(100, 120)
    assert whole() and desk.zoom != at_first

    desk.zoom_in(3)
    assert not whole()
    QTest.mouseClick(desk.button("Fit"), Qt.MouseButton.LeftButton)
    assert whole()

    desk.zoom_in(3)
    desk.display.show_image(image_that_tells_its_pixels())
    assert whole()


def test_a_small_image_is_not_enlarged_to_fit(desk: Desk) -> None:
    desk.display.show_image(Image.new("RGB", (5, 4)))

    assert desk.zoom == "100%"


def test_ctrl_and_the_wheel_zoom_around_the_pointer(desk: Desk) -> None:
    desk.full_size()
    desk.zoom_in(3)
    x, y = desk.find((110, 90))
    desk.move(x, y)
    area = desk.display.findChild(QAbstractScrollArea)
    assert area is not None

    def turn(amount: int) -> None:
        where = QPointF(x / desk.scale, y / desk.scale)
        event = QWheelEvent(
            area.viewport().mapFrom(desk.window, where),
            where,
            QPoint(),
            QPoint(0, amount),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.ControlModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(area.viewport(), event)

    turn(60)
    assert desk.zoom == "400%"  # Half a step, as a touchpad sends.
    for expected in ["600%", "800%", "1200%"]:
        turn(60)
        assert desk.zoom == expected
        assert desk.pixel_in(desk.picture(), x, y) == desk.told == (110, 90)
        turn(60)
    turn(-180)
    assert desk.zoom == "800%"


def test_scrolling_and_zooming_under_a_still_pointer_tell_the_new_pixel(desk: Desk) -> None:
    desk.full_size()
    desk.zoom_in(3)
    desk.scroll_towards((0, 0))
    x, y = desk.find((3, 3))
    desk.move(x, y)
    assert desk.told == (3, 3)

    desk.scroll_towards(CORNERS[-1])
    after_scrolling = desk.told
    assert after_scrolling == desk.pixel_in(desk.picture(), x, y) != (3, 3)

    desk.button("Zoom in").click()
    assert desk.told == desk.pixel_in(desk.picture(), x, y) != after_scrolling


def test_no_pixel_is_told_once_the_pointer_or_the_display_is_gone(desk: Desk) -> None:
    x, y = desk.find((0, 0))
    desk.move(x, y)
    desk.move(1, 1)
    assert desk.pointed == [(0, 0), None]

    desk.move(x, y)
    desk.window.hide()
    assert desk.pointed == [(0, 0), None, (0, 0), None]


def test_only_a_left_press_and_release_on_the_image_is_a_click(desk: Desk) -> None:
    desk.full_size()
    desk.scroll_towards((0, 0))
    x, y = desk.find((9, 9))

    desk.press(x, y, Qt.MouseButton.RightButton)
    desk.release(x, y, Qt.MouseButton.RightButton)
    desk.press(x, y)
    desk.release(1, 1)
    desk.press(1, 1)
    desk.release(x, y)
    assert desk.clicked == []

    desk.press(x, y)
    desk.mouse(QEvent.Type.MouseMove, x + 1, y, held=Qt.MouseButton.LeftButton)
    desk.release(x + 1, y)
    assert desk.clicked == [desk.told] == [(10, 9)]


def test_without_an_image_there_is_nothing_to_zoom_or_click() -> None:
    desk = Desk()

    desk.press(60, 60)
    desk.release(60, 60)

    assert desk.clicked == desk.pointed == []
    assert not any(button.isEnabled() for button in desk.display.findChildren(QPushButton))


def test_images_of_every_kind_are_shown(desk: Desk) -> None:
    for mode in ["L", "RGBA", "P", "1"]:
        desk.display.show_image(Image.new("RGB", (5, 4), "white").convert(mode))
        # At 100%, in the middle of the display.
        picture = desk.picture()
        whites = sum(
            picture.pixelColor(x, y).name() == "#ffffff"
            for x in range(picture.width())
            for y in range(picture.height())
        )
        assert whites >= 20


@pytest.mark.skipif("QT_SCALE_FACTOR" not in os.environ, reason="Only when run again below")
def test_this_run_is_at_the_scale_asked_for(desk: Desk) -> None:
    assert desk.scale == float(os.environ["QT_SCALE_FACTOR"])


@pytest.mark.skipif("QT_SCALE_FACTOR" in os.environ, reason="It is being run again already")
@pytest.mark.parametrize("scale", ["1.5", "2.25"])
def test_all_of_this_holds_at_other_display_scalings(scale: str) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__],
        env={**os.environ, "QT_SCALE_FACTOR": scale},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout
