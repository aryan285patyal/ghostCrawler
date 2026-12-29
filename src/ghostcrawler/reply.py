"""Finds the position, or the yes, in what a vision model replied.

It is strict: a position that was misread could end in a click on the wrong thing.
"""

import json
import re
from collections.abc import Iterator
from typing import Annotated, Any

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

_LIMIT = 1_000_000
# Strict, because true is not 1.
Number = (
    Annotated[int, Field(strict=True, ge=-_LIMIT, le=_LIMIT)]
    | Annotated[float, Field(strict=True, ge=-_LIMIT, le=_LIMIT)]
)
Position = tuple[int | float, int | float]


class _Point(BaseModel):
    x: Number
    y: Number


class _Corners(BaseModel):
    x1: Number
    y1: Number
    x2: Number
    y2: Number


_PAIR = TypeAdapter(tuple[Number, Number])
_BOX = TypeAdapter(tuple[Number, Number, Number, Number])

_BRACKET = re.compile(r"[{\[]")
_ROUND_BRACKETS = re.compile(r"\(([-+0-9.eE\s]+(?:,[-+0-9.eE\s]+)+)\)")
"""Numbers with commas between them."""
_SUM = re.compile(r"\([-+0-9.eE\s,]+\)")
"""Any other numbers in round brackets, such as (500 + 524)."""
_FORMAT = re.compile(r"""[\[({]\s*(?:"x"\s*:\s*)?x\s*,\s*(?:"y"\s*:\s*)?y\s*[\])}]""", re.IGNORECASE)
"""[x, y], (x, y) or {"x": x, "y": y} in letters, from a model that repeats how it was asked to answer."""
_NAMES_A_POSITION = re.compile("point|box|coord|position|cent|middle", re.IGNORECASE)
"""What {"bbox_2d": [1, 2, 3, 4]} has and {"size": [20, 10]} does not."""
_SIZES = {"width", "height", "w", "h"}


def positions_in(reply: str) -> list[Position]:
    """Every different position in the reply, in order: a point, or the middle of a box.

    There are none if any part that looks like data cannot be read, or it says "not found".
    A model that shows its working may mention a corner first, so then the position must come last.
    """
    answer, formats = _FORMAT.subn(" ", _after_thinking(reply))
    # (512, 300) means the same as [512, 300], which is JSON.
    answer = _ROUND_BRACKETS.sub(r"[\1]", answer)
    try:
        values, words = _split(answer)
        found = [position for value in values for position in _positions(value)]
    except (ValueError, RecursionError):
        return []
    if "not found" in words.lower():
        return []
    if (formats or _SUM.search(answer)) and not _ends_with_data(answer):
        return []
    return list(dict.fromkeys(found))


def says_yes(reply: str) -> bool:
    """Whether the reply to a yes/no question is a clear yes. Anything else is a no."""
    words = re.findall(r"\w+", _after_thinking(reply).lower())
    return words[:1] == ["yes"] and not {"no", "not"} & set(words)


def _after_thinking(reply: str) -> str:
    """Only what comes after the model's thinking counts, and it may never have finished."""
    return reply.rpartition("</think>")[2].partition("<think>")[0]


def _ends_with_data(text: str) -> bool:
    """Whether no words or numbers follow the last JSON object or list."""
    end = max(text.rfind("]"), text.rfind("}"))
    return re.search(r"\w", text[end + 1 :]) is None


def _split(text: str) -> tuple[list[Any], str]:
    """The JSON objects and lists in text, and the words around them."""
    decoder = json.JSONDecoder()
    values = []
    words = ""
    start = 0
    while bracket := _BRACKET.search(text, start):
        words += text[start : bracket.start()]
        # Raises ValueError if it is broken. Reading on inside it could find the wrong numbers.
        value, start = decoder.raw_decode(text, bracket.start())
        values.append(value)
    return values, words + text[start:]


def _positions(value: Any, may_be_numbers: bool = True) -> Iterator[Position]:
    """The positions in a JSON value. Bare numbers only count if may_be_numbers."""
    if isinstance(value, dict):
        yield from _named_positions(value)
    elif isinstance(value, list):
        numbers = tuple(value)
        if may_be_numbers and (pair := _valid(_PAIR, numbers)):
            yield pair
        elif may_be_numbers and (box := _valid(_BOX, numbers)):
            yield _middle(*box)
        else:
            for part in value:
                yield from _positions(part, may_be_numbers)


def _named_positions(value: dict[str, Any]) -> Iterator[Position]:
    if "x" in value or "y" in value:
        # With a size as well, x and y could be a corner or the middle.
        if not _SIZES & value.keys() and (point := _valid(TypeAdapter(_Point), value)):
            yield point.x, point.y
    elif corners := _valid(TypeAdapter(_Corners), value):
        yield _middle(corners.x1, corners.y1, corners.x2, corners.y2)
    else:
        for name, part in value.items():
            yield from _positions(part, _NAMES_A_POSITION.search(name) is not None)


def _valid[T](kind: TypeAdapter[T], value: Any) -> T | None:
    try:
        return kind.validate_python(value)
    except ValidationError:
        return None


def _middle(left: float, top: float, right: float, bottom: float) -> Position:
    return (left + right) / 2, (top + bottom) / 2
