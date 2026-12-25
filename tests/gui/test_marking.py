"""The marking window, used with the mouse and keyboard as a person does."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QPushButton, QWidget

from ghostcrawler import Area
from ghostcrawler.cli import main
from ghostcrawler.gui.image_display import ImageDisplay
from ghostcrawler.gui.marking import MarkingWindow
from ghostcrawler.test_set import Question, load_test_set

SIZE = (200, 100)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for name in ("a.png", "b.PNG"):
        Image.new("RGB", SIZE, "white").save(tmp_path / name)
    (tmp_path / "notes.txt").write_text("not an image")
    return tmp_path


class Used:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.window = MarkingWindow(folder)
        self.window.show()
        self.press("100%")

    def control(self, name: str) -> Any:
        [found] = [w for w in self.window.findChildren(QWidget) if w.accessibleName() == name]
        return found

    def button(self, name: str) -> QPushButton:
        [found] = [w for w in self.window.findChildren(QPushButton) if w.text() == name]
        return found

    def press(self, name: str) -> None:
        self.button(name).click()

    def say(self, text: str) -> None:
        field = self.control("What to find")
        field.clear()
        QTest.keyClicks(field, text)

    def place(self, x: int, y: int) -> QPoint:
        """Where that pixel is in the canvas. At 100% the image is in its middle."""
        QApplication.processEvents()
        room = self.canvas.size()
        return QPoint((room.width() - SIZE[0]) // 2 + x, (room.height() - SIZE[1]) // 2 + y)

    @property
    def canvas(self) -> QWidget:
        canvas = self.control("Image")
        assert isinstance(canvas, QAbstractScrollArea)
        return canvas.viewport()

    def drag(self, start: tuple[int, int], *to: tuple[int, int]) -> None:
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        steps = [(QEvent.Type.MouseMove, start, none), (QEvent.Type.MouseButtonPress, start, left)]
        steps += [(QEvent.Type.MouseMove, each, none) for each in to]
        steps += [(QEvent.Type.MouseButtonRelease, to[-1], left)]
        for kind, at, button in steps:
            place = QPointF(self.place(*at))
            in_window = QPointF(self.canvas.mapTo(self.window, place.toPoint()))
            held = none if kind == QEvent.Type.MouseButtonRelease else left
            event = QMouseEvent(kind, place, in_window, button, held, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(self.canvas, event)

    @property
    def listed(self) -> list[str]:
        rows = self.control("Marked in this image")
        return [rows.item(at).text() for at in range(rows.count())]

    @property
    def saved(self) -> dict[str, tuple[Question, ...]]:
        return {each.file: each.questions for each in load_test_set(self.folder).images}


@pytest.fixture
def used(folder: Path) -> Used:
    return Used(folder)


def test_a_box_is_drawn_around_what_was_typed_and_saved_at_once(used: Used) -> None:
    used.say("the Search button")
    used.drag((20, 30), (50, 40), (60, 45))

    # Both corners are part of it.
    question = Question(description="the Search button", boxes=(Area(20, 30, 61, 46),))
    assert used.saved == {"a.png": (question,)}
    assert used.listed == ["the Search button: 1 box"]


def test_a_box_can_be_drawn_in_any_direction_and_past_the_edge(used: Used) -> None:
    used.say("the corner")
    used.drag((30, 20), (0, 0), (-15, -15))

    [question] = used.saved["a.png"]
    assert question.boxes == (Area(0, 0, 31, 21),)


def test_more_boxes_with_the_same_words_are_several_matches(used: Used) -> None:
    used.say("a Delete button")
    used.drag((10, 10), (20, 20))
    used.drag((10, 50), (20, 60))

    [question] = used.saved["a.png"]
    assert question.kind == "several"
    assert used.listed == ["a Delete button: 2 boxes"]


def test_something_can_be_marked_as_not_there(used: Used) -> None:
    used.say("the Upload button")
    used.press("Not in this image")

    [question] = used.saved["a.png"]
    assert question.kind == "missing"
    assert used.listed == ["the Upload button: not in this image"]


def test_boxes_are_not_lost_by_saying_it_is_not_there(used: Used) -> None:
    used.say("the Search button")
    used.drag((20, 30), (60, 45))
    used.press("Not in this image")

    assert "Remove it first" in used.control("message").text()
    assert used.saved["a.png"][0].kind == "one"


@pytest.mark.parametrize("way", ["box", "button"])
def test_it_asks_what_to_find_first(used: Used, way: str) -> None:
    used.say("  ")
    if way == "box":
        used.drag((20, 30), (60, 45))
    else:
        used.press("Not in this image")

    assert used.control("message").text() == "First say what to find"
    assert used.saved == {}


def test_a_click_draws_nothing(used: Used) -> None:
    used.say("the Search button")
    used.drag((20, 30), (20, 30))

    assert used.saved == {}


def test_a_marked_thing_can_be_chosen_and_removed(used: Used) -> None:
    for words, y in ("one", 10), ("two", 50):
        used.say(words)
        used.drag((10, y), (30, y + 10))

    used.control("Marked in this image").setCurrentRow(0)
    assert used.control("What to find").text() == "one"
    used.press("Remove")

    assert used.listed == ["two: 1 box"]
    assert [each.description for each in used.saved["a.png"]] == ["two"]
    assert not used.button("Remove").isEnabled()


def test_each_image_has_its_own_marks_and_they_are_there_next_time(used: Used) -> None:
    used.say("one")
    used.drag((10, 10), (30, 20))
    used.press("Next")
    assert used.listed == [] and used.control("which image").text() == "b.PNG, 2 of 2"
    assert not used.button("Next").isEnabled()
    used.say("two")
    used.press("Not in this image")

    again = Used(used.folder)

    assert again.listed == ["one: 1 box"]
    again.press("Next")
    assert again.listed == ["two: not in this image"]


def test_a_chosen_box_is_shown_on_the_image(used: Used) -> None:
    def coloured() -> bool:
        picture = used.canvas.grab().toImage()
        place = used.place(9, 15) * picture.devicePixelRatio()
        colours = {picture.pixelColor(place.x() + by, place.y()).name() for by in range(-4, 5)}
        return "#ff2d95" in colours

    used.say("one")
    used.drag((10, 10), (30, 20))
    assert coloured()

    used.say("another")
    assert not coloured()


def test_an_image_that_cannot_be_read_does_not_stop_the_rest(folder: Path) -> None:
    (folder / "a.png").write_text("broken")
    used = Used(folder)

    assert "Could not read the image" in used.control("message").text()
    assert not used.button("Not in this image").isEnabled()
    used.press("Next")
    assert used.button("Not in this image").isEnabled()


def test_what_could_not_be_saved_is_not_shown_as_saved(used: Used) -> None:
    (used.folder / ".gitignore").write_text("changed by someone\n")
    used.say("one")
    used.drag((10, 10), (30, 20))

    assert "Could not save" in used.control("message").text()
    assert used.listed == []


def test_a_folder_without_images_is_refused_and_left_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "work.txt").write_text("mine")

    assert main(["model", "mark", str(tmp_path)]) == 1

    assert "no images" in capsys.readouterr().err
    assert [each.name for each in tmp_path.iterdir()] == ["work.txt"]


def test_the_picker_and_screenshot_view_do_not_draw(folder: Path) -> None:
    display = ImageDisplay()
    drawn: list[Area] = []
    display.box_drawn.connect(drawn.append)
    display.resize(400, 300)
    display.show_image(Image.new("RGB", SIZE, "white"))
    display.show()
    [canvas] = [w for w in display.findChildren(QAbstractScrollArea)]
    middle = canvas.viewport().rect().center()
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=middle)
    QTest.mouseMove(canvas.viewport(), middle + QPoint(20, 20))
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=middle + QPoint(20, 20))

    assert drawn == []


def test_a_slip_of_the_mouse_is_not_a_box(used: Used) -> None:
    used.say("one")
    used.drag((20, 30), (22, 60))

    assert "too small" in used.control("message").text()
    assert used.saved == {}


def test_two_windows_do_not_undo_each_other(folder: Path) -> None:
    first, second = Used(folder), Used(folder)
    first.say("one")
    first.drag((10, 10), (30, 20))

    second.say("two")
    second.drag((10, 50), (30, 60))
    assert "changed somewhere else" in second.control("message").text()
    assert second.listed == ["one: 1 box"]

    second.drag((10, 50), (30, 60))
    assert [each.description for each in second.saved["a.png"]] == ["one", "two"]


def test_marks_follow_a_file_whose_capitals_changed(used: Used) -> None:
    used.say("one")
    used.drag((10, 10), (30, 20))
    (used.folder / "a.png").rename(used.folder / "A.png")

    again = Used(used.folder)
    assert again.listed == ["one: 1 box"]
    again.say("two")
    again.press("Not in this image")

    assert [each.description for each in again.saved["A.png"]] == ["one", "two"]


def test_marks_of_an_image_that_is_gone_can_be_removed(used: Used) -> None:
    used.say("one")
    used.drag((10, 10), (30, 20))
    (used.folder / "a.png").unlink()

    again = Used(used.folder)
    assert "Could not read the image" in again.control("message").text()
    again.control("Marked in this image").setCurrentRow(0)
    again.press("Remove")

    assert again.saved == {}
