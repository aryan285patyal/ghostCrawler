"""The validated description of an Action, and what performing one gives back."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from ghostcrawler.geometry import Point
from ghostcrawler.settings import CurveStd, JitterSpacing, JitterStd, MouseSettings, Seconds, Speed


class MoveAction(BaseModel):
    """Take the pointer to (x, y), in physical pixels from the primary monitor's top-left.

    A field that is also a setting, such as duration_s, uses that setting when None.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["move"] = "move"
    x: int
    y: int
    duration_s: Seconds | None = None
    speed: Speed | None = None
    curve_std: CurveStd | None = None
    jitter_std_px: JitterStd | None = None
    jitter_spacing_px: JitterSpacing | None = None
    seed: Annotated[int, Field(ge=0)] | None = None
    """Repeats the same random path. None gives a different one each time."""

    def settings_with(self, defaults: MouseSettings) -> MouseSettings:
        """The settings for this Move: its own where it has them, otherwise the defaults."""
        own = self.model_dump(include=set(MouseSettings.model_fields), exclude_none=True)
        return defaults.model_copy(update=own)


class ActionResult(BaseModel):
    """What happened. A position is None only when the pointer could not be read."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    start: Point | None
    end: Point | None
    duration_s: float
    error: str | None = None
