"""The whole window, used from start to end as a person does, with every part the real one."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeVar

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListView,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QWidget,
)

from ghostcrawler import (
    Area,
    ClickAction,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    Point,
    TypeAction,
)
from ghostcrawler.action_file import read_actions
from ghostcrawler.cli import main
from ghostcrawler.gui.window import MainWindow

W = TypeVar("W", bound=QWidget)

PRIMARY, LEFT = Area(0, 0, 250, 200), Area(-230, -90, 0, 80)
TARGET = Point(-200, -60)
RED = (254, 1, 2)
"""Not quite, so that nothing else in the window has it."""
PASSWORD = "hunter2"


@pytest.fixture
def mouse() -> FakeMouseBackend:
    return FakeMouseBackend(monitors=[PRIMARY, LEFT])


@pytest.fixture
def screen() -> FakeScreen:
    """Two monitors, with a single red pixel on the one with negative coordinates."""
    desktop = Image.new("RGB", (480, 290), "teal")
    desktop.putpixel((TARGET.x - LEFT.left, TARGET.y - LEFT.top), RED)
    return FakeScreen(desktop, [PRIMARY, LEFT])


def find(where: QWidget, kind: type[W], name: str) -> W:
    """What can be seen there with that text or accessible name."""
    [found] = [
        each
        for each in where.findChildren(kind)
        if each.isVisible()
        and name
        in (
            each.accessibleName(),
            each.text().replace("&", "") if isinstance(each, QAbstractButton) else None,
        )
    ]
    return found


def press(where: QWidget, name: str) -> None:
    button = find(where, QPushButton, name)
    assert button.isEnabled(), f"{name} is disabled"
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def add(gui: MainWindow, kind: str) -> None:
    menu = find(gui, QPushButton, "Add").menu()
    [action] = [each for each in menu.actions() if each.text() == kind]
    action.trigger()


def column(gui: MainWindow, number: int) -> list[str]:
    tree = find(gui, QTreeWidget, "List of Actions")
    rows = [tree.topLevelItem(row) for row in range(tree.topLevelItemCount())]
    return [row.text(number) for row in rows if row]


def words(gui: MainWindow) -> str:
    return "\n".join(each.text() for each in gui.findChildren(QLabel) if each.isVisible())


def in_next_dialog(kind: type[W], use: Callable[[W], None]) -> QTimer:
    """Use the next dialog of that kind, which holds up whatever opens it until it is gone."""
    timer = QTimer(interval=5)

    def look() -> None:
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, kind) and dialog.isVisible():
            timer.stop()
            try:
                use(dialog)
            finally:
                if isinstance(dialog, QDialog) and dialog.isVisible():
                    dialog.reject()  # Or the test would wait for ever.

    timer.timeout.connect(look)
    timer.start()
    return timer


def choose_file(file: Path) -> Callable[[QFileDialog], None]:
    def choose(dialog: QFileDialog) -> None:
        for files in dialog.findChildren(QListView, "listView"):
            files.clearSelection()
        [name] = dialog.findChildren(QLineEdit, "fileNameEdit")
        name.setText(str(file))
        [buttons] = dialog.findChildren(QDialogButtonBox)
        buttons.buttons()[0].click()

    return choose


def pick_the_red_pixel(picker: QDialog) -> None:
    monitors = find(picker, QComboBox, "")
    while not monitors.currentText().startswith("2"):
        QTest.keyClick(monitors, Qt.Key.Key_Down)
    press(picker, "100%")
    QApplication.processEvents()
    picture = picker.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    content = bytes(picture.constBits())
    at = content.find(bytes(reversed(RED)))
    assert at >= 0 and at % 4 == 0
    where = QPoint(at % picture.bytesPerLine() // 4, at // picture.bytesPerLine())
    canvas = picker.childAt(where)
    assert canvas
    inside = canvas.mapFrom(picker, where)
    no_button, no_key = Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
    everywhere = canvas.mapToGlobal(inside)
    kind = QEvent.Type.MouseMove
    # Not with QTest, which moves a pointer that does not exist without a display.
    QApplication.sendEvent(
        canvas, QMouseEvent(kind, inside, everywhere, no_button, no_button, no_key)
    )
    assert f"Under the pointer: {TARGET}" in [e.text() for e in picker.findChildren(QLabel)]
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=inside)


def wait_until_it_ended(gui: MainWindow) -> None:
    for _ in range(500):
        if "Finished" in words(gui):
            return
        QTest.qWait(10)
    raise AssertionError(words(gui))


@pytest.fixture
def no_native_dialogs() -> Iterator[None]:
    native = Qt.ApplicationAttribute.AA_DontUseNativeDialogs
    before = QApplication.testAttribute(native)
    QApplication.setAttribute(native)
    yield
    QApplication.setAttribute(native, before)


def test_a_list_is_built_with_a_picked_point_saved_opened_and_run(
    gui: MainWindow,
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
    no_native_dialogs: None,
    tmp_path: Path,
) -> None:
    file = tmp_path / "log in.yaml"
    built = [ClickAction(x=TARGET.x, y=TARGET.y), TypeAction(text=PASSWORD)]
    gui.show()
    gui.activateWindow()

    add(gui, "Click")
    picking = in_next_dialog(QDialog, pick_the_red_pixel)
    press(gui, "Pick a point")
    add(gui, "Type")
    QTest.keyClicks(find(gui, QPlainTextEdit, "Text"), PASSWORD)
    lines = column(gui, 1)
    assert lines == [f"Click {TARGET}", "Type 7 characters"]
    assert mouse.calls == [] and not picking.isActive()

    saving = in_next_dialog(QFileDialog, choose_file(file))
    press(gui, "Save as...")
    assert not saving.isActive()
    assert read_actions(file.read_bytes()) == built
    assert "log in.yaml" in words(gui) and "stored as plain text" in words(gui)

    press(gui, "New")
    assert column(gui, 1) == []
    opening = in_next_dialog(QFileDialog, choose_file(file))
    press(gui, "Open...")
    assert not opening.isActive()
    assert column(gui, 1) == lines

    find(gui, QSpinBox, "Countdown").setValue(0)
    press(gui, "Run all")
    assert gui.isMinimized()
    wait_until_it_ended(gui)

    assert [result.startswith("Done") for result in column(gui, 2)] == [True, True]
    assert gui.isVisible() and not gui.isMinimized()
    assert PASSWORD not in words(gui) + "".join(column(gui, 1) + column(gui, 2))
    assert mouse.moves[-1] == TARGET and "".join(keyboard.typed) == PASSWORD

    # And the command does the same with the saved file.
    typed = FakeKeyboardBackend()
    clicked = FakeMouseBackend(monitors=[PRIMARY, LEFT])
    assert main(["run", str(file)], clicked, None, typed) == 0
    assert typed.typed == keyboard.typed and clicked.moves[-1] == TARGET
    presses = [call for call in mouse.calls if call[0] in ("press", "release")]
    assert presses == [("press", "left"), ("release", "left")]
    assert [call for call in clicked.calls if call[0] in ("press", "release")] == presses
