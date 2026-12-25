import random
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageChops
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QFileDialog, QLabel, QPushButton, QWidget

from ghostcrawler import (
    Area,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    ScreenError,
)
from ghostcrawler.cli import main
from ghostcrawler.gui.image_display import ImageDisplay
from ghostcrawler.gui.screenshot_view import ScreenshotView
from ghostcrawler.gui.shared import Shared
from ghostcrawler.gui.window import MainWindow, build_window

PRIMARY, LEFT, RIGHT = Area(0, 0, 120, 80), Area(-60, -20, 0, 40), Area(120, 0, 170, 50)


class ChangingScreen(FakeScreen):
    """Three monitors that all look different, and that can fail or be unplugged."""

    def __init__(self) -> None:
        noise = Image.frombytes("RGB", (230, 100), random.Random(1).randbytes(230 * 100 * 3))
        super().__init__(noise, [RIGHT, LEFT, PRIMARY])
        self.failure: OSError | None = None
        self.on_grab: Callable[[], None] = lambda: None

    def monitors(self) -> list[Area]:
        if self.failure:
            raise self.failure
        return list(self._monitors)

    def unplug(self, area: Area) -> None:
        self._monitors = [each for each in self._monitors if each != area]

    def grab(self, area: Area) -> Image.Image:
        self.on_grab()
        return super().grab(area)


@pytest.fixture
def screen() -> ChangingScreen:
    return ChangingScreen()


@pytest.fixture
def view(shared: Shared) -> ScreenshotView:
    view = ScreenshotView(shared)
    view.show()
    return view


def button(view: QWidget, text: str) -> QPushButton:
    [found] = [each for each in view.findChildren(QPushButton) if each.text() == text]
    return found


def monitors(view: QWidget) -> QComboBox:
    [choice] = view.findChildren(QComboBox)
    return choice


def message(view: QWidget) -> str:
    [label] = view.findChildren(QLabel, "message")
    return label.text()


def save_as(view: QWidget, path: Path | None) -> None:
    """Press Save and choose path in the dialog, or cancel it if there is none."""

    def answer() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QFileDialog)
        if path is None:
            dialog.reject()
        else:
            dialog.selectFile(str(path))
            dialog.accept()

    QTimer.singleShot(0, answer)
    button(view, "Save…").click()


def test_monitors_have_their_numbers_and_the_primary_one_is_chosen(view: ScreenshotView) -> None:
    choice = monitors(view)

    assert [choice.itemText(row) for row in range(choice.count())] == [
        "1: (0, 0) to (119, 79), primary",
        "2: (-60, -20) to (-1, 39)",
        "3: (120, 0) to (169, 49)",
    ]
    assert choice.currentIndex() == 0


@pytest.mark.parametrize("number", [1, 2, 3])
def test_the_saved_png_is_the_same_as_from_the_command_line(
    view: ScreenshotView, screen: ChangingScreen, tmp_path: Path, number: int
) -> None:
    monitors(view).setCurrentIndex(number - 1)
    button(view, "Take screenshot").click()
    button(view, "Zoom in").click()
    save_as(view, tmp_path / "gui.png")
    arguments = ["screen", "capture", "--monitor", str(number), "--output"]
    assert main([*arguments, str(tmp_path / "cli.png")], screen=screen) == 0

    with Image.open(tmp_path / "gui.png") as saved, Image.open(tmp_path / "cli.png") as expected:
        assert saved.format == "PNG"
        assert (saved.size, saved.mode) == (expected.size, expected.mode)
        assert ImageChops.difference(saved, expected).getbbox() is None
    assert str(tmp_path / "gui.png") in message(view)


def test_the_window_is_hidden_during_the_capture_and_shows_the_result(
    mouse: FakeMouseBackend, keyboard: FakeKeyboardBackend, screen: ChangingScreen
) -> None:
    gui = build_window(mouse, keyboard, screen, FakeAppsBackend())
    [view] = gui.findChildren(ScreenshotView)
    gui.show()
    visible: list[bool] = []
    screen.on_grab = lambda: visible.append(gui.isVisible())

    button(view, "Take screenshot").click()

    assert visible == [False]
    assert gui.isVisible()
    assert "(0, 0) to (119, 79)" in message(view)
    assert button(view, "Fit").isEnabled()  # The display has an image.


def test_nothing_is_written_before_save(
    view: ScreenshotView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    written: list[object] = []
    monkeypatch.setattr(Image.Image, "save", lambda *given, **_: written.append(given))
    assert not button(view, "Save…").isEnabled()

    button(view, "Take screenshot").click()
    save_as(view, None)

    assert written == [] and list(tmp_path.iterdir()) == []


def test_png_is_added_to_a_name_without_it(view: ScreenshotView, tmp_path: Path) -> None:
    button(view, "Take screenshot").click()

    save_as(view, tmp_path / "desktop")

    assert [path.name for path in tmp_path.iterdir()] == ["desktop.png"]


@pytest.mark.parametrize("failure", [OSError("The screen is locked"), ScreenError("Try again")])
def test_a_failed_capture_is_explained_and_can_be_tried_again(
    shared: Shared, failure: Exception
) -> None:
    failures = [failure]

    def capture(monitor: int) -> object:
        if failures:
            raise failures.pop()
        return shared.capture(monitor)

    view = ScreenshotView(replace(shared, capture=capture))  # type: ignore[arg-type]
    view.show()

    button(view, "Take screenshot").click()
    assert str(failure) in message(view)
    assert not button(view, "Save…").isEnabled()

    button(view, "Take screenshot").click()
    assert str(failure) not in message(view)
    assert button(view, "Save…").isEnabled()


def test_a_failed_save_is_explained_and_can_be_tried_again(
    view: ScreenshotView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    button(view, "Take screenshot").click()

    def fail(*_: object, **__: object) -> None:
        raise OSError("The disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(Image.Image, "save", fail)
        save_as(view, tmp_path / "desktop.png")
    assert "The disk is full" in message(view)

    save_as(view, tmp_path / "desktop.png")
    assert (tmp_path / "desktop.png").exists()
    assert "The disk is full" not in message(view)


def test_a_monitor_that_was_unplugged_is_explained_and_no_longer_listed(
    view: ScreenshotView, screen: ChangingScreen
) -> None:
    monitors(view).setCurrentIndex(2)
    screen.unplug(RIGHT)

    button(view, "Take screenshot").click()

    assert "(120, 0) to (169, 49) is gone" in message(view)
    assert monitors(view).count() == 2 and monitors(view).currentIndex() == 0


def test_the_chosen_monitor_is_captured_though_its_number_has_changed(
    view: ScreenshotView, screen: ChangingScreen
) -> None:
    monitors(view).setCurrentIndex(2)
    screen.unplug(LEFT)

    button(view, "Take screenshot").click()

    assert "(120, 0) to (169, 49)" in message(view) and "gone" not in message(view)
    assert monitors(view).currentText() == "2: (120, 0) to (169, 49)"


def test_another_monitor_is_never_captured_in_place_of_one_that_is_gone(
    view: ScreenshotView, screen: ChangingScreen
) -> None:
    monitors(view).setCurrentIndex(1)
    screen.unplug(LEFT)  # The one on the right now has its number.

    button(view, "Take screenshot").click()

    assert "(-60, -20) to (-1, 39) is gone" in message(view)
    assert not button(view, "Save…").isEnabled()


def test_the_monitors_are_read_again_each_time_the_view_is_shown(
    view: ScreenshotView, screen: ChangingScreen
) -> None:
    monitors(view).setCurrentIndex(2)
    view.hide()
    screen.unplug(LEFT)
    view.show()

    # The same monitor is still chosen, though it has another number now.
    assert monitors(view).currentText() == "2: (120, 0) to (169, 49)"


def test_monitors_that_cannot_be_read_are_explained_and_can_be_tried_again(
    shared: Shared, screen: ChangingScreen
) -> None:
    screen.failure = OSError("Windows could not list the monitors")
    view = ScreenshotView(shared)
    view.show()
    assert "Windows could not list the monitors" in message(view)

    button(view, "Take screenshot").click()
    assert "Windows could not list the monitors" in message(view)

    screen.failure = None
    button(view, "Take screenshot").click()
    assert button(view, "Save…").isEnabled()
    assert "Windows could not" not in message(view)


def test_the_image_has_most_of_the_view(gui: MainWindow) -> None:
    [view] = gui.findChildren(ScreenshotView)
    [display] = view.findChildren(ImageDisplay)
    view.resize(800, 600)
    view.show()

    assert display.height() > 450
