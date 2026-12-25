"""Opening an App from the GUI."""

import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QPushButton, QSpinBox, QTreeWidget, QWidget

from ghostcrawler import (
    Action,
    App,
    ClickAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    OpenAction,
    TypeAction,
)
from ghostcrawler.gui.action_form import ActionForm, new_action, summary
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.settings_view import SettingsView
from ghostcrawler.gui.shared import FakePointPicker, ListedAction, Shared
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.settings_file import save_setting

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
CLICK = ClickAction(x=30, y=40, duration_s=0)


@pytest.fixture
def notes() -> FakeWindow:
    return FakeWindow(NOTES, "Shopping list")


@pytest.fixture
def apps(notes: FakeWindow) -> FakeAppsBackend:
    return FakeAppsBackend([NOTES], [notes])


def run_all(gui: MainWindow, *actions: Action) -> list[str]:
    """The result shown for each Action once the run is over."""
    gui.show()
    [view] = gui.findChildren(ActionsView)
    [countdown] = view.findChildren(QSpinBox)
    countdown.setValue(0)
    view._actions.load(actions)
    [button] = [each for each in view.findChildren(QPushButton) if each.text() == "Run all"]
    button.click()
    deadline = time.perf_counter() + 5
    while not button.isEnabled():
        assert time.perf_counter() < deadline
        QTest.qWait(5)
    [tree] = view.findChildren(QTreeWidget)
    rows = [tree.topLevelItem(row) for row in range(tree.topLevelItemCount())]
    return [row.text(2) for row in rows if row]


def test_a_list_with_an_open_runs_in_the_new_window(
    gui: MainWindow,
    apps: FakeAppsBackend,
    notes: FakeWindow,
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
) -> None:
    results = run_all(gui, OpenAction(app="notes"), CLICK, TypeAction(text="milk"))

    assert all(result.startswith("Done") and result.endswith(" s") for result in results)
    assert len(apps.open) == 2 and apps.front is not notes
    assert ("press", "left") in mouse.calls
    assert "".join(keyboard.typed) == "milk"


def test_the_note_is_shown_beside_the_action(
    gui: MainWindow, apps: FakeAppsBackend, notes: FakeWindow
) -> None:
    apps.one_window = [NOTES]

    [result] = run_all(gui, OpenAction(app="Notes"))

    assert result.startswith("Done in ")
    assert result.endswith("No new window came, so the one that was already open is used")


def test_a_run_uses_the_saved_limit(gui: MainWindow, apps: FakeAppsBackend) -> None:
    save_setting("apps.open_timeout_s", "3")
    apps.opens_after = None

    [result] = run_all(gui, OpenAction(app="Notes"))

    assert result.startswith("Failed: No new window of Notes came within 3 seconds")


def test_the_form_fills_in_an_open_and_shows_the_saved_limit() -> None:
    save_setting("mouse.wait_before_s", "3")
    save_setting("apps.open_timeout_s", "45")
    form = ActionForm(FakePointPicker())
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    form.edit(new_action("open"))
    form.show()

    assert entry(form, "Timeout (s)").placeholderText() == "45"
    assert entry(form, "Wait before (s)").placeholderText() == "Not set"
    entry(form, "App").setText("Notes")
    entry(form, "Timeout (s)").setText("5")

    assert edits[-1].action == OpenAction(app="Notes", timeout_s=5)
    assert summary(edits[-1]) == "Open, app Notes, timeout 5 s"


def test_the_setting_is_in_the_settings_view(shared: Shared) -> None:
    save_setting("apps.open_timeout_s", "45")
    view = SettingsView(shared)

    names = {each.accessibleName(): each.text() for each in view.findChildren(QLineEdit)}

    assert names["apps.open_timeout_s"] == "45"


def entry(form: QWidget, name: str) -> QLineEdit:
    [found] = [each for each in form.findChildren(QLineEdit) if each.accessibleName() == name]
    return found
