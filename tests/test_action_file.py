import json

import pytest

from ghostcrawler import ClickAction, HoldAction, MoveAction
from ghostcrawler.action_file import ActionFileError, read_actions

YAML = """
actions:
  - type: move
    x: 800
    y: 400
    duration_s: 1.5
  - type: click   # Where the Move ended.
    button: right
  - {type: hold, hold_s: 2}
"""
ACTIONS = [
    MoveAction(x=800, y=400, duration_s=1.5),
    ClickAction(button="right"),
    HoldAction(hold_s=2),
]


def mistake(text: str | bytes) -> str:
    with pytest.raises(ActionFileError) as caught:
        read_actions(text)
    return str(caught.value)


def test_yaml_and_json_give_the_same_actions() -> None:
    as_json = {"actions": [action.model_dump(exclude_none=True) for action in ACTIONS]}

    assert read_actions(YAML) == ACTIONS
    assert read_actions(json.dumps(as_json)) == ACTIONS
    assert read_actions(json.dumps(as_json, indent="\t")) == ACTIONS  # YAML forbids tabs.


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_files_saved_by_windows_programs_can_be_read(encoding: str) -> None:
    as_json = json.dumps({"actions": [{"type": "hold", "hold_s": 2}]})

    assert read_actions(YAML.encode(encoding)) == ACTIONS
    assert read_actions(as_json.encode(encoding)) == ACTIONS[2:]


@pytest.mark.parametrize(
    ("second", "message"),
    [
        ("{type: move, x: 1, y: up}", "Action 2: y: Input should be a valid integer"),
        ("{type: move, x: 1}", "Action 2: y: Field required"),
        ("{type: move, x: 1, y: 2, spede: natural}", "Action 2: spede: Extra inputs"),
        ("{type: mvoe, x: 1, y: 2}", "Action 2: type: must be move, click or hold, not mvoe"),
        ("{x: 1, y: 2}", "Action 2: type: Field required"),
        ("{type: click, x: 1}", "Action 2: x and y must be given together"),
        ("move", "Action 2: "),
    ],
)
def test_a_mistake_names_the_action_and_the_field(second: str, message: str) -> None:
    text = "actions:\n  - {type: move, x: 1, y: 2}\n  - " + second

    assert mistake(text).startswith(message)


def test_every_mistake_is_listed() -> None:
    text = "actions: [{type: hold, hold_s: -1}, {type: move, x: a, y: b}]"

    assert [line.split(": ")[:2] for line in mistake(text).splitlines()] == [
        ["Action 1", "hold_s"],
        ["Action 2", "x"],
        ["Action 2", "y"],
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "The file must have a list called actions"),
        ("[{type: hold, hold_s: 1}]", "The file must have a list called actions"),
        ("{}", "actions: Field required"),
        ("actions: []", "actions: List should have at least 1 item"),
        ("actions: [{type: hold, hold_s: 1}]\nrepeat: 2", "repeat: Extra inputs"),
        ("actions:\n  - type: move\n x: 1", "Line 3"),
        ('{"actions": [{"type": "hold", "hold_s": 1,}', "Line 1"),
        ("{[1]: 2}", "Line 1"),
        (b"actions: \xff\xfe\xfa", "The file is not text"),
    ],
)
def test_other_mistakes(text: str | bytes, message: str) -> None:
    assert mistake(text).startswith(message)


@pytest.mark.parametrize(
    "text",
    [
        "actions:\n  - type: move\n    x: 1\n    y: 2\n    x: 3",
        '{"actions": [{"type": "move", "x": 1, "y": 2, "x": 3}]}',
    ],
)
def test_a_field_given_twice_is_a_mistake(text: str) -> None:
    assert "x is given twice" in mistake(text)
