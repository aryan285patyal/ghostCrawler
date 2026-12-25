"""The size of a window in the form for an Open or Switch."""

import pytest
from PySide6.QtWidgets import QLineEdit

from ghostcrawler import SwitchAction, WindowSize
from ghostcrawler.gui.action_form import ActionForm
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
