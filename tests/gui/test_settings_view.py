import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel
from PySide6.QtCore import QEvent, QEventLoop, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QListWidget, QPushButton, QWidget

from ghostcrawler import MouseSettings, Point, settings_file
from ghostcrawler.cli import main
from ghostcrawler.gui.settings_view import SettingsView
from ghostcrawler.gui.shared import Shared
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.preview import Line, sample_paths

PressInDialog = Callable[[str], list[str]]


@pytest.fixture
def file(config_folder: Path) -> Path:
    return config_folder / "ghostcrawler" / "settings.toml"


@pytest.fixture
def view(shared: Shared) -> SettingsView:
    view = SettingsView(shared)
    view.resize(860, 700)
    view.show()
    return view


def control(view: SettingsView, name: str) -> QLineEdit | QComboBox:
    [found] = [
        each
        for kind in (QLineEdit, QComboBox)
        for each in view.findChildren(kind)
        if each.accessibleName() == name
    ]
    assert isinstance(found, QLineEdit | QComboBox)
    return found


def value(view: SettingsView, name: str) -> str:
    found = control(view, name)
    return found.text() if isinstance(found, QLineEdit) else found.currentText()


def enter(view: SettingsView, name: str, new: str) -> None:
    found = control(view, name)
    if isinstance(found, QLineEdit):
        found.selectAll()
        QTest.keyClicks(found, new) if new else QTest.keyClick(found, Qt.Key.Key_Delete)
    else:
        assert found.findText(new) >= 0
        found.setCurrentText(new)


def press(view: SettingsView, text: str) -> None:
    [button] = [b for b in view.findChildren(QPushButton) if b.text().replace("&", "") == text]
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def texts(view: SettingsView) -> list[str]:
    """Everything the labels say that can be seen."""
    return [label.text() for label in view.findChildren(QLabel) if label.isVisible()]


def beside(view: SettingsView, name: str) -> list[str]:
    """What is said on the same line as a setting, or right below it."""
    top = control(view, name).mapTo(view, control(view, name).rect().topLeft()).y()
    labels = [label for label in view.findChildren(QLabel) if label.isVisible() and label.text()]
    others = [
        each.mapTo(view, each.rect().topLeft()).y()
        for kind in (QLineEdit, QComboBox)
        for each in view.findChildren(kind)
    ]
    end = min((y for y in others if y > top), default=10_000)
    return [
        label.text()
        for label in labels
        if top <= label.mapTo(view, label.rect().center()).y() < end
    ]


def shown_by_command(capsys: pytest.CaptureFixture[str]) -> dict[str, tuple[str, str]]:
    capsys.readouterr()
    assert main(["settings", "show"]) == 0
    lines = [line.split() for line in capsys.readouterr().out.splitlines()[1:]]
    return {name: (shown, state) for name, shown, state in lines}


def test_every_setting_is_shown_as_the_command_shows_it(
    shared: Shared, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["settings", "set", "mouse.wait_after_s", "0.00001"])
    main(["settings", "set", "mouse.figure", "circle"])
    main(["settings", "set", "keyboard.words_per_minute", "61.5"])
    view = SettingsView(shared)
    view.resize(860, 1500)
    view.show()

    expected = shown_by_command(capsys)
    assert len(expected) > 10
    for name, (shown, state) in expected.items():
        assert value(view, name) == shown
        assert state in beside(view, name)
    assert not view.has_unsaved_changes


def test_a_setting_added_to_a_model_appears(
    shared: Shared, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class MoreMouse(MouseSettings):
        steadiness: int = 3

    class ScreenSettings(BaseModel):
        dimmed: bool = False
        shade: Literal["dark", "light"] = "dark"

    class MoreSettings(settings_file.SettingsFile):
        mouse: MoreMouse = MoreMouse()
        screen: ScreenSettings = ScreenSettings()

    monkeypatch.setattr(settings_file, "SettingsFile", MoreSettings)
    view = SettingsView(shared)
    view.show()

    assert value(view, "mouse.steadiness") == "3"
    enter(view, "mouse.duration_s", "2")
    enter(view, "screen.dimmed", "True")
    enter(view, "screen.shade", "light")
    press(view, "Save")
    shown = shown_by_command(capsys)
    assert shown["screen.dimmed"] == ("True", "saved")
    assert shown["screen.shade"] == ("light", "saved")


def test_save_keeps_all_changes_and_marks_nothing_else_as_saved(
    view: SettingsView, capsys: pytest.CaptureFixture[str]
) -> None:
    enter(view, "mouse.duration_s", "0.80")
    enter(view, "mouse.speed", "constant")
    enter(view, "keyboard.words_per_minute", "60")
    assert view.has_unsaved_changes
    assert "not saved yet" in beside(view, "mouse.duration_s")

    press(view, "Save")

    shown = shown_by_command(capsys)
    assert {name: shown for name, (shown, state) in shown.items() if state == "saved"} == {
        "mouse.duration_s": "0.8",
        "mouse.speed": "constant",
        "keyboard.words_per_minute": "60",
    }
    assert not view.has_unsaved_changes
    assert value(view, "mouse.duration_s") == "0.8"
    assert "saved" in beside(view, "mouse.duration_s")


@pytest.mark.parametrize("again", ["0.5", "0.50", ".5"])
def test_a_change_that_is_undone_is_no_change(view: SettingsView, again: str) -> None:
    enter(view, "mouse.duration_s", "2")
    enter(view, "mouse.duration_s", again)

    assert not view.has_unsaved_changes
    assert "default" in beside(view, "mouse.duration_s")


@pytest.mark.parametrize(
    ("name", "new", "problem"),
    [
        ("mouse.duration_s", "-1", "greater than or equal to 0"),
        ("mouse.duration_s", "", "valid number"),
        ("mouse.sample_rate_hz", "fast", "valid number"),
    ],
)
def test_an_invalid_value_is_explained_beside_it_and_nothing_is_saved(
    view: SettingsView, file: Path, name: str, new: str, problem: str
) -> None:
    enter(view, "mouse.speed", "constant")
    enter(view, name, new)

    press(view, "Save")

    [explained] = [text for text in texts(view) if problem in text]
    assert explained in beside(view, name)
    assert not file.exists()
    assert view.has_unsaved_changes
    assert value(view, "mouse.speed") == "constant"

    enter(view, name, "7")
    assert not [text for text in texts(view) if problem in text]
    press(view, "Save")
    assert file.exists()


def test_a_save_that_fails_is_explained_and_loses_nothing(view: SettingsView, file: Path) -> None:
    file.parent.write_text("a file where the folder should be")
    enter(view, "mouse.duration_s", "2")

    press(view, "Save")

    assert [text for text in texts(view) if "Could not save the settings" in text]
    assert view.has_unsaved_changes and value(view, "mouse.duration_s") == "2"

    file.parent.unlink()
    press(view, "Save")
    assert not [text for text in texts(view) if "Could not save the settings" in text]


def test_coming_back_reads_the_settings_again_but_keeps_changes(
    view: SettingsView, capsys: pytest.CaptureFixture[str]
) -> None:
    enter(view, "mouse.duration_s", "2")
    view.hide()
    for name, new in [("mouse.duration_s", "3"), ("mouse.curve_std", "0.5"), ("mouse.speed", "constant")]:
        main(["settings", "set", name, new])

    view.show()

    assert value(view, "mouse.curve_std") == "0.5"
    assert value(view, "mouse.speed") == "constant"
    assert value(view, "mouse.duration_s") == "2" and view.has_unsaved_changes

    # Changed meanwhile, without the View having had a chance to notice.
    main(["settings", "set", "keyboard.wait_after_s", "1"])
    press(view, "Save")
    shown = shown_by_command(capsys)
    assert shown["mouse.duration_s"] == ("2", "saved")
    assert shown["keyboard.wait_after_s"] == ("1", "saved")
    assert value(view, "keyboard.wait_after_s") == "1"


def test_reset_asks_first_and_covers_every_section(
    view: SettingsView, press_in_dialog: PressInDialog, capsys: pytest.CaptureFixture[str]
) -> None:
    enter(view, "mouse.duration_s", "2")
    enter(view, "keyboard.words_per_minute", "60")
    press(view, "Save")
    enter(view, "mouse.curve_std", "0.5")

    asked = press_in_dialog("Cancel")
    press(view, "Reset every setting...")
    assert "every section" in asked[0] and "mouse" in asked[0] and "keyboard" in asked[0]
    assert "not saved" in asked[0]
    assert shown_by_command(capsys)["mouse.duration_s"] == ("2", "saved")
    assert value(view, "mouse.curve_std") == "0.5"

    press_in_dialog("Reset")
    press(view, "Reset every setting...")
    assert {state for _, state in shown_by_command(capsys).values()} == {"default"}
    assert value(view, "mouse.duration_s") == "0.5"
    assert value(view, "keyboard.words_per_minute") == "80"
    assert not view.has_unsaved_changes


def test_a_damaged_file_is_explained_and_can_be_reset(
    shared: Shared, file: Path, press_in_dialog: PressInDialog
) -> None:
    file.parent.mkdir()
    file.write_text("[mouse]\nduration_s = -1", encoding="utf-8")
    view = SettingsView(shared)
    view.show()

    [explained] = [text for text in texts(view) if str(file) in text]
    assert "greater than or equal to 0" in explained and "Reset every setting" in explained
    assert not control(view, "mouse.duration_s").isEnabled()

    press_in_dialog("Reset")
    press(view, "Reset every setting...")

    assert not [text for text in texts(view) if str(file) in text]
    assert not file.exists()
    enter(view, "mouse.duration_s", "2")
    press(view, "Save")
    assert file.exists()


def test_a_file_damaged_meanwhile_does_not_lose_changes(view: SettingsView, file: Path) -> None:
    enter(view, "mouse.duration_s", "2")
    view.hide()
    file.parent.mkdir()
    file.write_text("[mouse", encoding="utf-8")
    view.show()
    assert [text for text in texts(view) if str(file) in text]
    assert view.has_unsaved_changes

    view.hide()
    file.write_text("", encoding="utf-8")
    view.show()

    assert not [text for text in texts(view) if str(file) in text]
    assert value(view, "mouse.duration_s") == "2" and view.has_unsaved_changes


def test_a_file_damaged_before_a_save_is_explained_with_the_reset(
    view: SettingsView, file: Path
) -> None:
    enter(view, "mouse.duration_s", "2")
    file.parent.mkdir()
    file.write_text("[mouse", encoding="utf-8")

    press(view, "Save")

    [explained] = [text for text in texts(view) if str(file) in text]
    assert "Reset every setting" in explained
    assert not control(view, "mouse.duration_s").isEnabled()
    assert view.has_unsaved_changes
    assert file.read_text(encoding="utf-8") == "[mouse"


def test_the_window_asks_before_losing_changes(
    gui: MainWindow, press_in_dialog: PressInDialog
) -> None:
    gui.show()
    [sidebar] = gui.findChildren(QListWidget, "sidebar")
    sidebar.setCurrentRow(1)
    [view] = gui.findChildren(SettingsView)
    enter(view, "mouse.duration_s", "2")

    asked = press_in_dialog("Cancel")
    event = QCloseEvent()
    QApplication.sendEvent(gui, event)

    assert "Settings" in asked[0] and not event.isAccepted()


def let_pass(ms: int) -> None:
    """Like QTest.qWait, which would hold up Python's other threads meanwhile."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_for(done: Callable[[], bool]) -> bool:
    for _ in range(500):
        if done():
            return True
        let_pass(10)
    return False


def picture(view: SettingsView) -> QImage:
    [found] = [each for each in view.findChildren(QWidget) if each.accessibleName() == "Sample paths"]
    return found.grab().toImage()


def changes_from(view: SettingsView, old: QImage) -> bool:
    return wait_for(lambda: picture(view) != old)


def first_picture(view: SettingsView) -> QImage:
    blank = picture(view)
    blank.fill(blank.pixelColor(0, 0))
    assert changes_from(view, blank)
    return picture(view)


@pytest.mark.parametrize(
    ("name", "new", "old"),
    [
        ("curve_std", "0.3", "0.03"),
        ("jitter_std_px", "9", "2"),
        ("jitter_spacing_px", "10", "40"),
        ("speed", "constant", "natural"),
        ("figure", "circle", "none"),
    ],
)
def test_the_picture_follows_changes_and_keeps_the_same_random_paths(
    view: SettingsView, file: Path, name: str, new: str, old: str
) -> None:
    before = first_picture(view)

    enter(view, f"mouse.{name}", new)
    assert changes_from(view, before)

    enter(view, f"mouse.{name}", old)
    assert wait_for(lambda: picture(view) == before)
    assert not file.exists()


def test_the_picture_follows_the_size_of_a_figure(view: SettingsView) -> None:
    before = first_picture(view)
    enter(view, "mouse.figure", "triangle")
    assert changes_from(view, before)
    small = picture(view)

    enter(view, "mouse.figure_size_px", "40")

    assert changes_from(view, small)


def test_the_picture_waits_while_a_mouse_setting_has_a_mistake(view: SettingsView) -> None:
    before = first_picture(view)

    enter(view, "mouse.curve_std", "")
    let_pass(100)
    assert picture(view) == before
    assert [text for text in texts(view) if "mistake" in text]

    enter(view, "mouse.curve_std", "0.3")
    assert changes_from(view, before)
    assert not [text for text in texts(view) if "mistake" in text]


def test_a_mistake_in_another_section_does_not_hold_up_the_picture(view: SettingsView) -> None:
    before = first_picture(view)

    enter(view, "keyboard.words_per_minute", "fast")
    enter(view, "mouse.curve_std", "0.3")

    assert changes_from(view, before)


def test_the_view_stays_responsive_while_the_picture_is_drawn(
    view: SettingsView, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = first_picture(view)
    may_finish, drawn = threading.Event(), list[float]()

    def slow(start: Point, target: Point, settings: MouseSettings, seed: int | None) -> list[Line]:
        assert may_finish.wait(10)
        drawn.append(settings.curve_std)
        return sample_paths(start, target, settings, seed)

    monkeypatch.setattr("ghostcrawler.gui.settings_view.sample_paths", slow)
    try:
        for new in ("0.1", "0.2", "0.3"):
            enter(view, "mouse.curve_std", new)
            let_pass(50)  # Goes on although the picture is not finished.
        assert view.has_unsaved_changes and picture(view) == before
    finally:
        may_finish.set()

    assert wait_for(lambda: 0.3 in drawn)
    assert changes_from(view, before)
    assert len(drawn) <= 2  # Those in between were never needed.


def test_closing_while_the_picture_is_drawn_does_no_harm(
    view: SettingsView, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_picture(view)
    began, may_finish = threading.Event(), threading.Event()

    def slow(*_: object) -> list[Line]:
        began.set()
        assert may_finish.wait(10)
        return [[(step, 0) for step in range(21)]]

    monkeypatch.setattr("ghostcrawler.gui.settings_view.sample_paths", slow)
    enter(view, "mouse.curve_std", "0.3")
    assert wait_for(began.is_set)

    view.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    may_finish.set()
    let_pass(50)
