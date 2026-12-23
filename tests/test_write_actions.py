from pathlib import Path
from typing import Literal

import pytest
import yaml

from ghostcrawler import (
    Action,
    ClickAction,
    HoldAction,
    MoveAction,
    TypeAction,
    write_actions,
)
from ghostcrawler.action_file import ActionFileError, read_actions

EXAMPLE = Path(__file__).parents[1] / "examples" / "moves.yaml"


def test_the_file_is_laid_out_like_the_example() -> None:
    example = EXAMPLE.read_text(encoding="utf-8")
    without_comments = example[example.index("actions:") :]

    assert write_actions(read_actions(example)) == without_comments


@pytest.mark.parametrize(
    "text",
    [
        "it's \"quoted\" \\ twice",
        "a # b",
        "# a",
        "user: name",
        "- a",
        "*a",
        "{a}",
        "one\ntwo\n\n  three\n",
        "\n",
        "a\tb\t",
        "  a  ",
        " ",
        "\U0001f44d\U0001f3fd caf\u00e9 \u65e5\u672c",
        "\ufeffa\u00a0b\u2028c\u2029d\ufffee",
        "word " * 100,
        *("yes", "null", "~", "true", "<<", "=", "---", "...", ".inf", "2026-12-23"),
        *("0100", "09", "-08", "12", "1.5", "1e5", "1:30", "0x10"),
    ],
)
def test_text_to_type_is_read_back_exactly(text: str) -> None:
    action = TypeAction(text=text)

    assert read_actions(write_actions([action])) == [action]
    assert read_actions(write_actions([action]).encode()) == [action]


def test_text_stays_readable_on_one_line() -> None:
    text = "caf\u00e9 \u65e5\u672c " * 20

    assert f'    text: "{text}"\n' in write_actions([TypeAction(text=text)])


EVERY_KIND: list[Action] = [
    MoveAction(
        x=-1920,
        y=0,
        hold="right",
        duration_s=1.5,
        speed="natural",
        curve_std=0.00001,
        jitter_std_px=0,
        jitter_spacing_px=12.5,
        figure="circle",
        figure_size_px=80,
        figure_at=1,
        seed=10**20,
        wait_before_s=0.1,
        wait_after_s=2,
    ),
    ClickAction(),
    ClickAction(x=1, y=2, button="right", click_hold_s=0.05),
    HoldAction(button="right", hold_s=2),
    TypeAction(text="hello", words_per_minute=60),
]


def fields_set(actions: list[Action]) -> list[set[str]]:
    # A file always gives the type, but in Python it can be left out.
    return [action.model_fields_set | {"type"} for action in actions]


def test_every_kind_of_action_is_read_back_with_the_same_fields_set() -> None:
    read = read_actions(write_actions(EVERY_KIND))

    assert read == EVERY_KIND
    assert fields_set(read) == fields_set(EVERY_KIND)


def test_only_fields_that_were_set_are_written_even_if_set_to_the_default() -> None:
    actions = [HoldAction(hold_s=1), HoldAction(hold_s=1, button="left", wait_after_s=None)]

    assert write_actions(actions) == (
        "actions:\n"
        "  - type: hold\n    hold_s: 1.0\n"
        "  - type: hold\n    button: left\n    hold_s: 1.0\n    wait_after_s: null\n"
    )


def test_a_new_kind_of_action_can_be_written() -> None:
    class ScrollAction(MoveAction):
        type: Literal["scroll"] = "scroll"  # type: ignore[assignment]
        through: list[tuple[int, int]]
        app: str

    scroll = ScrollAction(x=1, y=2, through=[(3, 4), (5, 6)], app="09")

    assert yaml.safe_load(write_actions([scroll])) == {
        "actions": [{"type": "scroll", "x": 1, "y": 2, "through": [[3, 4], [5, 6]], "app": "09"}]
    }


def test_an_empty_list_is_refused() -> None:
    with pytest.raises(ActionFileError, match="at least one Action"):
        write_actions([])


def test_a_comment_is_written_above_its_action() -> None:
    actions: list[Action] = [ClickAction(), HoldAction(hold_s=1), ClickAction()]

    assert write_actions(actions, ["the Save button", None, "two\n\nlines"]) == (
        "actions:\n"
        "  # the Save button\n"
        "  - type: click\n"
        "  - type: hold\n    hold_s: 1.0\n"
        "  # two\n  #\n  # lines\n"
        "  - type: click\n"
    )


@pytest.mark.parametrize("line_break", ["\n", "\r", "\r\n", "\x0b", "\x85", "\u2028", "\u2029"])
def test_a_comment_cannot_add_an_action(line_break: str) -> None:
    comment = f"a{line_break}  - type: click{line_break}"

    assert read_actions(write_actions([HoldAction(hold_s=1)], [comment])) == [HoldAction(hold_s=1)]


@pytest.mark.parametrize(
    "comment", ["", " ", "# a", "\"it's\"", "a: [b", "\t", "\0 \x1b \x7f", "\ud800", "\U0001f44d"]
)
def test_a_comment_cannot_break_the_file(comment: str) -> None:
    text = write_actions([ClickAction(), ClickAction()], [comment, comment])

    assert read_actions(text.encode()) == [ClickAction(), ClickAction()]


def test_comments_must_match_the_actions() -> None:
    with pytest.raises(ValueError, match="one comment, or None, for each Action"):
        write_actions([ClickAction()], ["a", "b"])
