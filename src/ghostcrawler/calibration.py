"""Fit and check a vision model's positions in physical screen pixels."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import hypot, isfinite, sqrt
from statistics import StatisticsError, linear_regression, mean

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ghostcrawler.geometry import Point
from ghostcrawler.reply import Position


@dataclass(frozen=True)
class MarkerAnswer:
    """The model's raw answer for one labelled Marker and its known centre."""

    label: str
    answer: Position
    centre: Point


class AxisCalibration(BaseModel):
    """The scale and offset of one screen axis."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    scale: float = Field(gt=0, allow_inf_nan=False)
    offset: float = Field(allow_inf_nan=False)

    def apply(self, answer: float) -> float:
        return self.scale * answer + self.offset


class Calibration(BaseModel):
    """Correction and held-out error measurements for one model and monitor."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    x: AxisCalibration
    y: AxisCalibration
    typical_error_px: float = Field(ge=0, allow_inf_nan=False)
    largest_error_px: float = Field(ge=0, allow_inf_nan=False)
    ignored_marker: str | None = None

    def position(self, answer: Position) -> Point:
        """Convert a raw answer to the nearest physical screen pixel."""
        return Point(round(self.x.apply(answer[0])), round(self.y.apply(answer[1])))


def fit_calibration(
    fit_markers: Sequence[MarkerAnswer], check_markers: Sequence[MarkerAnswer]
) -> Calibration:
    """Fit on the grid Markers. Report RMS and maximum error on separate check Markers."""
    if not check_markers:
        raise ValueError("At least one check Marker is needed to measure error")
    markers = [*fit_markers, *check_markers]
    if len({marker.label for marker in markers}) != len(markers) or len(
        {marker.centre for marker in markers}
    ) != len(markers):
        raise ValueError("Fit and check Markers must be separate, with unique labels and centres")
    if any(not isfinite(value) for marker in markers for value in marker.answer):
        raise ValueError("Marker answers must be finite")

    x, y, ignored = _choose_fit(fit_markers)
    errors = [
        hypot(
            round(x.apply(marker.answer[0])) - marker.centre.x,
            round(y.apply(marker.answer[1])) - marker.centre.y,
        )
        for marker in check_markers
    ]
    return Calibration(
        x=x,
        y=y,
        typical_error_px=sqrt(mean(error**2 for error in errors)),
        largest_error_px=max(errors),
        ignored_marker=ignored,
    )


# Screen-space fractions, independent of the model's units and the monitor's origin.
_MAX_MARKER_ERROR = 0.05
_MIN_OUTLIER_ERROR = 0.02
_OUTLIER_RATIO = 4


def _choose_fit(
    markers: Sequence[MarkerAnswer],
) -> tuple[AxisCalibration, AxisCalibration, str | None]:
    if len(markers) < 3:
        raise ValueError("At least three fit Markers are needed to check the line")
    if any(len({marker.answer[axis] for marker in markers}) == 1 for axis in (0, 1)):
        raise ValueError("Marker answers must vary on both axes")

    width = max(m.centre.x for m in markers) - min(m.centre.x for m in markers)
    height = max(m.centre.y for m in markers) - min(m.centre.y for m in markers)
    if not width or not height:
        raise ValueError("Fit Marker centres must span both screen axes")

    def error(marker: MarkerAnswer, fit: tuple[AxisCalibration, AxisCalibration]) -> float:
        x, y = fit
        return max(
            abs(x.apply(marker.answer[0]) - marker.centre.x) / width,
            abs(y.apply(marker.answer[1]) - marker.centre.y) / height,
        )

    # Try dropping one Marker. Even a single bad answer can pull the fit so far
    # off that residuals from the full fit no longer reveal the culprit.
    full = _fit_axes(markers)
    candidates = []
    if len(markers) > 3:
        for index, omitted in enumerate(markers):
            kept = [marker for i, marker in enumerate(markers) if i != index]
            fit = _fit_axes(kept)
            if fit is None:
                continue
            worst_kept = max(error(marker, fit) for marker in kept)
            if (
                worst_kept <= _MAX_MARKER_ERROR
                and error(omitted, fit) > max(_MIN_OUTLIER_ERROR, _OUTLIER_RATIO * worst_kept)
            ):
                candidates.append((*fit, omitted.label))

    if len(candidates) == 1:
        return candidates[0]
    if full is not None and max(error(marker, full) for marker in markers) <= _MAX_MARKER_ERROR:
        return (*full, None)
    raise ValueError("Marker answers do not follow a line on both axes. Check for swapped axes.")


def _fit_axes(
    markers: Sequence[MarkerAnswer],
) -> tuple[AxisCalibration, AxisCalibration] | None:
    try:
        x = linear_regression([m.answer[0] for m in markers], [m.centre.x for m in markers])
        y = linear_regression([m.answer[1] for m in markers], [m.centre.y for m in markers])
        return (
            AxisCalibration(scale=x.slope, offset=x.intercept),
            AxisCalibration(scale=y.slope, offset=y.intercept),
        )
    except (StatisticsError, ValidationError):
        return None
