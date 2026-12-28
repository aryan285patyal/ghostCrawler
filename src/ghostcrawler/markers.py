"""The test picture for a Calibration, in physical pixels."""

from collections.abc import Iterator
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass
from gc import collect
from threading import Event, Thread
from typing import TYPE_CHECKING

from ghostcrawler.geometry import Area, Point
from ghostcrawler.screen import ScreenError, area_of, real_screen

if TYPE_CHECKING:
    from PIL import Image


@dataclass(frozen=True)
class Marker:
    label: str
    colour: str
    centre: Point
    """The centre in desktop pixels, including the monitor's offset."""


@dataclass(frozen=True)
class MarkerLayout:
    area: Area
    grid: tuple[Marker, ...]
    checks: tuple[Marker, ...]


@dataclass(frozen=True)
class MarkerScreen:
    layout: MarkerLayout
    closed: Event
    """Set when Esc closes the window or the caller leaves the context."""


_COLOURS = (
    "#e12424", "#f58016", "#edc51b", "#489c27", "#008356", "#009c9c", "#14bce7",
    "#2057d5", "#553eba", "#9326aa", "#ef4893", "#8b4b26", "#354e62",
)


def marker_layout(area: Area) -> MarkerLayout:
    """Use a regular grid for fitting and four off-grid positions for checking."""
    if min(area.width, area.height) < 160:
        raise ScreenError("The monitor is too small to show the calibration Markers")
    grid = [(x, y) for y in (0.125, 0.5, 0.875) for x in (0.125, 0.5, 0.875)]
    checks = [(0.28, 0.26), (0.65, 0.34), (0.35, 0.71), (0.74, 0.62)]
    markers = tuple(
        Marker(
            label, colour,
            Point(area.left + round(x * area.width), area.top + round(y * area.height)),
        )
        for label, colour, (x, y) in zip("ABCDEFGHIJKLM", _COLOURS, grid + checks, strict=True)
    )
    return MarkerLayout(area, markers[:9], markers[9:])


def marker_image(layout: MarkerLayout) -> "Image.Image":
    """Draw the picture at native resolution. Only the circles and letters are visible."""
    from PIL import Image, ImageDraw, ImageFont

    area = layout.area
    picture = Image.new("RGB", (area.width, area.height), "white")
    draw = ImageDraw.Draw(picture)
    radius = round(min(area.width, area.height) * 0.032)
    font = ImageFont.load_default(size=round(radius * 1.4))
    for marker in layout.grid + layout.checks:
        x, y = marker.centre.x - area.left, marker.centre.y - area.top
        draw.circle((x, y), radius, fill=marker.colour)
        draw.text((x + radius * 1.4, y), marker.label, font=font, fill="black", anchor="lm")
    return picture


@contextmanager
def show_markers(monitor: int = 1) -> Iterator[MarkerScreen]:
    """Show one whole monitor until Esc or the end of the context.

    Keep the window responsive while the caller takes a screenshot or waits for a model.
    """
    layout = marker_layout(area_of(monitor, real_screen()))
    screen = MarkerScreen(layout, Event())
    ready: Future[None] = Future()

    def show() -> None:
        try:
            _show_window(screen, ready)
        except BaseException as failure:
            if not ready.done():
                ready.set_exception(failure)
            else:
                raise
        finally:
            # Tk objects can form cycles through their callbacks. Tcl must finish
            # disposing of them on the thread that created the interpreter.
            collect()
            screen.closed.set()

    worker = Thread(target=show, name="Calibration Markers")
    worker.start()
    try:
        ready.result()
        yield screen
    finally:
        screen.closed.set()
        worker.join()


def _show_window(screen: MarkerScreen, ready: Future[None]) -> None:
    import tkinter

    from PIL import ImageTk

    area = screen.layout.area
    root = tkinter.Tk()
    try:
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        # A leading + means an absolute desktop coordinate even if the value is negative.
        root.geometry(f"{area.width}x{area.height}+{area.left}+{area.top}")
        photo = ImageTk.PhotoImage(marker_image(screen.layout), master=root)
        canvas = tkinter.Canvas(root, highlightthickness=0, borderwidth=0)
        canvas.pack(fill="both", expand=True)
        canvas.create_image(0, 0, anchor="nw", image=photo)
        root.bind("<Escape>", lambda _: root.quit())

        def check_close() -> None:
            if screen.closed.is_set():
                root.quit()
            else:
                root.after(25, check_close)

        root.deiconify()
        root.update()
        root.focus_force()
        actual = Area(
            root.winfo_rootx(), root.winfo_rooty(),
            root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height(),
        )
        if actual != area:
            raise ScreenError("The calibration window did not cover the chosen monitor")
        root.after(25, check_close)
        ready.set_result(None)
        root.mainloop()
    finally:
        root.destroy()
