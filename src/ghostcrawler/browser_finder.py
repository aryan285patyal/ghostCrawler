"""Match browser controls and translate their page positions into desktop pixels."""

from collections.abc import Callable
from dataclasses import dataclass
from math import floor, isfinite
from typing import Literal

from ghostcrawler.find import FindError
from ghostcrawler.geometry import Point
from ghostcrawler.looking import Finder, RecheckingFinder
from ghostcrawler.screen import Screen, area_of, real_screen


@dataclass(frozen=True)
class Viewport:
    """The content origin in desktop pixels and the visible size in CSS pixels."""

    origin: Point
    width: float
    height: float
    device_pixel_ratio: float

    def desktop_position(self, centre: tuple[float, float]) -> Point:
        """The browser's ratio includes both display scaling and page zoom."""
        x, y = centre
        ratio = self.device_pixel_ratio
        if not isfinite(ratio) or ratio <= 0:
            raise FindError("The browser did not report a usable pixel scale")
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise FindError("The control is outside the visible part of the page")
        return Point(self.origin.x + floor(x * ratio), self.origin.y + floor(y * ratio))


@dataclass(frozen=True)
class BrowserTarget:
    role: Literal["button", "link"]
    name: str
    centre: tuple[float, float]
    """CSS pixels relative to the top-level viewport, including any frame offset."""
    obstruction: Literal["hidden", "covered"] | None = None
    bounds: tuple[float, float, float, float] | None = None
    """Left, top, right and bottom in CSS pixels relative to the top-level viewport."""
    disabled: bool = False


@dataclass(frozen=True)
class BrowserPage:
    viewport: Viewport
    targets: tuple[BrowserTarget, ...]
    check_window: Callable[[Point], None] | None = None
    title: str = ""
    address: str = ""


def browser_finder(read_page: Callable[[], BrowserPage], screen: Screen | None = None) -> Finder:
    """Read the page afresh on each lookup. Only an unambiguous visible control can be used."""
    def look(description: str, monitor: int | None) -> Point:
        wanted = " ".join(description.casefold().split())
        name, _, role = wanted.rpartition(" ")
        if not name or role not in ("button", "link"):
            raise FindError('Name a button or link, such as "the Search button"')
        monitor_area = area_of(1 if monitor is None else monitor, screen or real_screen())
        page = read_page()
        # "the" can be part of the accessible name. Refuse if both readings match.
        names = {name, name.removeprefix("the ")}
        matches = [
            target for target in page.targets
            if target.role == role and " ".join(target.name.casefold().split()) in names
        ]
        if len(matches) != 1:
            candidates = matches or [target for target in page.targets if target.role == role]
            choices = ", ".join(repr(target.name) for target in candidates) or "none"
            reason = "Several matches" if matches else "No match"
            raise FindError(f"{reason} for {description}. Candidates: {choices}")
        target = matches[0]
        if target.obstruction:
            raise FindError(f"The {target.name} {role} is {target.obstruction}")
        if target.disabled:
            raise FindError(f"The {target.name} {role} is disabled")
        point = page.viewport.desktop_position(target.centre)
        if point not in monitor_area:
            raise FindError("The control is outside the chosen monitor")
        if page.check_window:
            page.check_window(point)
        return point

    return RecheckingFinder(look)
