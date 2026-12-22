"""The validated description of an Action, and what performing one gives back."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ghostcrawler.geometry import Point
from ghostcrawler.settings import (
    Button,
    CurveStd,
    JitterSpacing,
    JitterStd,
    MouseSettings,
    Seconds,
    Speed,
)


class _MouseAction(BaseModel):
    """What every mouse Action has in common: how the pointer moves.

    A field that is also a setting, such as duration_s, uses that setting when None.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    duration_s: Seconds | None = None
    speed: Speed | None = None
    curve_std: CurveStd | None = None
    jitter_std_px: JitterStd | None = None
    jitter_spacing_px: JitterSpacing | None = None
    seed: Annotated[int, Field(ge=0)] | None = None
    """Repeats the same random path. None gives a different one each time."""

    def settings_with(self, defaults: MouseSettings) -> MouseSettings:
        """The settings for this Action: its own where it has them, otherwise the defaults."""
        own = self.model_dump(include=set(MouseSettings.model_fields), exclude_none=True)
        return defaults.model_copy(update=own)


class MoveAction(_MouseAction):
    """Take the pointer to (x, y), in physical pixels from the primary monitor's top-left."""

    type: Literal["move"] = "move"
    x: int
    y: int


class ClickAction(_MouseAction):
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


Action = MoveAction | ClickAction


class ActionResult(BaseModel):
    """What happened. A position is None only when the pointer could not be read."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    start: Point | None
    end: Point | None
    duration_s: float
    error: str | None = None
