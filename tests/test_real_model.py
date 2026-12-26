"""Asks a real model to find buttons at known places on every monitor.

Run on Windows, with the model's server running: uv run pytest -m real_model -s
GHOSTCRAWLER_TEST_MODEL and GHOSTCRAWLER_TEST_ADDRESS choose another model or server.
"""

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from ghostcrawler import (
    Action,
    ActionResult,
    Area,
    ClickAction,
    FindSettings,
    ModelSettings,
    capture,
    find,
    perform_all,
    target_finder,
)
from ghostcrawler.screen import area_of, real_screen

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


def test_known_buttons_are_found_on_every_monitor() -> None:
    import tkinter  # Not every Python on Linux has it, and this only runs on Windows.

    settings = FindSettings(model=_model())
    wrong = []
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
            print(f"\nMonitor {number}, {area}")
            for name in [*BUTTONS, MISSING]:
                began = time.perf_counter()
                finding = find([f"the {name} button"], monitor=number, settings=settings)
                took = time.perf_counter() - began
                for sighting in finding.sightings:
                    place = sighting.desktop_position
                    good = name != MISSING and place is not None and place in places[name]
                    said = f"{place}, {'on the button' if good else 'WRONG'}"
                    if not good:
                        wrong.append(f"{name} on monitor {number}")
                for nothing in finding.not_found:
                    said = f"not found. {nothing.reason}"
                    if name != MISSING:
                        missed.append(f"{name} on monitor {number}")
                print(f"  {name}: {said} ({took:.1f} s)")
    finally:
        tk.destroy()
    # The worst that can happen, because it could end in a click on the wrong thing.
    assert wrong == []
    assert missed == []


def test_actions_click_the_buttons_they_name_and_stop_at_a_missing_one() -> None:
    import tkinter

    monitors = real_screen().monitors()  # Also makes this process use physical pixels.
    primary = capture(1).area
    assert primary in monitors
    clicked: list[str] = []
    results: list[ActionResult] = []
    actions: list[Action] = [
        ClickAction(find="the Cancel button", duration_s=0.5),
        ClickAction(find=f"the {MISSING} button", duration_s=0.5),
        ClickAction(find="the Search button", duration_s=0.5),
    ]
    tk = tkinter.Tk()
    try:
        # All of the monitor, so that not even a wrong click can land in another window.
        tk.overrideredirect(True)
        tk.attributes("-topmost", True)
        tk.configure(background="#f3f3f3")
        tk.geometry(f"{primary.width}x{primary.height}+{primary.left}+{primary.top}")
        for name, (across, down, colour) in BUTTONS.items():
            button = tkinter.Label(
                tk, text=name, background=colour, foreground="white", font=("Segoe UI", -34)
            )
            # Where the other test has them. How often the model misses is not tested here.
            button.place(
                relx=0.2 + 0.6 * across, rely=0.2 + 0.6 * down, relwidth=1 / 12, relheight=1 / 22
            )
            button.bind("<Button-1>", lambda _, name=name: clicked.append(name))  # type: ignore[misc]
        tk.update()
        time.sleep(0.5)  # Windows draws it slightly later.
        tk.update()
        finder = target_finder(_model())
        worker = threading.Thread(
            target=lambda: results.extend(perform_all(actions, finder=finder)), daemon=True
        )
        worker.start()
        while worker.is_alive():
            tk.update()
            time.sleep(0.01)
        tk.update()
    finally:
        tk.destroy()
    for action, result in zip(actions, results):
        print(f"\n  {action.model_dump(exclude_unset=True)}: {result}")
    assert [result.ok for result in results] == [True, False]
    assert clicked == ["Cancel"]


def test_find_exports_two_clicks_and_run_clicks_the_right_buttons(tmp_path: Path) -> None:
    import tkinter

    from test_real_gui import OwnMouse

    from ghostcrawler.action_file import read_actions
    from ghostcrawler.cli import main

    area = area_of(1, real_screen())
    output = tmp_path / "buttons.yaml"
    root = tkinter.Tk()
    clicked: list[str] = []

    def run_cli(args: list[str], mouse: OwnMouse | None = None) -> int:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(main, args, mouse)
            while not result.done():
                root.update()
                time.sleep(0.01)
            root.update()
        return result.result()

    try:
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(background="#f3f3f3")
        root.geometry(f"{area.width}x{area.height}{area.left:+}{area.top:+}")
        places: list[Area] = []
        names = ("Cancel", "Search")
        width, height = area.width // 5, area.height // 6
        for name in names:
            across, down, colour = BUTTONS[name]
            x, y = int(across * area.width), int(down * area.height)
            button = tkinter.Label(
                root, text=name, background=colour, foreground="white", font=("Segoe UI", -34)
            )
            button.place(x=x, y=y, width=width, height=height)
            button.bind("<Button-1>", lambda _, name=name: clicked.append(name))  # type: ignore[misc]
            places.append(
                Area(area.left + x, area.top + y, area.left + x + width, area.top + y + height)
            )
        root.update()
        time.sleep(0.5)
        root.update()
        model = _model()
        requests = [f"the {name} button" for name in names]
        # Check against the actual button bounds before any real input.
        options = ["--model", model.name, "--address", model.address, "--no-check", "--no-save"]
        assert run_cli(["find", *requests, *options, "--output", str(output), "--as", "click"]) == 0
        actions = read_actions(output.read_bytes())
        assert len(actions) == len(places)
        for action, place in zip(actions, places, strict=True):
            assert isinstance(action, ClickAction) and action.target is not None
            assert action.target in place
        mouse = OwnMouse([os.getpid()])
        assert run_cli(["run", str(output), "--check"], mouse=mouse) == 0
        assert run_cli(["run", str(output)], mouse=mouse) == 0
        root.update()
        assert tuple(clicked) == names
    finally:
        root.destroy()


def _model() -> ModelSettings:
    return ModelSettings(
        name=os.environ.get("GHOSTCRAWLER_TEST_MODEL", "qwen3.5:9b"),
        address=os.environ.get("GHOSTCRAWLER_TEST_ADDRESS", "http://localhost:11434/v1"),
    )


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
