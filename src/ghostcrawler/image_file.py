"""Reads an image from a file."""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # Not imported when running: loading Pillow would slow down every other command.
    from PIL import Image


class ImageFileError(Exception):
    """The file is not an image that can be read. The message is shown to the user."""


def open_image(file: Path) -> "Image.Image":
    """Raises ImageFileError."""
    from PIL import Image

    try:
        with Image.open(file) as image:
            return image.convert("RGB")
    except (
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as broken:
        raise ImageFileError(f"Could not read the image {file}: {broken}") from broken
