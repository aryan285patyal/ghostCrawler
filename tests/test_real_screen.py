"""Captures the real screen. Run on Windows with: uv run pytest -m real_screen

Run it at 100% and at a higher display scaling, because that is what could go wrong.
"""

import sys
import time
from pathlib import Path

import pytest
from PIL import Image

from ghostcrawler import Area, Point, Screenshot, ShownWindow, capture
from ghostcrawler.cli import main
from ghostcrawler.screen import real_screen

pytestmark = [
    pytest.mark.real_screen,
    pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows screen"),
]


def test_a_known_window_is_at_the_same_pixels_in_the_image() -> None:
    import tkinter  # Not every Python on Linux has it, and this only runs on Windows.

    # First, because it makes this process use physical pixels, and so the window too.
    monitors = len(real_screen().monitors())
    tk = tkinter.Tk()
    try:
        tk.overrideredirect(True)
        tk.attributes("-topmost", True)
        # A green window of 90 by 70 with a red block 30 pixels in from every side.
        tk.configure(background="#00ff00")
        block = tkinter.Frame(tk, background="#ff0000")
        block.place(x=30, y=30, width=30, height=10)
        for number in range(1, monitors + 1):
            area = capture(number).area
            # Near each monitor's far corner, where a wrong scale shows most.
            left, top = area.right - 200, area.bottom - 200
            tk.geometry(f"90x70+{left}+{top}")
            tk.update()
            time.sleep(0.5)  # Windows draws it slightly later.
            tk.update()

            screenshot = capture(number)

            assert screenshot.image.size == (area.width, area.height)
            assert _red_part(screenshot, Area(left, top, left + 90, top + 70)) == Area(
                left + 30, top + 30, left + 60, top + 40
            )
    finally:
        tk.destroy()


def test_the_front_window_is_listed_first_with_its_title_and_place() -> None:
    import tkinter

    screen = real_screen()
    tk = tkinter.Tk()
    try:
        tk.title("GhostCrawler \N{GHOST}")
        tk.overrideredirect(True)
        tk.attributes("-topmost", True)
        tk.geometry("90x70+100+120")
        tk.update()

        listed = screen.windows()
        tk.withdraw()
        tk.update()

        window = ShownWindow("GhostCrawler \N{GHOST}", Area(100, 120, 190, 190))
        assert window in listed
        assert next(shown for shown in listed if Point(150, 150) in shown.area) == window
        assert window not in screen.windows()
    finally:
        tk.destroy()


def _red_part(screenshot: Screenshot, window: Area) -> Area | None:
    """Where the red block is on the desktop, going by the image."""
    x, y = window.left - screenshot.area.left, window.top - screenshot.area.top
    red = screenshot.image.crop((x, y, x + window.width, y + window.height)).getchannel("R")
    # Not compared exactly, because HDR and colour profiles can change colours a little.
    box = red.point(lambda level: 255 if level > 127 else 0).getbbox()
    if box is None:
        return None
    return Area(
        window.left + box[0], window.top + box[1], window.left + box[2], window.top + box[3]
    )


def test_the_command_saves_the_real_primary_monitor(tmp_path: Path) -> None:
    file = tmp_path / "screen.png"

    assert main(["screen", "capture", "--output", str(file)]) == 0

    primary = capture().area
    with Image.open(file) as saved:
        assert saved.size == (primary.width, primary.height)
