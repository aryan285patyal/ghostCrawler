"""Runs the checks on the bench page and reports on each."""

import math
import time
import webbrowser
from typing import Literal

from pydantic import BaseModel

from ghostcrawler.actions import Action, ActionResult
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.bench.checks import CHECKS, Check
from ghostcrawler.bench.judging import Finding, PageEvent, Seen
from ghostcrawler.bench.page import BenchError, Page, PageMessage
from ghostcrawler.geometry import Area, Point
from ghostcrawler.perform import perform
from ghostcrawler.stopping import MouseStopped

COUNTDOWN_S = 3.0
"""Time to let go of the mouse. The page mentions it too."""
PAUSE_S = 0.5
"""Time before each check, so that it can be followed by eye."""


class CheckReport(BaseModel):
    name: str
    asks: str
    status: Literal["waiting", "running", "pass", "fail"] = "waiting"
    findings: list[Finding] = []
    action: Action | None = None
    result: ActionResult | None = None
    trail: list[PageEvent] = []
    """Everything the page saw during the check, in page pixels."""


class BenchReport(BaseModel):
    screen: Area
    scale: float
    browser: str
    checks: list[CheckReport]

    @property
    def ok(self) -> bool:
        return all(check.status == "pass" for check in self.checks)


def run_bench(mouse: MouseBackend | None = None) -> BenchReport:
    """Open the page, wait for the user to press Start, and run every check on it.

    Raises BenchError if the page cannot be used, and OSError if the mouse cannot.
    """
    mouse = mouse or real_mouse()
    with Page() as page:
        print(f"Press Start on the page that opens, or open it yourself: {page.url}", flush=True)
        webbrowser.open(page.url)
        page.wait_for_start()
        try:
            return _run_checks(page, mouse)
        except (BenchError, MouseStopped, OSError) as failure:
            page.show({"phase": "stopped", "checks": [], "error": str(failure)})
            time.sleep(PAUSE_S)  # For the page to ask what to show, if it is still there.
            raise


def _run_checks(page: Page, mouse: MouseBackend) -> BenchReport:
    reports = [CheckReport(name=check.name, asks=check.asks) for check in CHECKS]
    page.show({"phase": "running", "checks": reports, "current": None})
    time.sleep(COUNTDOWN_S)
    message = page.catch_up()
    screen = _find_screen(page, message, mouse)

    for number, check in enumerate(CHECKS):
        reports[number] = reports[number].model_copy(update={"status": "running"})
        page.show({"phase": "running", "checks": reports, "current": number})
        time.sleep(PAUSE_S)
        message = page.catch_up()
        _require_full_screen(message, screen)
        reports[number] = _run_check(
            check, reports[number], message, screen, page, mouse
        )

    page.catch_up({"phase": "done", "checks": reports, "current": None})
    return BenchReport(
        screen=screen, scale=message.scale, browser=message.browser, checks=reports
    )


def _run_check(
    check: Check,
    report: CheckReport,
    message: PageMessage,
    screen: Area,
    page: Page,
    mouse: MouseBackend,
) -> CheckReport:
    scale = message.scale
    x, y = message.sections[check.section]
    aim = Point(screen.left + math.floor(x * scale), screen.top + math.floor(y * scale))
    action = check.action(aim)
    start = mouse.position()
    already_seen = len(page.events)

    result = perform(action, mouse)

    page.catch_up()
    trail = page.events[already_seen:]
    seen = Seen(
        events=[_to_physical(event, screen, scale) for event in trail],
        start=start,
        target=action.target or start,
        tolerance=_tolerance(scale),
    )
    findings = check.judge(seen, result)
    return report.model_copy(
        update={
            "status": "pass" if all(finding.ok for finding in findings) else "fail",
            "findings": findings,
            "action": action,
            "result": result,
            "trail": trail,
        }
    )


def _find_screen(page: Page, message: PageMessage, mouse: MouseBackend) -> Area:
    """The monitor the page fills, confirmed by moving the pointer without clicking.

    Without that, clicks could land on another monitor of the same size.
    """
    pointer = mouse.position()
    screen = next((monitor for monitor in mouse.monitors() if pointer in monitor), None)
    if screen is None:
        raise BenchError("The pointer is not on any monitor")
    _require_full_screen(message, screen)
    centre = Point(screen.left + screen.width // 2, screen.top + screen.height // 2)
    # Two points, because the page sees nothing if the pointer is already at the first.
    for point in (centre, Point(centre.x + 50, centre.y + 50)):
        mouse.move_to(point)
        page.catch_up()
    seen = _to_physical(page.events[-1], screen, message.scale) if page.events else None
    off = max(abs(seen.x - point.x), abs(seen.y - point.y)) if seen else math.inf
    if off > _tolerance(message.scale):
        raise BenchError(
            "The page did not see the pointer where it was put. "
            "Leave the pointer on the page's monitor after pressing Start"
        )
    return screen


def _tolerance(scale: float) -> float:
    """The page only sees whole pixels of its own, which are `scale` physical pixels wide."""
    return scale + 1


def _to_physical(event: PageEvent, screen: Area, scale: float) -> PageEvent:
    x, y = screen.left + event.x * scale, screen.top + event.y * scale
    return event.model_copy(update={"x": x, "y": y})


def _require_full_screen(message: PageMessage, screen: Area) -> None:
    """Page positions only convert to physical pixels if the page fills the monitor.

    It also keeps the clicks off everything else.
    """
    width, height = message.width * message.scale, message.height * message.scale
    # Page sizes are whole page pixels, so they can be a few physical pixels short.
    if abs(width - screen.width) > 4 or abs(height - screen.height) > 4 or not message.focused:
        raise BenchError(
            "Stopped, because the page was not full screen and in front "
            f"(page {width:.0f}x{height:.0f}, monitor {screen.width}x{screen.height})"
        )
