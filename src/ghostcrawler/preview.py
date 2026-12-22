"""Pictures of what a Move's path could look like, for tuning settings by eye."""

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw

from ghostcrawler.actions import MoveAction
from ghostcrawler.geometry import Point
from ghostcrawler.path import plan_path
from ghostcrawler.settings import MouseSettings

SAMPLES = 5
MAX_LENGTH_PX = 20_000
MAX_PIXELS = 60_000_000
MARGIN_PX = 30
CAPTION_PX = 24


class PreviewError(Exception):
    """A preview could not be drawn. The message is shown to the user."""


def save_preview(
    start: Point, action: MoveAction, output: Path, settings: MouseSettings = MouseSettings()
) -> None:
    """Save sample paths from start to the action's target as a PNG, at actual size.

    The samples are drawn side by side, each over the straight line it strays from. With a
    seed, the first is the path that seed gives and the others use the seeds after it.
    """
    target = Point(action.x, action.y)
    across, down = target.x - start.x, target.y - start.y
    length = math.hypot(across, down)
    if length > MAX_LENGTH_PX:
        raise PreviewError(f"{start} and {target} are too far apart to preview")
    settings = action.settings_with(settings)
    # Side by side means at right angles to the line. A Move to where it started has no line.
    aside = (-down / length, across / length) if length else (0.0, 1.0)
    gap = 40 + 6 * settings.jitter_std_px
    first_seed = random.randrange(2**32) if action.seed is None else action.seed
    steps = max(1, math.ceil(length))

    lines: list[list[tuple[float, float]]] = []
    paths: list[list[tuple[float, float]]] = []
    for sample in range(SAMPLES):
        shift_x, shift_y = (gap * sample * part for part in aside)
        path = plan_path(start, target, settings, first_seed + sample)
        points = [path(step / steps) for step in range(steps + 1)]
        paths.append([(point.x + shift_x, point.y + shift_y) for point in points])
        lines.append([paths[-1][0], paths[-1][-1]])

    xs, ys = zip(*(point for path in paths for point in path), strict=True)
    left, top = min(xs) - MARGIN_PX, min(ys) - MARGIN_PX - CAPTION_PX
    size = (math.ceil(max(xs) + MARGIN_PX - left), math.ceil(max(ys) + MARGIN_PX - top))
    if size[0] * size[1] > MAX_PIXELS:
        raise PreviewError("The preview would be too big to draw at actual size")
    image = Image.new("RGB", (max(size[0], 420), size[1]), "white")
    draw = ImageDraw.Draw(image)
    caption = (
        f"{SAMPLES} samples at actual size. Jitter {settings.jitter_std_px:g} px, "
        f"spacing {settings.jitter_spacing_px:g} px"
    )
    draw.text((10, 8), caption, fill="black")
    for line, points_drawn in zip(lines, paths, strict=True):
        draw.line([(x - left, y - top) for x, y in line], fill="#c4c4c4")
        draw.line([(x - left, y - top) for x, y in points_drawn], fill="#0a4fd0", width=2)
        for (x, y), colour in zip(line, ("#1a7f37", "#cf222e"), strict=True):
            draw.ellipse((x - left - 4, y - top - 4, x - left + 4, y - top + 4), fill=colour)
    image.save(output, "PNG")
