"""Keep a local, inspectable record of a Find request."""

import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import chain
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from ghostcrawler.find import FindResult
from ghostcrawler.geometry import Area, Point

if TYPE_CHECKING:
    from PIL import Image


class FindRecord(BaseModel):
    """The descriptions, in request order, and the outcome of the Find."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    descriptions: tuple[str, ...]
    result: FindResult


def save_find_record(
    descriptions: Sequence[str], result: FindResult, image: "Image.Image"
) -> Path:
    """Save the original pixels, the marked copy and the JSON record in a new folder."""
    root = (_data_folder() / "ghostcrawler" / "sightings").resolve()
    root.mkdir(parents=True, exist_ok=True)
    record = FindRecord(descriptions=tuple(descriptions), result=result)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    with TemporaryDirectory(prefix=".pending-", dir=root) as staging:
        folder = Path(staging)
        image.save(folder / "image.png", "PNG")
        _mark(image, tuple(sighting.image_position for sighting in result.sightings)).save(
            folder / "marked.png", "PNG"
        )
        (folder / "request.json").write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
        return folder.rename(root / f"{stamp}-{folder.name.removeprefix('.pending-')}")


def _data_folder() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _mark(image: "Image.Image", points: Sequence[Point]) -> "Image.Image":
    from PIL import Image, ImageDraw, ImageFont

    width, height = image.size
    draw = ImageDraw.Draw(image)
    font_size = max(28, min(64, round(min(width, height) / 48)))
    font = ImageFont.load_default(size=font_size)
    radius = max(5, font_size // 5)
    placed = [
        Area(p.x - radius, p.y - radius, p.x + radius + 1, p.y + radius + 1) for p in points
    ]
    labels: list[tuple[str, float, float, Area]] = []
    margin_width = margin_height = 0
    for number, point in enumerate(points, 1):
        label = str(number)
        left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
        box_width, box_height = ceil(right - left) + 10, ceil(bottom - top) + 8
        box = _label_box(point, radius + 3, box_width, box_height, width, height, placed)
        if box is None:
            # A tiny image or crowded group may need extra room for the labels.
            box = Area(width + 4, margin_height, width + 4 + box_width, margin_height + box_height)
            margin_width = max(margin_width, box_width + 4)
            margin_height = box.bottom + 2
        labels.append((label, left, top, box))
        placed.append(box)
    if margin_width:
        marked = Image.new("RGB", (width + margin_width, max(height, margin_height)), "white")
        marked.paste(image)
    else:
        marked = image.copy()
    draw = ImageDraw.Draw(marked)
    for point, (_, _, _, box) in zip(points, labels, strict=True):
        end = box.nearest(point)
        draw.line(((point.x, point.y), (end.x, end.y)), fill="black", width=2)
    for label, left, top, box in labels:
        draw.rectangle((box.left, box.top, box.right - 1, box.bottom - 1), fill="black")
        draw.text((box.left + 5 - left, box.top + 4 - top), label, font=font, fill="white")
    for point in points:
        draw.circle((point.x, point.y), radius, fill=(255, 230, 0), outline="black", width=2)
    return marked


def _label_box(
    point: Point, gap: int, width: int, height: int, image_width: int, image_height: int,
    placed: Sequence[Area],
) -> Area | None:
    room = Area(0, 0, image_width, image_height)
    candidates = [
        Area(x, y, x + width, y + height).moved_into(room)
        for x in (point.x + gap, point.x - gap - width)
        for y in (point.y + gap, point.y - gap - height)
    ]
    nearby_columns = sorted(range(0, image_width, width), key=lambda x: abs(x - point.x))
    nearby_rows = sorted(range(0, image_height, height), key=lambda y: abs(y - point.y))
    further = (
        Area(x, y, x + width, y + height)
        for x in nearby_columns
        for y in nearby_rows
        if x + width <= image_width and y + height <= image_height
    )
    for box in chain(candidates, further):
        if box.right <= image_width and box.bottom <= image_height and all(
            box.right <= other.left or box.left >= other.right
            or box.bottom <= other.top or box.top >= other.bottom
            for other in placed
        ):
            return box
    return None
