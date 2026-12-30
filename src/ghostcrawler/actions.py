"""The validated description of an Action, and what performing one gives back."""

import unicodedata
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from ghostcrawler.geometry import Point
from ghostcrawler.key_names import check_keys
from ghostcrawler.open_with import checked
from ghostcrawler.settings import (
    Button,
    CurveStd,
    FigureName,
    FigureSize,
    GapVariation,
    JitterSpacing,
    JitterStd,
    KeyboardSettings,
    MouseSettings,
    OpenTimeout,
    Seconds,
    Speed,
    Typos,
    WordsPerMinute,
)
from ghostcrawler.window_size import Size


# Strict, so that a value of the wrong type is a mistake and not a guess: true is not 1.
_AS_WRITTEN = ConfigDict(
    extra="forbid",
    frozen=True,
    strict=True,
    hide_input_in_errors=True,  # It may be a password that is to be typed.
    # A field that Python has no room for the name of has an alias, which is used everywhere else.
    validate_by_name=True,
    serialize_by_alias=True,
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


def _something(description: str) -> str:
    if not description.strip():
        raise ValueError("say what to find")
    return description


Description = Annotated[str, AfterValidator(_something)]
"""What to find on the screen, such as "the Search button"."""
MonitorNumber = Annotated[int, Field(ge=1)]
MeasuredFrom = Annotated[Literal["window"] | None, Field(alias="from")]
"""What x and y count from: the top-left corner of the Working window, or of the primary monitor
if None. It is called from everywhere but in Python, where that is a reserved word."""


def _check_place(action: "MoveAction | ClickAction") -> None:
    """Raise ValueError unless there is one place at most: a whole point, or something to find."""
    if action.find is None:
        if action.monitor is not None:
            raise ValueError("monitor is only for find")
        if (action.x is None) != (action.y is None):
            raise ValueError("x and y must be given together")
    elif action.x is not None or action.y is not None:
        raise ValueError("find takes the place of x and y")
    if action.from_ is not None and action.x is None:
        raise ValueError(
            "from needs x and y"
            if action.find is None
            else "from is only for x and y, because find gives a place on the desktop"
        )


def _desktop_point(action: "MoveAction | ClickAction") -> Point | None:
    if action.x is None or action.y is None or action.from_:
        return None
    return Point(action.x, action.y)


class MoveAction(_MovingAction):
    """Take the pointer to (x, y), in physical pixels from the primary monitor's top-left,
    or from the Working window's with from_.

    Or to what find describes, which is looked for when the Action is carried out.
    """

    type: Literal["move"] = "move"
    from_: MeasuredFrom = None
    x: int | None = None
    y: int | None = None
    find: Description | None = None
    monitor: MonitorNumber | None = None
    """The monitor to find it on. None is the primary one."""
    hold: Button | None = None
    """A button to keep pressed from the start of the Move until the pointer arrives."""

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        _check_place(self)
        if self.x is None and self.find is None:
            raise ValueError("needs x and y, or find")
        return self

    @property
    def target(self) -> Point | None:
        """None if it has yet to be found, or worked out from where the window is."""
        return _desktop_point(self)


class ClickAction(_MovingAction):
    """Click a button at (x, y), moving there first, or where the pointer is without a point.
    With from_, the point counts from the Working window's top-left.

    Or on what find describes, which is looked for when the Action is carried out.
    """

    type: Literal["click"] = "click"
    from_: MeasuredFrom = None
    x: int | None = None
    y: int | None = None
    find: Description | None = None
    monitor: MonitorNumber | None = None
    """The monitor to find it on. None is the primary one."""
    button: Button = "left"
    click_hold_s: Seconds | None = None

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        _check_place(self)
        return self

    @property
    def target(self) -> Point | None:
        """None if it has yet to be found or worked out, or is where the pointer is."""
        return _desktop_point(self)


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
    gap_variation: GapVariation | None = None
    typos: Typos | None = None
    seed: Annotated[int, Field(ge=0)] | None = None

    @property
    def target(self) -> None:
        return None


class AppAction(_AnyAction):
    """What Open, Switch and Close have in common. Only a wait of their own makes them wait."""

    @property
    def target(self) -> None:
        return None


class PressAction(_AnyAction):
    """Press a key or shortcut into whatever window is in front."""

    type: Literal["press"] = "press"
    keys: Annotated[str, AfterValidator(check_keys)]
    times: Annotated[int, Field(ge=1)] = 1

    @property
    def target(self) -> None:
        return None


OpenedWith = Annotated[
    # Not in the repr, because an address may have a sign-in code in it.
    Annotated[str, AfterValidator(checked)] | None, Field(alias="with", repr=False)
]
"""What the App is to open: a web address, or the full path of a file. It is called with everywhere
but in Python, where that is a reserved word."""


class OpenAction(AppAction):
    """Start an App in a new window, wait until it can be used, and make it the Working window.

    An App that allows only one window gives that one, and the result has a note that says so.
    """

    type: Literal["open"] = "open"
    app: Annotated[str, Field(min_length=1)]
    """An App's name in the Start menu, or its location if several have that name."""
    profile: Annotated[str, Field(min_length=1)] | None = None
    """For Chrome and Edge: a profile, by the name that the browser shows."""
    with_: OpenedWith = None
    size: Size | None = None
    """The word maximised, or a WindowSize. None leaves the window as it is."""
    timeout_s: OpenTimeout | None = None
    """How long to wait for the window. None uses the setting open_timeout_s."""


class SwitchAction(AppAction):
    """Make a window that is already there the Working window, and bring it to the front."""

    type: Literal["switch"] = "switch"
    app: Annotated[str, Field(min_length=1)]
    """An App's name in the Start menu, or its location if several have that name."""
    title: Annotated[str, Field(min_length=1)] | None = None
    """Any part of the window's title, to choose between several. Capitals do not matter."""
    size: Size | None = None
    """The word maximised, or a WindowSize. None leaves the window as it is."""


class CloseAction(AppAction):
    """Ask the Working window to close, as its X button does. After that there is none."""

    type: Literal["close"] = "close"


Action = Annotated[
    MoveAction
    | ClickAction
    | HoldAction
    | TypeAction
    | PressAction
    | OpenAction
    | SwitchAction
    | CloseAction,
    Field(discriminator="type"),
]
"""Every kind of Action. A kind added here also works in Action files."""


def to_find(action: Action) -> tuple[str, int | None] | None:
    """What an Action has yet to find and the monitor to find it on, if there is anything."""
    if not isinstance(action, MoveAction | ClickAction) or action.find is None:
        return None
    return action.find, action.monitor


def point_in_window(action: Action) -> Point | None:
    """The point of an Action that measures it from the Working window, counted from there."""
    if not isinstance(action, MoveAction | ClickAction) or not action.from_:
        return None
    assert action.x is not None and action.y is not None
    return Point(action.x, action.y)


class ActionResult(BaseModel):
    """What happened. A position is None only when the pointer could not be read."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    start: Point | None
    end: Point | None
    duration_s: float
    """Time the Action itself took, without any waiting or looking."""
    waited_s: float = 0
    """Time spent in the waits before and after it."""
    looked_s: float = 0
    """Time spent looking for what it is to find, found or not."""
    typed_characters: int = 0
    """How many characters were typed. Never which, because they may be a password."""
    error: str | None = None
    note: str | None = None
    """Something the user should know although it went well."""
