"""Finds described things in a screenshot or an image. It never touches the mouse."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel, ConfigDict

from ghostcrawler.actions import Action, ClickAction, MoveAction
from ghostcrawler.geometry import Area, Point
from ghostcrawler.model import ModelAnswer, ModelSettings, NoPositionError, ask, reply_to
from ghostcrawler.notes import say_once
from ghostcrawler.reply import says_yes
from ghostcrawler.screen import Screen, ShownWindow, area_of, capture, real_screen
from ghostcrawler.tunnel import keep_tunnels_open

if TYPE_CHECKING:
    # Not imported when running: loading Pillow would slow down every other command.
    from PIL import Image

CLOSE_UP = (600, 300)
"""The size in pixels of the part of the image that an answer is checked on."""

WIDE_CLOSE_UP = (1200, 600)
"""Shows more of what is around it, which tells apart things that look alike."""

MIDDLE_QUESTION = (
    "Is the thing at the very center of this image {description}? "
    "Look only at what is at the center. Reply with only yes or no."
)
DOT_QUESTION = (
    "Is the yellow dot with a black outline inside {description}? Answer yes only if the dot is "
    "on the thing itself, not beside it. Reply with only yes or no."
)
CLICK_QUESTION = (
    "If I click exactly on the yellow dot, do I click {description}? Reply with only yes or no."
)


class Check(NamedTuple):
    """A question about a close-up, with or without a yellow dot at the position."""

    question: str
    size: tuple[int, int]
    dot: bool


CHECKS = (
    Check(DOT_QUESTION, CLOSE_UP, dot=True),
    Check(MIDDLE_QUESTION, CLOSE_UP, dot=False),
    Check(DOT_QUESTION, WIDE_CLOSE_UP, dot=True),
    Check(CLICK_QUESTION, WIDE_CLOSE_UP, dot=True),
)
"""Each of them turns away some right answers and accepts some wrong ones. The dot notices a near
miss, and the others notice the wrong thing. The pull request for #128 has the measurements."""

YES_NEEDED = 3
"""How many of the checks must say yes."""


class FindError(Exception):
    """Things could not be looked for as asked. The message is shown to the user."""


class FindSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model: ModelSettings = ModelSettings()

    full_size: bool = False
    """Whether to send the model the whole image. Half the size is about three times faster."""

    check: bool = True
    """Whether to ask the model to confirm each answer, with a few questions about close-ups."""


class Sighting(BaseModel):
    """Where a described thing was found in one image. It may not be there any more."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    description: str
    image_position: Point
    """The pixel of the image, counted from its top-left corner."""
    desktop_position: Point | None
    """The pixel of the desktop, which the mouse can use. None if the image's place is not known."""
    monitor: Area | None
    """The monitor that the image shows, if known."""
    window: ShownWindow | None
    """The front window at that position when the screenshot was taken. None for an image file."""
    image_width: int
    image_height: int
    taken_at: AwareDatetime | None
    """When the image was taken, if known."""
    answer: ModelAnswer
    """What the model answered, unconverted."""
    checked: bool
    """Whether enough checks on close-ups confirmed the answer."""


class NotFound(BaseModel):
    """A described thing that was looked for and not found."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    description: str
    reason: str
    reply: str
    """What the model said that led to this."""

    def __str__(self) -> str:
        reply = self.reply or "(nothing)"
        return f"Did not find {self.description}. {self.reason}. It replied: {reply}"


class FindResult(BaseModel):
    """What came of one request. Both parts are in the order asked."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sightings: tuple[Sighting, ...]
    not_found: tuple[NotFound, ...]

    def to_actions(self, kind: Literal["move", "click"] = "move") -> list[Action]:
        """Turn a complete result into Actions at the recorded desktop positions."""
        if kind not in ("move", "click"):
            raise FindError("Choose move or click for the Action type")
        if self.not_found or not self.sightings:
            raise FindError("An Action is needed for every description, but some were not found")
        actions: list[Action] = []
        action = ClickAction if kind == "click" else MoveAction
        for sighting in self.sightings:
            point = sighting.desktop_position
            if point is None or sighting.monitor is None or point not in sighting.monitor:
                raise FindError(
                    f"{sighting.description!r} has no position on its monitor. "
                    "For an image file, add --monitor."
                )
            actions.append(action(x=point.x, y=point.y))
        return actions


def find(
    descriptions: Sequence[str],
    *,
    monitor: int | None = None,
    image: "Image.Image | None" = None,
    taken_at: datetime | None = None,
    settings: FindSettings = FindSettings(),
    screen: Screen | None = None,
) -> FindResult:
    """Look for each described thing in one new screenshot, or in image.

    The screenshot is of the primary monitor unless monitor is given. With an image, monitor says
    which whole monitor it shows, and taken_at when that was.
    Raises FindError if the request makes no sense, ModelError if the model does not reply, and
    ScreenError or OSError as `capture` does.
    """
    result, _ = find_with_image(
        descriptions, monitor=monitor, image=image, taken_at=taken_at, settings=settings, screen=screen
    )
    return result


@say_once()
@keep_tunnels_open()  # Every question goes over the same one.
def find_with_image(
    descriptions: Sequence[str],
    *,
    monitor: int | None = None,
    image: "Image.Image | None" = None,
    taken_at: datetime | None = None,
    settings: FindSettings = FindSettings(),
    screen: Screen | None = None,
) -> tuple[FindResult, "Image.Image"]:
    """Find descriptions and return the full-resolution RGB image used to locate them."""
    if isinstance(descriptions, str):
        raise FindError("Put the descriptions in a list, even if there is only one")
    if taken_at and taken_at.tzinfo is None:
        raise FindError("taken_at needs a time zone")
    if not descriptions or not all(description.strip() for description in descriptions):
        raise FindError("Describe what to find")
    area: Area | None = None
    windows: Sequence[ShownWindow] = ()
    if image is None:
        screen = screen or real_screen()
        screenshot = capture(1 if monitor is None else monitor, screen)
        # Listed now, because finding takes long enough for them to change.
        windows = screen.windows()
        image, area, taken_at = screenshot.image, screenshot.area, datetime.now(UTC)
    elif monitor is not None:
        area = area_of(monitor, screen or real_screen())
        if image.size != (area.width, area.height):
            raise FindError(
                f"The image is {image.width} by {image.height} pixels, but monitor {monitor} is "
                f"{area.width} by {area.height}"
            )
    image = image.convert("RGB")
    sent = image if settings.full_size else _half_size(image)
    sightings: list[Sighting] = []
    not_found: list[NotFound] = []

    def give_up(description: str, reason: str, reply: str) -> None:
        not_found.append(NotFound(description=description, reason=reason, reply=reply))

    for description in descriptions:
        try:
            answer = ask(sent, description, settings.model)
        except NoPositionError as nothing:
            give_up(description, nothing.reason, nothing.reply)
            continue
        place = _pixel(answer, image)
        if place is None:
            give_up(description, "The model pointed outside the image", answer.reply)
            continue
        doubt = _doubt(image, place, description, settings.model) if settings.check else None
        if doubt is not None:
            give_up(description, f"A closer look at {place} did not confirm it", doubt)
            continue
        on_desktop = Point(area.left + place.x, area.top + place.y) if area else None
        sightings.append(
            Sighting(
                description=description,
                image_position=place,
                desktop_position=on_desktop,
                monitor=area,
                window=next((w for w in windows if on_desktop and on_desktop in w.area), None),
                image_width=image.width,
                image_height=image.height,
                taken_at=taken_at,
                answer=answer,
                checked=settings.check,
            )
        )
    return FindResult(sightings=tuple(sightings), not_found=tuple(not_found)), image


def _half_size(image: "Image.Image") -> "Image.Image":
    from PIL import Image

    size = (max(1, image.width // 2), max(1, image.height // 2))
    return image.resize(size, Image.Resampling.LANCZOS)


def _pixel(answer: ModelAnswer, image: "Image.Image") -> Point | None:
    """The pixel of image that the model meant, though it may have been sent a smaller one."""
    if answer.scale == "0-1000":
        width, height = 1000, 1000
        # 1000 is still inside: it is the far edge of the last pixel.
        inside = 0 <= answer.x <= 1000 and 0 <= answer.y <= 1000
    else:
        width, height = answer.image_width, answer.image_height
        inside = 0 <= answer.x < width and 0 <= answer.y < height
    if not inside:
        return None
    return Point(
        min(int(answer.x * image.width / width), image.width - 1),
        min(int(answer.y * image.height / height), image.height - 1),
    )


def _doubt(
    image: "Image.Image", place: Point, description: str, settings: ModelSettings
) -> str | None:
    """The model's last doubt if too few checks confirm that the described thing is at place."""
    confirmed = 0
    doubts: list[str] = []
    for check in CHECKS:
        close_up = _close_up(image, place, check.size)
        if check.dot:
            close_up = _with_dot(close_up)
        reply = reply_to(close_up, check.question.replace("{description}", description), settings)
        if says_yes(reply):
            confirmed += 1
        else:
            doubts.append(reply)
        # The rest could not change it, and each one takes time.
        if confirmed == YES_NEEDED:
            return None
        if len(doubts) > len(CHECKS) - YES_NEEDED:
            return doubts[-1]
    raise AssertionError("one of the two has happened by the last check")


def _close_up(image: "Image.Image", place: Point, size: tuple[int, int]) -> "Image.Image":
    """The part of image with place exactly in its middle, and gray beyond the edges of image."""
    from PIL import Image

    width, height = size
    close_up = Image.new("RGB", size, "gray")
    close_up.paste(image, (width // 2 - place.x, height // 2 - place.y))
    return close_up


def _with_dot(close_up: "Image.Image") -> "Image.Image":
    from PIL import ImageDraw

    dotted = close_up.copy()
    x, y = close_up.width // 2, close_up.height // 2
    ImageDraw.Draw(dotted).ellipse(
        (x - 8, y - 8, x + 8, y + 8), fill="#ffeb00", outline="black", width=3
    )
    return dotted
