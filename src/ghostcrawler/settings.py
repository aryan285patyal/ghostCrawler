"""Settings that apply when an Action does not say otherwise."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Speed = Literal["natural", "constant"]
JitterStd = Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
JitterSpacing = Annotated[float, Field(ge=1, allow_inf_nan=False)]


class MouseSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    duration_s: Seconds = 0.5
    """How long a Move takes. 0 goes straight there."""

    sample_rate_hz: Annotated[float, Field(gt=0, le=1000, allow_inf_nan=False)] = 120
    """How many times a second the pointer is updated during a Move."""

    speed: Speed = "natural"
    """`natural` speeds up and slows down as a hand does. `constant` does not."""

    jitter_std_px: JitterStd = 2.0
    """How far Jitter typically strays from the line: its standard deviation. 0 turns it off."""

    jitter_spacing_px: JitterSpacing = 40
    """Distance between random offsets. Larger is a gentler wander, smaller is shakier."""
