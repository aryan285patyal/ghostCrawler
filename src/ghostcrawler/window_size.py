"""The size that an Open or Switch can give its window."""

import re
from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, WrapValidator

LARGEST = 32767
"""Windows has no windows with more pixels across or down."""
Pixels = Annotated[int, Field(ge=1, le=LARGEST)]


class WindowSize(BaseModel):
    """In physical pixels, measured as the window is seen, without its invisible border."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    width: Pixels
    height: Pixels


def _in_one_message(value: object, check: Callable[[object], object]) -> object:
    """Otherwise there is a mistake for each form that it does not have."""
    try:
        return check(value)
    except ValidationError:
        raise ValueError(
            "must be maximised, or a width and a height, each a whole number of pixels "
            f"from 1 to {LARGEST}"
        ) from None


# Not strict itself, so that Python can also give a width and height as a dict, as a file does.
Size = Annotated[
    Literal["maximised"] | Annotated[WindowSize, Field(strict=False)],
    WrapValidator(_in_one_message),
]


def read_size(text: str) -> Size:
    """A size as the command line writes it. Raises ValueError if it is none."""
    if text == "maximised":
        return "maximised"
    if sides := re.fullmatch("([0-9]{1,5})x([0-9]{1,5})", text):
        try:
            return WindowSize(width=int(sides[1]), height=int(sides[2]))
        except ValidationError:
            pass
    raise ValueError(
        f"must be maximised, or a width and height in pixels from 1 to {LARGEST}, such as 1280x800"
    )
