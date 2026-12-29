"""Settings that apply when an Action does not say otherwise."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from ghostcrawler.figures import FIGURE_CHOICES

Seconds = Annotated[float, Field(ge=0, le=86_400, allow_inf_nan=False)]
"""At most a day, which no Action needs and every clock can wait."""
OpenTimeout = Annotated[float, Field(gt=0, le=86_400, allow_inf_nan=False)]
"""Above 0, because no window comes at once."""
Button = Literal["left", "right"]
"""left is the main button, even if the buttons are swapped in Windows settings."""
Speed = Literal["natural", "constant"]
CurveStd = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
JitterStd = Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
JitterSpacing = Annotated[float, Field(ge=1, allow_inf_nan=False)]



def _is_a_figure(name: str) -> str:
    if name not in FIGURE_CHOICES:
        raise ValueError(f"must be {', '.join(FIGURE_CHOICES[:-1])} or {FIGURE_CHOICES[-1]}")
    return name


FigureName = Annotated[str, AfterValidator(_is_a_figure)]
FigureSize = Annotated[float, Field(ge=1, le=10_000, allow_inf_nan=False)]


CHARACTERS_PER_WORD = 5
"""How typing speed is always counted, whatever the words are."""
WordsPerMinute = Annotated[float, Field(gt=0, le=10_000, allow_inf_nan=False)]
GapVariation = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Typos = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]


class KeyboardSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    words_per_minute: WordsPerMinute = 80
    """Typing speed, from the first character to the last. Five characters count as a word."""

    gap_variation: GapVariation = 0.35
    """How uneven the typing gaps are, from 0 (steady) to 1."""

    typos: Typos = 1
    """The expected number of mistyped and corrected letters per 100. Set to 0 for passwords."""

    wait_before_s: Seconds = 0
    """Wait before a keyboard Action starts."""

    wait_after_s: Seconds = 0
    """Wait after a keyboard Action has finished."""


class AppsSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    open_timeout_s: OpenTimeout = 30
    """How long an Open waits for the App's window before it fails."""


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

    figure: FigureName = "none"
    """The Figure to trace part-way through a Move. `random` picks a different one each time."""

    figure_size_px: FigureSize = 100
    """How wide a Figure is at its widest."""

    click_hold_s: Seconds = 0.08
    """Time between press and release in a click. Some apps ignore a click with none."""

    wait_before_s: Seconds = 0
    """Wait before a mouse Action starts."""

    wait_after_s: Seconds = 0
    """Wait after a mouse Action has finished."""
