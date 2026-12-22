"""Settings that apply when an Action does not say otherwise."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Seconds = Annotated[float, Field(ge=0, le=86_400, allow_inf_nan=False)]
"""At most a day, which no Action needs and every clock can wait."""
Button = Literal["left", "right"]
"""left is the main button, even if the buttons are swapped in Windows settings."""
Speed = Literal["natural", "constant"]
CurveStd = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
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

    curve_std: CurveStd = 0.03
    """How far a Move typically bows to one side at its widest, as a fraction of its length:
    the standard deviation. 0 turns it off."""

    jitter_std_px: JitterStd = 2.0
    """How far Jitter typically strays from the line: its standard deviation. 0 turns it off."""

    jitter_spacing_px: JitterSpacing = 40
    """Distance between random offsets. Larger is a gentler wander, smaller is shakier."""

    click_hold_s: Seconds = 0.08
    """Time between press and release in a click. Some apps ignore a click with none."""

    wait_before_s: Seconds = 0
    """Pause before an Action starts."""

    wait_after_s: Seconds = 0
    """Pause after an Action has finished."""
