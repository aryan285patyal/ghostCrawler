"""The size of a window in the form for an Open or Switch, which has no control of its own yet."""

import pytest
from PySide6.QtWidgets import QLineEdit

from ghostcrawler import OpenAction, SwitchAction, WindowSize
from ghostcrawler.gui.action_form import ActionForm, new_action
from ghostcrawler.gui.shared import FakePointPicker, ListedAction

SIZE = WindowSize(width=1280, height=800)


@pytest.fixture
def form() -> ActionForm:
    return ActionForm(FakePointPicker())


def entry(form: ActionForm, name: str) -> QLineEdit:
    [found] = [each for each in form.findChildren(QLineEdit) if each.accessibleName() == name]
    return found


@pytest.mark.parametrize("size", [SIZE, "maximised"])
def test_editing_another_field_keeps_the_size(form: ActionForm, size: WindowSize | str) -> None:
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    given = SwitchAction.model_validate({"app": "Notes", "size": size})
    form.edit(ListedAction.of(given))

    entry(form, "Title").setText("list")

    assert edits[-1].action == given.model_copy(update={"title": "list"})


def test_a_size_can_be_entered_and_a_wrong_one_is_explained(form: ActionForm) -> None:
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    form.edit(new_action("open"))
    entry(form, "App").setText("Notes")

    entry(form, "Size").setText("maximised")
    assert edits[-1].action == OpenAction(app="Notes", size="maximised")
    entry(form, "Size").setText('{"width": 1280, "height": 800}')
    assert edits[-1].action == OpenAction(app="Notes", size=SIZE)
    entry(form, "Size").setText("huge")
    assert edits[-1].action is None
    assert "must be maximised, or" in entry(form, "Size").accessibleDescription()
    entry(form, "Size").setText("")
    assert edits[-1].action == OpenAction(app="Notes")
