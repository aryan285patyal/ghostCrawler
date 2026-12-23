"""Asks a real model to find buttons at known places on every monitor.

Run on Windows, with the model's server running: uv run pytest -m real_model -s
GHOSTCRAWLER_TEST_MODEL and GHOSTCRAWLER_TEST_ADDRESS choose another model or server.
"""

import os
import sys
import time
from typing import TYPE_CHECKING

import pytest

from ghostcrawler import Area, ModelSettings, NoPositionError, Point, ask, capture
from ghostcrawler.screen import real_screen

if TYPE_CHECKING:
    import tkinter

pytestmark = [
    pytest.mark.real_model,
    pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows screen"),
]

# Where each button's top-left corner is in the window, and its colour.
BUTTONS = {
    "Search": (0.70, 0.12, "#1565c0"),
    "Cancel": (0.08, 0.78, "#b71c1c"),
    "Sign in": (0.42, 0.45, "#0b7a3b"),
}
MISSING = "Upload resume"


def test_the_model_finds_known_buttons_on_every_monitor() -> None:
    import tkinter  # Not every Python on Linux has it, and this only runs on Windows.

    settings = ModelSettings(
        name=os.environ.get("GHOSTCRAWLER_TEST_MODEL", "qwen3.5:9b"),
        address=os.environ.get("GHOSTCRAWLER_TEST_ADDRESS", "http://localhost:11434/v1"),
    )
    missed = []
    # First, because it makes this process use physical pixels, and so the window too.
    monitors = len(real_screen().monitors())
    tk = tkinter.Tk()
    try:
        tk.overrideredirect(True)
        tk.attributes("-topmost", True)
        tk.configure(background="#f3f3f3")
        for number in range(1, monitors + 1):
            area = capture(number).area
            places = _show_buttons(tk, area)
            image = capture(number).image
            print(f"\nMonitor {number}, {area}")
            for name in [*BUTTONS, MISSING]:
                began = time.perf_counter()
                try:
                    answer = ask(image, f"the {name} button", settings)
                except NoPositionError as none:
                    found, said = None, none.reply
                else:
                    said = f"{answer.x} {answer.y}"
                    found = Point(
                        area.left + round(answer.x / 1000 * area.width),
                        area.top + round(answer.y / 1000 * area.height),
                    )
                took = time.perf_counter() - began
                if name == MISSING:
                    # Not a failure: whether models notice this is measured, not promised.
                    verdict = "good, it is not there" if found is None else "WRONG, it is not there"
                elif found and found in places[name]:
                    verdict = "on the button"
                else:
                    verdict = f"MISSED, it is at {places[name]}"
                    missed.append(f"{name} on monitor {number}")
                print(f"  {name}: {said} -> {found}, {verdict} ({took:.1f} s)")
    finally:
        tk.destroy()
    assert missed == []


def _show_buttons(tk: "tkinter.Tk", monitor: Area) -> dict[str, Area]:
    """Put the window on a monitor, sized to suit it. Gives each button's place on the desktop."""
    import tkinter

    for old in tk.winfo_children():
        old.destroy()
    width, height = monitor.width * 6 // 10, monitor.height * 6 // 10
    left, top = monitor.left + monitor.width // 5, monitor.top + monitor.height // 5
    tk.geometry(f"{width}x{height}+{left}+{top}")
    button_width, button_height = monitor.width // 12, monitor.height // 22
    places = {}
    for name, (across, down, colour) in BUTTONS.items():
        x, y = int(across * width), int(down * height)
        # A negative font size is in pixels, so display scaling does not change it.
        font = ("Segoe UI", -button_height // 2)
        button = tkinter.Label(tk, text=name, background=colour, foreground="white", font=font)
        button.place(x=x, y=y, width=button_width, height=button_height)
        places[name] = Area(left + x, top + y, left + x + button_width, top + y + button_height)
    tk.update()
    time.sleep(0.5)  # Windows draws it slightly later.
    tk.update()
    return places
