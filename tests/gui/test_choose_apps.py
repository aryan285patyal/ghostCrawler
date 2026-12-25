"""Choosing an App, its profile, a size and a file in the form, as a person does."""

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import TypeVar

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListView,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QTreeWidget,
    QWidget,
)

from ghostcrawler import App, FakeAppsBackend, FakeWindow, OpenAction, Profile, SwitchAction
from ghostcrawler import WindowSize
from ghostcrawler.action_file import read_actions
from ghostcrawler.gui.action_form import summary
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.app_controls import SearchLine
from ghostcrawler.gui.shared import ListedAction
from ghostcrawler.gui.window import MainWindow

W = TypeVar("W", bound=QWidget)

BROWSER = App("Google Chrome", id="browser", location=r"C:\Tools\browser.exe")
NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
OTHER_NOTES = App("notes", id="other", location=r"D:\Old\notes.exe")
WORK, HOME = Profile("Work", id="Profile 1"), Profile("Home", id="Default")
SECRET = "hunter2"
ADDRESS = f"https://example.com/jobs?code={SECRET}"


class Apps(FakeAppsBackend):
    """A PC that lists its Apps at once, unless a test takes that away."""

    def __init__(self) -> None:
        super().__init__([NOTES, BROWSER], [FakeWindow(NOTES, "Shopping list")])
        self.browser_profiles = {BROWSER: [WORK, HOME]}
        self.may_answer = threading.Event()
        self.may_answer.set()
        self.times_asked = 0
        self.problem: OSError | None = None

    def has(self, *apps: App) -> None:
        self._apps = apps

    def apps(self) -> Sequence[App]:
        assert threading.current_thread() is not threading.main_thread()
        self.times_asked += 1
        assert self.may_answer.wait(10)
        if self.problem:
            raise self.problem
        return super().apps()

    def profiles(self, app: App) -> Sequence[Profile]:
        assert threading.current_thread() is not threading.main_thread()
        return super().profiles(app)


@pytest.fixture
def apps() -> Iterator[Apps]:
    apps = Apps()
    yield apps
    apps.may_answer.set()
    for thread in threading.enumerate():
        if thread.name in ("read the Apps", "check the Apps"):
            thread.join(5)


class Person:
    """Someone at the Actions View of the whole GUI."""

    def __init__(self, gui: MainWindow) -> None:
        self.gui = gui
        gui.show()
        gui.activateWindow()
        [self.view] = gui.findChildren(ActionsView)
        self.find(QSpinBox, "Countdown").setValue(0)

    def find(self, kind: type[W], name: str) -> W:
        """What can be seen with that accessible name or text."""
        [found] = [each for each in self.all_of(kind) if name in _names(each)]
        return found

    def all_of(self, kind: type[W]) -> list[W]:
        return [each for each in self.gui.findChildren(kind) if each.isVisible()]

    def sees(self, name: str) -> bool:
        return any(name in _names(each) for each in self.all_of(QWidget))

    def add(self, kind: str) -> None:
        menu = self.find(QPushButton, "Add").menu()
        [action] = [each for each in menu.actions() if each.text() == kind]
        action.trigger()

    def load(self, *actions: OpenAction | SwitchAction) -> None:
        self.view._actions.load(actions)

    def tab_to(self, name: str) -> QWidget:
        """Go on with the Tab key alone."""
        for _ in range(60):
            focused = self.gui.focusWidget()
            assert focused
            if name in _names(focused):
                return focused
            QTest.keyClick(focused, Qt.Key.Key_Tab)
        raise AssertionError(f"Tab never comes to {name}")

    def type(self, text: str) -> None:
        """With whatever list is open in front, as the keys go there first."""
        for character in text:
            QTest.keyClicks(self._keys_go_to, character)

    def press(self, key: Qt.Key) -> None:
        QTest.keyClick(self._keys_go_to, key)

    @property
    def _keys_go_to(self) -> QWidget:
        focused = QApplication.activePopupWidget() or self.gui.focusWidget()
        assert focused
        return focused

    @property
    def names_offered(self) -> list[str]:
        """In the list that is open, from the top."""
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QAbstractItemView):
            return []
        model = popup.model()
        return [str(model.index(row, 0).data()) for row in range(model.rowCount())]

    def column(self, number: int) -> list[str]:
        tree = self.find(QTreeWidget, "List of Actions")
        rows = [tree.topLevelItem(row) for row in range(tree.topLevelItemCount())]
        return [row.text(number) for row in rows if row]

    @property
    def words(self) -> str:
        return "\n".join(each.text() for each in self.all_of(QLabel))

    @property
    def item(self) -> ListedAction:
        [item] = self.view._actions.items
        return item


def _names(widget: QWidget) -> list[str]:
    names = [widget.accessibleName()]
    if isinstance(widget, QPushButton):
        names.append(widget.text().replace("&", ""))
    return names


@pytest.fixture
def person(gui: MainWindow) -> Person:
    return Person(gui)


def wait_for(happened: Callable[[], object]) -> None:
    deadline = time.perf_counter() + 5
    while not happened():
        assert time.perf_counter() < deadline, "It never happened"
        QTest.qWait(1)


@pytest.fixture
def next_file(tmp_path: Path) -> Iterator[Callable[[Path | None], None]]:
    """Says which file the user chooses in the next dialog for one, or cancels if None."""
    native = Qt.ApplicationAttribute.AA_DontUseNativeDialogs
    before = QApplication.testAttribute(native)
    QApplication.setAttribute(native)
    timers: list[QTimer] = []

    def choose(file: Path | None) -> None:
        timer = QTimer(interval=5)

        def look() -> None:
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, QFileDialog) or not dialog.isVisible():
                return
            timer.stop()
            if file is None:
                dialog.reject()
                return
            for files in dialog.findChildren(QListView, "listView"):
                files.clearSelection()
            [name] = dialog.findChildren(QLineEdit, "fileNameEdit")
            name.setText(str(file))
            [buttons] = dialog.findChildren(QDialogButtonBox)
            buttons.buttons()[0].click()

        timer.timeout.connect(look)
        timer.start()
        timers.append(timer)

    yield choose
    for timer in timers:
        timer.stop()
    QApplication.setAttribute(native, before)


def test_an_open_is_built_with_the_keyboard_alone_saved_opened_again_and_run(
    person: Person,
    apps: Apps,
    next_file: Callable[[Path | None], None],
    tmp_path: Path,
) -> None:
    file = tmp_path / "jobs.yaml"
    person.add("Open")
    wait_for(lambda: "There is no" not in person.words and apps.times_asked)
    person.tab_to("App")
    person.type("chr")
    wait_for(lambda: person.names_offered == ["Google Chrome"])
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Return)
    wait_for(lambda: person.sees("Profile"))
    person.tab_to("Profile")
    person.press(Qt.Key.Key_Down)
    wait_for(lambda: person.names_offered == ["Home", "Work"])
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Return)
    person.tab_to("With")
    person.type(ADDRESS)
    person.tab_to("Size")
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Down)
    person.tab_to("Width")
    person.type("1280")
    person.tab_to("Height")
    person.type("800")

    size = WindowSize(width=1280, height=800)
    built = OpenAction(app="Google Chrome", profile="Work", with_=ADDRESS, size=size)
    assert person.item.action == built
    line = "Open, app Google Chrome, profile Work, with https://example.com, size 1280x800"
    assert person.column(1) == [line]

    next_file(file)
    person.tab_to("Save as...")
    person.press(Qt.Key.Key_Space)
    assert read_actions(file.read_bytes()) == [built]
    person.load()
    next_file(file)
    person.tab_to("Open...")
    person.press(Qt.Key.Key_Space)
    assert person.item.action == built and person.column(1) == [line]
    assert person.find(QComboBox, "Size").currentText() == "width and height"
    assert person.find(QLineEdit, "Width").text() == "1280"

    person.tab_to("Run all")
    person.press(Qt.Key.Key_Space)
    wait_for(lambda: "Finished" in person.words)

    assert person.column(2)[0].startswith("Done")
    assert apps.opened_with == [(BROWSER, WORK, ADDRESS)]
    assert SECRET not in person.words + "".join(person.column(1) + person.column(2))


def test_typing_narrows_a_list_of_250_apps(person: Person, apps: Apps) -> None:
    many = [App(f"Tool {n}", id=str(n), location=rf"C:\Tools\{n}.exe") for n in range(249)]
    apps.has(*many, NOTES)
    person.add("Open")
    person.tab_to("App")

    person.press(Qt.Key.Key_Down)
    wait_for(lambda: len(person.names_offered) == 250)
    assert person.names_offered[0] == "Notes"  # In alphabetical order.
    person.type("oo")
    assert len(person.names_offered) == 249
    person.type("L 24")
    assert person.names_offered == ["Tool 24", *(f"Tool 24{n}" for n in range(9))]
    person.type("7")
    assert person.names_offered == ["Tool 247"]
    person.press(Qt.Key.Key_Backspace)
    assert len(person.names_offered) == 10
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Down)
    assert person.item.fields["app"] == "ooL 24"  # Not yet chosen.
    person.press(Qt.Key.Key_Return)

    assert person.item.action == OpenAction(app="Tool 240")
    assert person.names_offered == []


def test_the_list_can_be_opened_with_the_mouse_and_shows_all_with_the_chosen_one(
    person: Person, apps: Apps
) -> None:
    person.load(SwitchAction(app="Notes"))
    wait_for(lambda: apps.times_asked)
    QTest.qWait(50)

    QTest.mouseClick(person.find(QToolButton, "List for App"), Qt.MouseButton.LeftButton)

    assert person.names_offered == ["Google Chrome", "Notes"]
    popup = QApplication.activePopupWidget()
    assert isinstance(popup, QAbstractItemView) and popup.currentIndex().data() == "Notes"
    QTest.mouseClick(
        popup.viewport(),
        Qt.MouseButton.LeftButton,
        pos=popup.visualRect(popup.model().index(0, 0)).center(),
    )
    assert person.item.action == SwitchAction(app="Google Chrome")


def test_apps_with_one_name_are_told_apart_by_their_location(person: Person, apps: Apps) -> None:
    apps.has(NOTES, OTHER_NOTES)
    person.load(SwitchAction(app="Notes"))

    wait_for(lambda: 'Several Apps are called "Notes"' in person.words)
    line = person.find(SearchLine, "App")
    assert "Several Apps" in line.accessibleDescription()
    line.setFocus()
    person.press(Qt.Key.Key_Down)
    shown = [r"Notes (C:\Tools\notes.exe)", r"notes (D:\Old\notes.exe)"]
    assert person.names_offered == shown
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Down)
    person.press(Qt.Key.Key_Return)

    assert person.item.action == SwitchAction(app=r"D:\Old\notes.exe")
    assert "Several Apps" not in person.words


def test_a_file_with_an_app_that_is_not_on_this_pc_opens_and_shows_the_mistake(
    person: Person, apps: Apps, next_file: Callable[[Path | None], None], tmp_path: Path
) -> None:
    file = tmp_path / "other pc.yaml"
    text = "actions:\n  - {type: switch, app: Notes}\n  - {type: open, app: Notse, profile: Work}\n"
    file.write_text(text, encoding="utf-8")
    next_file(file)
    person.find(QPushButton, "Open...").click()

    wait_for(lambda: person.column(2)[1])

    assert person.column(2) == ["", 'app: There is no App called "Notse". Similar names: Notes']
    assert "There is no App" not in person.words
    tree = person.find(QTreeWidget, "List of Actions")
    tree.setCurrentIndex(tree.model().index(1, 0))
    assert 'There is no App called "Notse". Similar names:\nNotes' in person.words
    assert "There is no App" in person.find(SearchLine, "App").accessibleDescription()
    assert person.find(SearchLine, "Profile").text() == "Work"
    # It is only a mistake here, so it can still be saved for the other PC.
    assert not person.view.has_unsaved_changes and person.view._actions.actions
    person.find(SearchLine, "App").setText("Notes")
    wait_for(lambda: "has no profiles to choose from" in person.words)


def test_the_profile_shows_only_for_a_browser_and_never_goes_away_filled_in(
    person: Person, apps: Apps
) -> None:
    person.add("Open")
    app = person.find(SearchLine, "App")
    assert not person.sees("Profile")
    app.setText("Notes")
    wait_for(lambda: apps.times_asked)
    QTest.qWait(50)
    assert not person.sees("Profile")

    app.setText("google chrome")
    wait_for(lambda: person.sees("Profile"))
    person.find(SearchLine, "Profile").setText("Work")
    assert person.item.action == OpenAction(app="google chrome", profile="Work")
    app.setText("Notes")

    assert person.find(SearchLine, "Profile").text() == "Work"
    assert person.item.action == OpenAction(app="Notes", profile="Work")
    wait_for(lambda: "Notes has no profiles to choose from" in person.words)
    app.setFocus()
    person.find(SearchLine, "Profile").clear()
    assert not person.sees("Profile")
    assert person.item.action == OpenAction(app="Notes")


def test_an_unknown_profile_is_marked(person: Person, apps: Apps) -> None:
    person.load(OpenAction(app="Google Chrome", profile="Wrok"))

    wait_for(lambda: 'has no profile called "Wrok"' in person.words)
    marked = 'profile: Google Chrome has no profile called "Wrok". It has: Home, Work'
    assert person.column(2) == [marked]


def test_a_browser_that_is_not_on_this_pc_can_be_given_a_profile(person: Person) -> None:
    person.add("Open")

    person.find(SearchLine, "App").setText("Microsoft Edge")

    assert person.sees("Profile")


def test_the_form_can_be_used_while_windows_lists_its_apps(person: Person, apps: Apps) -> None:
    apps.may_answer.clear()
    person.add("Open")
    app = person.find(SearchLine, "App")
    assert "Reading" in app.placeholderText()

    person.tab_to("App")
    person.type("note")
    assert person.item.action == OpenAction(app="note") and person.names_offered == []
    apps.may_answer.set()

    wait_for(lambda: person.names_offered == ["Notes"])  # By itself, as the user waits for it.
    assert person.item.action == OpenAction(app="note")
    assert 'There is no App called "note"' in person.words
    assert "Reading" not in app.placeholderText()


def test_one_tab_leaves_the_field_while_its_list_is_open(person: Person, apps: Apps) -> None:
    person.add("Open")
    person.tab_to("App")
    person.type("note")
    wait_for(lambda: person.names_offered == ["Notes"])

    person.press(Qt.Key.Key_Tab)

    assert person.names_offered == [] and person.gui.focusWidget() is not person.find(
        SearchLine, "App"
    )
    assert person.item.action == OpenAction(app="note")


def test_tab_enters_the_name_that_the_arrow_keys_chose(person: Person, apps: Apps) -> None:
    person.add("Open")
    person.tab_to("App")
    person.type("not")
    wait_for(lambda: person.names_offered == ["Notes"])
    person.press(Qt.Key.Key_Down)

    person.press(Qt.Key.Key_Tab)

    assert person.names_offered == [] and person.item.action == OpenAction(app="Notes")
    assert person.gui.focusWidget() is not person.find(SearchLine, "App")


@pytest.mark.parametrize("known_first", [True, False])
@pytest.mark.parametrize(
    ("name", "offered"),
    [
        ("Nots", ["Google Chrome", "Notes"]),
        ("google chrome", ["Google Chrome", "Notes"]),
        ("not", ["Notes"]),
    ],
)
def test_down_always_opens_a_list(
    person: Person, apps: Apps, name: str, offered: list[str], known_first: bool
) -> None:
    apps.may_answer.clear()
    person.load(SwitchAction(app=name))
    person.find(SearchLine, "App").setFocus()
    if known_first:
        apps.may_answer.set()
        wait_for(lambda: "Reading" not in person.find(SearchLine, "App").placeholderText())

    person.press(Qt.Key.Key_Down)
    apps.may_answer.set()

    wait_for(lambda: person.names_offered == offered)


def test_a_run_that_is_refused_leaves_the_other_mistakes_marked(
    person: Person, apps: Apps
) -> None:
    person.load(SwitchAction(app="Bad"), SwitchAction(app="Worse"), SwitchAction(app="Notes"))
    person.find(QPushButton, "Run all").click()
    wait_for(lambda: person.column(2)[0].startswith("Failed"))

    wait_for(lambda: 'no App called "Worse"' in person.column(2)[1])
    assert person.column(2)[2] == "Not reached"


def test_a_list_that_comes_late_does_not_open_over_another_field(
    person: Person, apps: Apps
) -> None:
    apps.may_answer.clear()
    person.add("Open")
    person.tab_to("App")
    person.type("note")
    person.tab_to("Size")
    apps.may_answer.set()

    wait_for(lambda: "There is no App" in person.words)
    assert person.names_offered == []


def test_apps_that_cannot_be_listed_are_explained_and_asked_for_again(
    person: Person, apps: Apps
) -> None:
    apps.problem = OSError("Windows is busy")
    person.load(SwitchAction(app="Notse"))
    wait_for(lambda: "could not be listed: Windows is busy" in person.words)
    assert person.column(2) == [""]

    apps.problem = None
    person.find(SearchLine, "App").setFocus()
    person.press(Qt.Key.Key_Down)

    wait_for(lambda: "There is no App" in person.words)
    assert "Windows is busy" not in person.words


def test_apps_are_not_listed_until_an_action_needs_them(person: Person, apps: Apps) -> None:
    person.add("Click")
    QTest.qWait(50)
    assert apps.times_asked == 0
    person.add("Open")
    person.add("Switch")
    wait_for(lambda: apps.times_asked)
    QTest.qWait(50)
    assert apps.times_asked == 1


def test_a_size_is_chosen_and_a_wrong_one_is_explained(person: Person) -> None:
    person.load(SwitchAction(app="Notes"))
    size = person.find(QComboBox, "Size")
    assert size.currentText() == "as it is" and not person.sees("Width")

    QTest.keyClick(size, Qt.Key.Key_Down)
    assert person.item.action == SwitchAction(app="Notes", size="maximised")
    QTest.keyClick(size, Qt.Key.Key_Down)
    assert person.item.action is None and "must be maximised, or a width" in person.words
    assert person.column(1) == ["Switch, app Notes, size ?x?"]
    person.find(QLineEdit, "Width").setText("1280")
    person.find(QLineEdit, "Height").setText("tall")
    assert person.item.action is None
    assert "must be maximised" in person.find(QLineEdit, "Height").accessibleDescription()
    person.find(QLineEdit, "Height").setText("800")
    given = SwitchAction(app="Notes", size=WindowSize(width=1280, height=800))
    assert person.item.action == given
    QTest.keyClick(size, Qt.Key.Key_Up)
    QTest.keyClick(size, Qt.Key.Key_Down)
    assert person.item.action == given  # The numbers were kept.
    QTest.keyClick(size, Qt.Key.Key_Home)
    assert person.item.action == SwitchAction(app="Notes")
    assert not person.sees("Width")


def test_a_file_to_open_is_chosen_with_a_dialog(
    person: Person, next_file: Callable[[Path | None], None], tmp_path: Path
) -> None:
    file = tmp_path / "my list.txt"
    file.write_text("milk", encoding="utf-8")
    person.load(OpenAction(app="Notes"))
    choose = person.find(QPushButton, "Choose a file...")

    next_file(None)
    choose.click()
    assert person.item.action == OpenAction(app="Notes")
    next_file(file)
    choose.click()

    assert person.item.action == OpenAction(app="Notes", with_=str(file))
    assert person.find(QPlainTextEdit, "With").toPlainText() == str(file)
    assert summary(person.item) == "Open, app Notes, with my list.txt"


@pytest.fixture(params=["light", "dark"])
def colours(request: pytest.FixtureRequest) -> Iterator[tuple[QColor, QColor]]:
    """The colours of what is written on and of what is written there."""
    paper, ink = QColor("#fafafa"), QColor("#101010")
    if request.param == "dark":
        paper, ink = ink, paper
    before = QApplication.palette()
    palette = QPalette(paper, paper)
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText):
        palette.setColor(role, ink)
    palette.setColor(QPalette.ColorRole.Base, paper)
    palette.setColor(QPalette.ColorRole.ButtonText, ink)
    QApplication.setPalette(palette)
    yield paper, ink
    QApplication.setPalette(before)


def test_everything_can_be_read_in_light_and_dark_mode(
    colours: tuple[QColor, QColor], person: Person, apps: Apps
) -> None:
    size = WindowSize(width=1280, height=800)
    person.load(OpenAction(app="Google Chrome", profile="Wrok", size=size))
    wait_for(lambda: "Wrok" in person.words)
    person.find(SearchLine, "App").setFocus()
    person.press(Qt.Key.Key_Down)
    popup = QApplication.activePopupWidget()
    assert popup

    for each in (
        popup,
        person.find(SearchLine, "App"),
        person.find(SearchLine, "Profile"),
        person.find(QToolButton, "List for App"),
        person.find(QComboBox, "Size"),
        person.find(QLineEdit, "Width"),
        person.find(QPushButton, "Choose a file..."),
    ):
        shades = _shades(each)
        paper, ink = (colour.lightness() for colour in colours)
        middle = sorted(shades)[len(shades) // 2]
        assert abs(middle - paper) < 60, f"{each} is not on the right background"
        written = [shade for shade in shades if (shade > middle) == (ink > paper)]
        assert max(abs(shade - middle) for shade in written) > 100, f"{each} cannot be read"


def _shades(widget: QWidget) -> list[int]:
    picture = widget.grab().toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    return [
        QColor(picture.pixel(x, y)).lightness()
        for x in range(picture.width())
        for y in range(picture.height())
    ]
