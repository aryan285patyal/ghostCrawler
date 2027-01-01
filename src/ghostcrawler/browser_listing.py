"""A snapshot of the controls on a page, without field contents."""

from datetime import UTC, datetime
from math import ceil, floor
from secrets import token_hex
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ghostcrawler.browser_finder import BrowserPage, BrowserTarget
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Area


class Element(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    name: str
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
    elements = tuple(
        _element(page, target, f"{prefix}-{index}")
        for index, target in enumerate(targets[:limit], 1)
    )
    return ElementListing(
        title=page.title, address=address, taken_at=taken_at,
        elements=elements, omitted=len(targets) - len(elements),
    )


def _element(page: BrowserPage, target: BrowserTarget, identifier: str) -> Element:
    view = page.viewport
    area = None
    state: Literal["visible", "out of sight", "covered", "disabled"] = "out of sight"
    if target.bounds:
        left, top, right, bottom = target.bounds
        if 0 <= target.centre[0] < view.width and 0 <= target.centre[1] < view.height:
            scale = view.device_pixel_ratio
            area = Area(
                view.origin.x + floor(max(0, left) * scale),
                view.origin.y + floor(max(0, top) * scale),
                view.origin.x + ceil(min(view.width, right) * scale),
                view.origin.y + ceil(min(view.height, bottom) * scale),
            )
            state = "covered" if target.obstruction == "covered" else (
                "disabled" if target.disabled else "visible"
            )
    return Element(id=identifier, role=target.role, name=target.name, area=area, state=state)
