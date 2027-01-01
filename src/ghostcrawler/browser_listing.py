"""A snapshot of the controls on a page, without field contents."""

from datetime import UTC, datetime
from collections import Counter
from secrets import token_hex
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ghostcrawler.browser_finder import BrowserPage, BrowserTarget, CoveredByWindow
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Area, Point


class Element(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    name: str
    context: str
    area: Area | None
    state: Literal["visible", "out of sight", "covered", "disabled"]


class ElementListing(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    address: str
    taken_at: AwareDatetime
    elements: tuple[Element, ...]
    omitted: int = Field(ge=0)


def list_elements(*, limit: int = 100) -> ElementListing:
    """List controls in GhostCrawler's Chrome. IDs are local to this snapshot."""
    from ghostcrawler.chrome import read_browser_page

    if not 1 <= limit <= 500:
        raise FindError("The element limit must be between 1 and 500")
    page = read_browser_page()
    taken_at = datetime.now(UTC)
    url = urlsplit(page.address)
    address = url._replace(netloc=url.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()
    targets = [target for target in page.targets if target.obstruction != "hidden"]
    prefix = token_hex(4)
    totals = Counter((target.role, target.name) for target in targets)
    seen: Counter[tuple[str, str]] = Counter()
    elements = []
    for index, target in enumerate(targets[:limit], 1):
        key = (target.role, target.name)
        seen[key] += 1
        context = target.context
        if totals[key] > 1:
            occurrence = f"{seen[key]} of {totals[key]}"
            context = f"{context}, {occurrence}" if context else occurrence
        elements.append(_element(page, target, f"{prefix}-{index}", context))
    return ElementListing(
        title=page.title, address=address, taken_at=taken_at,
        elements=tuple(elements), omitted=len(targets) - len(elements),
    )


def _element(page: BrowserPage, target: BrowserTarget, identifier: str, context: str) -> Element:
    view = page.viewport
    area = view.desktop_area(target.bounds) if target.bounds else None
    state: Literal["visible", "out of sight", "covered", "disabled"] = "out of sight"
    if area:
        state = "covered" if target.obstruction == "covered" else (
            "disabled" if target.disabled else "visible"
        )
        if page.check_window:
            try:
                page.check_window(Point(
                    (area.left + area.right) // 2, (area.top + area.bottom) // 2
                ))
            except CoveredByWindow:
                state = "covered"
    return Element(
        id=identifier, role=target.role, name=target.name, area=area, state=state, context=context
    )
