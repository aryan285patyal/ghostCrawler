"""Pictures of what a Move's path could look like, for tuning settings by eye."""

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw

from ghostcrawler.actions import MoveAction
from ghostcrawler.figures import FIGURES, perimeter
from ghostcrawler.geometry import Point
from ghostcrawler.path import plan_path
from ghostcrawler.settings import MouseSettings

SAMPLES = 5
TIME_MARKS = 20
MAX_LENGTH_PX = 20_000
MAX_PIXELS = 60_000_000
MARGIN_PX = 30
GAP_PX = 30
CAPTION_PX = 24

Line = list[tuple[float, float]]


class PreviewError(Exception):
    """A preview could not be drawn. The message is shown to the user."""


def save_preview(
    start: Point, action: MoveAction, output: Path, settings: MouseSettings = MouseSettings()
) -> None:
    """Save sample paths from start to the action's target as a PNG, at actual size.

    The samples are drawn side by side, each over the straight line it strays from. With a
    seed, the first is the path that seed gives and the others use the seeds after it.
    Black marks are equal steps of time, so they are further apart where the pointer is faster.
    """
    if action.target is None:
        raise PreviewError("Only a Move to a point can be previewed")
    settings = action.settings_with(settings)
    samples = sample_paths(start, action.target, settings, action.seed, action.figure_at)
    caption = (
        f"{SAMPLES} samples at actual size, marked every {100 // TIME_MARKS}% of the time. "
        f"Speed {settings.speed}, Curve {settings.curve_std:g}, Jitter {settings.jitter_std_px:g} px, "
        f"spacing {settings.jitter_spacing_px:g} px"
    )
    if settings.figure != "none":
        caption += f", Figure {settings.figure} {settings.figure_size_px:g} px"
    _draw(samples, caption).save(output, "PNG")


def sample_paths(
    start: Point, target: Point, settings: MouseSettings, seed: int | None, figure_at: float | None = None
) -> list[Line]:
    """Points at equal steps of time along each sample, moved apart so they do not overlap."""
    across, down = target.x - start.x, target.y - start.y
    if max(abs(across), abs(down)) > MAX_LENGTH_PX:
        raise PreviewError("Those points are too far apart to preview")
    length = math.hypot(across, down)
    # Apart means at right angles to the line. A Move to where it started has no line.
    aside = (-down / length, across / length) if length else (0.0, 1.0)
    first_seed = random.randrange(2**32) if seed is None else seed
    # About one point per pixel. They are joined by lines, so it need not be exact.
    if settings.figure != "none":
        length += settings.figure_size_px * max(perimeter(shape()) for shape in FIGURES.values())
    steps = TIME_MARKS * math.ceil((length + 1) / TIME_MARKS)

    samples = []
    used = 0.0
    for sample in range(SAMPLES):
        path = plan_path(start, target, settings, first_seed + sample, figure_at=figure_at)
        points = [path(step / steps) for step in range(steps + 1)]
        reach = [
            (point.x - start.x) * aside[0] + (point.y - start.y) * aside[1] for point in points
        ]
        shift = used - min(reach)
        used += max(reach) - min(reach) + GAP_PX
        shift_x, shift_y = (shift * part for part in aside)
        samples.append([(point.x + shift_x, point.y + shift_y) for point in points])
    return samples


def _text_width(text: str) -> int:
    return math.ceil(ImageDraw.Draw(Image.new("1", (1, 1))).textlength(text))


def _draw(samples: list[Line], caption: str) -> Image.Image:
    xs, ys = zip(*(point for sample in samples for point in sample), strict=True)
    left, top = min(xs) - MARGIN_PX, min(ys) - MARGIN_PX - CAPTION_PX
    width = max(math.ceil(max(xs) + MARGIN_PX - left), _text_width(caption) + 20)
    height = math.ceil(max(ys) + MARGIN_PX - top)
    if width * height > MAX_PIXELS:
        raise PreviewError("The preview would be too big to draw at actual size")

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    draw.text((10, 8), caption, fill="black")
    for sample in samples:
        points = [(x - left, y - top) for x, y in sample]
        draw.line([points[0], points[-1]], fill="#c4c4c4")
        draw.line(points, fill="#0a4fd0", width=2)
        for mark in points[:: (len(points) - 1) // TIME_MARKS]:
            draw.circle(mark, 2, fill="black")
        draw.circle(points[0], 4, fill="#1a7f37")
        draw.circle(points[-1], 4, fill="#cf222e")
    return image
