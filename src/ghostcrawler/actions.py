"""The validated description of an Action, and what performing one gives back."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from ghostcrawler.geometry import Point


class MoveAction(BaseModel):
    """Take the pointer to (x, y), in physical pixels from the primary monitor's top-left."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["move"] = "move"
    x: int
    y: int


class ActionResult(BaseModel):
    """What happened. A position is None only when the pointer could not be read."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    start: Point | None
    end: Point | None
    duration_s: float
    error: str | None = None
