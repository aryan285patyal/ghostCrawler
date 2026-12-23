"""The validated description of an Action, and what performing one gives back."""

import unicodedata
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BeforeValidator, BaseModel, ConfigDict, Field, model_validator

from ghostcrawler.geometry import Point
from ghostcrawler.keys import tidy_keys
from ghostcrawler.settings import (
    Button,
    CurveStd,
    FigureName,
    FigureSize,
    JitterSpacing,
    JitterStd,
    KeyboardSettings,
    MouseSettings,
    Seconds,
    Speed,
    WordsPerMinute,
)


# Strict, so that a value of the wrong type is a mistake and not a guess: true is not 1.
_AS_WRITTEN = ConfigDict(
    extra="forbid",
    frozen=True,
    strict=True,
    hide_input_in_errors=True,  # It may be a password that is to be typed.
)


class _AnyAction(BaseModel):
    """What every Action has in common.

    A field that is also a setting, such as wait_before_s, uses that setting when None.
    """

    model_config = _AS_WRITTEN

    wait_before_s: Seconds | None = None
    wait_after_s: Seconds | None = None

    def settings_with[S: (MouseSettings, KeyboardSettings)](self, defaults: S) -> S:
        """The settings for this Action: its own where it has them, otherwise the defaults."""
        own = self.model_dump(include=set(type(defaults).model_fields), exclude_none=True)
        return defaults.model_copy(update=own)


class _MovingAction(_AnyAction):
    """What Actions that can move the pointer have in common."""

    duration_s: Seconds | None = None
    speed: Speed | None = None
    curve_std: CurveStd | None = None
    jitter_std_px: JitterStd | None = None
    jitter_spacing_px: JitterSpacing | None = None
    figure: FigureName | None = None
    figure_size_px: FigureSize | None = None
    figure_at: Annotated[float, Field(ge=0, le=1)] | None = None
    """How far along the Move to trace the Figure, from 0 to 1. None picks 0.2 to 0.8."""
    seed: Annotated[int, Field(ge=0)] | None = None
    """Repeats the same random path. None gives a different one each time."""


class MoveAction(_MovingAction):
    """Take the pointer to (x, y), in physical pixels from the primary monitor's top-left."""

    type: Literal["move"] = "move"
    x: int
    y: int
    hold: Button | None = None
    """A button to keep pressed from the start of the Move until the pointer arrives."""

    @property
    def target(self) -> Point:
        return Point(self.x, self.y)


class ClickAction(_MovingAction):
    """Click a button at (x, y), moving there first, or where the pointer is without a point."""

    type: Literal["click"] = "click"
    x: int | None = None
    y: int | None = None
    button: Button = "left"
    click_hold_s: Seconds | None = None

    @model_validator(mode="after")
    def _whole_point(self) -> Self:
        if (self.x is None) != (self.y is None):
            raise ValueError("x and y must be given together")
        return self

    @property
    def target(self) -> Point | None:
        return None if self.x is None or self.y is None else Point(self.x, self.y)


class HoldAction(_AnyAction):
    """Keep a button pressed for a time, where the pointer is."""

    type: Literal["hold"] = "hold"
    button: Button = "left"
    hold_s: Seconds

    @property
    def target(self) -> None:
        return None


def _typeable(text: str) -> str:
    """Refuse characters that no text has. Esc is one, and only ever means that the user stops."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Cc is control characters, and Cs is halves of a character.
    if any(unicodedata.category(c) in ("Cc", "Cs") and c not in "\n\t" for c in text):
        raise ValueError("has a control character that cannot be typed")
    return text


class TypeAction(_AnyAction):
    """Type text into the window in front. A new line presses Enter, and a tab presses Tab."""

    type: Literal["type"] = "type"
    # Not in the repr, because it may be a password.
    text: Annotated[str, Field(min_length=1, repr=False), AfterValidator(_typeable)]
    words_per_minute: WordsPerMinute | None = None

    @property
    def target(self) -> None:
        return None


class PressAction(_AnyAction):
    """Press a key or a shortcut, such as enter or ctrl+s, and release it."""

    type: Literal["press"] = "press"
    # In an Action file, a digit without quotes is a number.
    keys: Annotated[
        str, BeforeValidator(lambda v: str(v) if type(v) is int else v), AfterValidator(tidy_keys)
    ]
    """The names in `keys.KEY_CODES`, or a punctuation mark, with + between them."""
    times: Annotated[int, Field(ge=1, le=1000)] = 1

    @property
    def target(self) -> None:
        return None


Action = Annotated[
    MoveAction | ClickAction | HoldAction | TypeAction | PressAction, Field(discriminator="type")
]
"""Every kind of Action. A kind added here also works in Action files."""


class ActionResult(BaseModel):
    """What happened. A position is None only when the pointer could not be read."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    start: Point | None
    end: Point | None
    duration_s: float
    """Time the Action itself took, without any waiting."""
    waited_s: float = 0
    """Time spent in the waits before and after it."""
    typed_characters: int = 0
    """How many characters were typed. Never which, because they may be a password."""
    error: str | None = None
