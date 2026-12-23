"""Finds the position in what a vision model replied."""

import json
import re
from collections.abc import Iterator
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter, ValidationError

# Strict, because true is not 1.
Number = StrictInt | Annotated[float, Field(strict=True, allow_inf_nan=False)]
Position = tuple[int | float, int | float]


class _Point(BaseModel):
    model_config = ConfigDict(extra="ignore")

    x: Number
    y: Number


_PAIR = TypeAdapter(tuple[Number, Number])
_BOX = TypeAdapter(tuple[Number, Number, Number, Number])

_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)
_ROUND_BRACKETS = re.compile(r"\(([-+0-9.eE,\s]+)\)")


def positions_in(reply: str) -> list[Position]:
    """Every different position in the reply, in order: a point, or the middle of a box."""
    answer = _THINKING.sub("", reply)
    # (512, 300) means the same as [512, 300], which is JSON.
    answer = _ROUND_BRACKETS.sub(r"[\1]", answer)
    found = [position for value in _json_in(answer) for position in _positions(value)]
    return list(dict.fromkeys(found))


def _json_in(text: str) -> Iterator[Any]:
    """Each JSON object or list in text, whatever is written around them."""
    decoder = json.JSONDecoder()
    start = 0
    while bracket := re.compile(r"[{\[]").search(text, start):
        try:
            value, start = decoder.raw_decode(text, bracket.start())
        except ValueError:
            start = bracket.end()
        except RecursionError:
            return
        else:
            yield value


def _positions(value: Any) -> Iterator[Position]:
    if isinstance(value, dict):
        try:
            point = _Point.model_validate(value)
        except ValidationError:
            # Such as {"bbox_2d": [1, 2, 3, 4], "label": "Search"}.
            for part in value.values():
                yield from _positions(part)
        else:
            yield point.x, point.y
    elif isinstance(value, list):
        try:
            yield _PAIR.validate_python(tuple(value))
            return
        except ValidationError:
            pass
        try:
            left, top, right, bottom = _BOX.validate_python(tuple(value))
        except ValidationError:
            for part in value:
                yield from _positions(part)
        else:
            yield (left + right) / 2, (top + bottom) / 2
