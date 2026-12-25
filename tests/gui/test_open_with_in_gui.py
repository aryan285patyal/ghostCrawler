"""An Open with a profile and something to open, in the GUI."""

import time
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTreeWidget,
)

from ghostcrawler import App, FakeAppsBackend, FakeWindow, OpenAction, Profile
from ghostcrawler.gui.action_files import _has_text_to_type
from ghostcrawler.gui.action_form import ActionForm, new_action, summary
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.shared import FakePointPicker, ListedAction
from ghostcrawler.gui.window import MainWindow

BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
WORK = Profile("Work", id="Profile 1")
SECRET = "SECRET"
ADDRESS = f"https://me:{SECRET}@example.com/{SECRET}?code={SECRET}"


@pytest.fixture
def apps() -> FakeAppsBackend:
    apps = FakeAppsBackend([BROWSER], [FakeWindow(BROWSER, "Example page")])
    apps.browser_profiles = {BROWSER: [WORK]}
    return apps


def run_all(gui: MainWindow, action: OpenAction) -> str:
    """Everything that the view shows once the run is over, but for the form."""
    gui.show()
    [view] = gui.findChildren(ActionsView)
    [countdown] = view.findChildren(QSpinBox)
    countdown.setValue(0)
    view._actions.load([action])
    [button] = [each for each in view.findChildren(QPushButton) if each.text() == "Run all"]
    button.click()
    deadline = time.perf_counter() + 5
    while not button.isEnabled():
        assert time.perf_counter() < deadline
        QTest.qWait(5)
    [tree] = view.findChildren(QTreeWidget)
    row = tree.topLevelItem(0)
    assert row
    cells = [text for at in range(3) for text in (row.text(at), row.toolTip(at))]
    return "\n".join([*cells, *(label.text() for label in view.findChildren(QLabel))])


def test_a_run_gives_the_app_both_and_shows_only_the_site(
    gui: MainWindow, apps: FakeAppsBackend
) -> None:
    shown = run_all(gui, OpenAction(app="Browser", profile="work", with_=ADDRESS))

    assert "with https://example.com" in shown and "Done" in shown
    assert SECRET not in shown
    assert apps.opened_with == [(BROWSER, WORK, ADDRESS)]


def test_a_failure_does_not_show_it(gui: MainWindow, apps: FakeAppsBackend) -> None:
    title = f"example.com/{SECRET} - Browser"
    apps.opens = FakeWindow(BROWSER, title, comes_to_front=False)

    shown = run_all(gui, OpenAction(app="Browser", with_=ADDRESS))

    assert "Failed" in shown and SECRET not in shown


def test_an_unknown_profile_is_refused_beside_the_action(
    gui: MainWindow, apps: FakeAppsBackend
) -> None:
    shown = run_all(gui, OpenAction(app="Browser", profile="Other", with_=ADDRESS))

    assert 'has no profile called "Other"' in shown and SECRET not in shown
    assert apps.opened_with == []


def test_the_form_keeps_both() -> None:
    form = ActionForm(FakePointPicker())
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    form.edit(new_action("open"))
    form.show()
    lines = {each.accessibleName(): each for each in form.findChildren(QLineEdit)}
    [text] = form.findChildren(QPlainTextEdit)

    lines["App"].setText("Browser")
    lines["Profile"].setText("Work")
    text.setPlainText(ADDRESS)

    assert text.accessibleName() == "With"
    assert edits[-1].action == OpenAction(app="Browser", profile="Work", with_=ADDRESS)
    form.edit(None)
    form.edit(edits[-1])
    [text] = form.findChildren(QPlainTextEdit)
    assert text.toPlainText() == ADDRESS
    lines = {each.accessibleName(): each for each in form.findChildren(QLineEdit)}
    lines["Profile"].clear()
    assert edits[-1].action == OpenAction(app="Browser", with_=ADDRESS)


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (ADDRESS, "Open, app Browser, with https://example.com"),
        (r"C:\My folder\a b.txt", "Open, app Browser, with a b.txt"),
        (f"example.com/{SECRET}", "Open, app Browser, with 18 characters"),
        (f"https://exa mple.com/{SECRET}", "Open, app Browser, with 27 characters"),
    ],
)
def test_the_list_shows_no_more_than_the_site_or_the_files_name(value: str, shown: str) -> None:
    fields: dict[str, object] = {"type": "open", "app": "Browser", "with": value}
    assert summary(ListedAction(fields, None)) == shown

    form = ActionForm(FakePointPicker())
    form.edit(ListedAction(fields, None))
    said = [label.text() + label.toolTip() for label in form.findChildren(QLabel)]
    assert not any(SECRET in each for each in said)


def test_only_an_open_with_an_address_or_file_has_something_to_keep_secret() -> None:
    assert not _has_text_to_type(OpenAction(app="Browser", profile="Work"))
    assert _has_text_to_type(OpenAction(app="Browser", with_=ADDRESS))


def test_a_file_that_is_loaded_and_saved_keeps_both(gui: MainWindow, tmp_path: Path) -> None:
    from ghostcrawler.action_file import read_actions, write_actions

    action = OpenAction(app="Browser", profile="Work", with_=ADDRESS)
    [view] = gui.findChildren(ActionsView)

    view._actions.load(read_actions(write_actions([action])))

    [tree] = view.findChildren(QTreeWidget)
    row = tree.topLevelItem(0)
    assert row and SECRET not in row.text(0) + row.text(1)
    assert [each.action for each in view._actions.items] == [action]
