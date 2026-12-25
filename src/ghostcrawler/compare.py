"""Runs vision models over a test set, and counts how well each one finds things."""

import math
import statistics
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, computed_field

from ghostcrawler.find import FindError, FindSettings, find
from ghostcrawler.geometry import Area, Point
from ghostcrawler.model import ModelError, ModelSettings, reply_to
from ghostcrawler.ollama import unload_others
from ghostcrawler.test_set import (
    IMAGE_TYPES,
    Kind,
    Question,
    TestSet,
    TestSetError,
    keep_out_of_git,
    load_test_set,
    write_safely,
)

if TYPE_CHECKING:
    # Not imported when running: loading Pillow would slow down every other command.
    from PIL import Image

FAILURES_IN_A_ROW = 3
"""After this many, a model is not asked the rest. Each one can take as long as the timeout."""

Outcome = Literal["right", "wrong", "not found", "failed"]
"""Right is a position in a box, or none for something missing. Wrong is any other position.
Failed is no reply at all."""


class Answered(BaseModel):
    """What came of asking one model one question."""

    model_config = ConfigDict(frozen=True)

    file: str
    question: Question
    outcome: Outcome
    position: Point | None = None
    from_middle_px: float | None = None
    """How far the position is from the middle of the box, if there is exactly one box."""
    time_s: float
    """How long it took, with the checks."""
    reason: str | None = None
    """Why there is no position."""
    reply: str | None = None


class Counts(BaseModel):
    """How many questions of one kind had each outcome."""

    model_config = ConfigDict(frozen=True)

    right: int = 0
    wrong: int = 0
    not_found: int = 0
    failed: int = 0

    @property
    def answered(self) -> int:
        return self.right + self.wrong + self.not_found


class Summary(BaseModel):
    """Times and distances are None if there is nothing to take them from."""

    model_config = ConfigDict(frozen=True)

    one: Counts
    missing: Counts
    several: Counts
    typical_px: float | None
    """Half of the positions were at most this far from the middle, whether in the box or not."""
    largest_px: float | None
    typical_s: float | None
    longest_s: float | None


class ModelReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    settings: FindSettings
    answers: tuple[Answered, ...] = ()
    """In the order of the test set. Not all of it if the model was given up on."""
    gave_up: str | None = None
    """Why the model was not asked the rest."""
    video_memory_bytes: int | None = None
    """The most that its server used. None if not known."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def summary(self) -> Summary:
        distances = [a.from_middle_px for a in self.answers if a.from_middle_px is not None]
        times = [a.time_s for a in self.answers if a.outcome != "failed"]
        return Summary(
            one=self._counts("one"),
            missing=self._counts("missing"),
            several=self._counts("several"),
            typical_px=statistics.median(distances) if distances else None,
            largest_px=max(distances, default=None),
            typical_s=statistics.median(times) if times else None,
            longest_s=max(times, default=None),
        )

    def _counts(self, kind: Kind) -> Counts:
        outcomes = [each.outcome for each in self.answers if each.question.kind == kind]
        return Counts(
            right=outcomes.count("right"),
            wrong=outcomes.count("wrong"),
            not_found=outcomes.count("not found"),
            failed=outcomes.count("failed"),
        )


class Comparison(BaseModel):
    """Everything that is saved of one run."""

    model_config = ConfigDict(frozen=True)

    started_at: AwareDatetime
    reports: tuple[ModelReport, ...]


def compare(
    folder: Path,
    models: Sequence[FindSettings],
    *,
    tell: Callable[[str], None] = lambda _: None,
    video_memory: Callable[[str], int | None] | None = None,
) -> Iterator[ModelReport]:
    """Ask each model every question of the test set in folder, and give its report when done.

    The whole test set is checked before the first model is asked. A model that fails gets a
    report that says so, and the next one still has its turn. tell is given each step as it
    starts. Raises TestSetError, and OSError.
    """
    test_set = load_test_set(folder)
    _check(folder, test_set)
    for settings in models:
        yield _try(folder, test_set, settings, tell, video_memory or _video_memory)


def save_comparison(folder: Path, comparison: Comparison) -> Path:
    """Save it in the folder of its test set, under the time it started. Replaces an earlier
    save of the same run. Raises TestSetError if git would not ignore it, and OSError."""
    keep_out_of_git(folder)
    results = folder / "results"
    results.mkdir(exist_ok=True)
    file = results / f"{comparison.started_at.astimezone():%Y-%m-%d %H-%M-%S}.json"
    write_safely(file, comparison.model_dump_json(indent=2) + "\n")
    return file


def _check(folder: Path, test_set: TestSet) -> None:
    if not any(marked.questions for marked in test_set.images):
        raise TestSetError(
            f"Nothing is marked in {folder} yet. To do that, run: ghostcrawler model mark"
        )
    for marked in test_set.images:
        image = open_image(folder / marked.file)
        whole = Area(0, 0, image.width, image.height)
        for question in marked.questions:
            for box in question.boxes:
                if box.right > whole.right or box.bottom > whole.bottom:
                    raise TestSetError(
                        f"{marked.file}: the box of {question.description} is outside the image. "
                        "Mark it again if the image was replaced"
                    )


def open_image(file: Path) -> "Image.Image":
    """Raises TestSetError if it is not an image that can be read."""
    from PIL import Image

    if file.suffix.lower() not in IMAGE_TYPES:
        raise TestSetError(f"{file} is not a kind of image that can be used")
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
        raise TestSetError(f"Could not read the image {file}: {broken}") from broken


def _try(
    folder: Path,
    test_set: TestSet,
    settings: FindSettings,
    tell: Callable[[str], None],
    video_memory: Callable[[str], int | None],
) -> ModelReport:
    name = settings.model.name
    answers: list[Answered] = []
    memory: list[int] = []

    def note_memory() -> None:
        # Not while it answers: servers take what they need when they load the model.
        if (used := video_memory(settings.model.address)) is not None:
            memory.append(used)

    def report(gave_up: str | None = None) -> ModelReport:
        return ModelReport(
            settings=settings,
            answers=tuple(answers),
            gave_up=gave_up,
            video_memory_bytes=max(memory, default=None),
        )

    tell(f"{name}: loading")
    unload_others(settings.model)
    try:
        _load(settings.model)
    except ModelError as failure:
        return report(str(failure))
    note_memory()
    total = sum(len(marked.questions) for marked in test_set.images)
    in_a_row = 0
    for marked in test_set.images:
        if not marked.questions:
            continue
        image = open_image(folder / marked.file)
        for question in marked.questions:
            tell(f"{name}: {len(answers) + 1} of {total}, {question.description}")
            answer = _answer(marked.file, image, question, settings)
            answers.append(answer)
            note_memory()
            in_a_row = in_a_row + 1 if answer.outcome == "failed" else 0
            if in_a_row == FAILURES_IN_A_ROW and len(answers) < total:
                return report(f"It failed {in_a_row} times in a row. The last time: {answer.reason}")
    return report()


def _load(settings: ModelSettings) -> None:
    """Have the model answer once, so that no question has to wait until it is loaded."""
    from PIL import Image

    reply_to(Image.new("RGB", (100, 100), "gray"), "What color is this? One word.", settings)


def _answer(
    file: str, image: "Image.Image", question: Question, settings: FindSettings
) -> Answered:
    began = time.perf_counter()
    try:
        result = find([question.description], image=image, settings=settings)
    except (FindError, ModelError) as failure:
        time_s = time.perf_counter() - began
        return Answered(
            file=file, question=question, outcome="failed", time_s=time_s, reason=str(failure)
        )
    time_s = time.perf_counter() - began
    if result.not_found:
        [nothing] = result.not_found
        return Answered(
            file=file,
            question=question,
            outcome="right" if question.kind == "missing" else "not found",
            time_s=time_s,
            reason=nothing.reason,
            reply=nothing.reply,
        )
    [sighting] = result.sightings
    place = sighting.image_position
    return Answered(
        file=file,
        question=question,
        outcome="right" if any(place in box for box in question.boxes) else "wrong",
        position=place,
        from_middle_px=_from_middle(place, question.boxes[0]) if question.kind == "one" else None,
        time_s=time_s,
        reply=sighting.answer.reply,
    )


def _from_middle(place: Point, box: Area) -> float:
    # The right and bottom edges are not part of the box.
    middle = (box.left + box.right - 1) / 2, (box.top + box.bottom - 1) / 2
    return math.dist((place.x, place.y), middle)


def _video_memory(address: str) -> int | None:
    if sys.platform != "win32":
        return None
    from ghostcrawler.windows_video_memory import video_memory_used

    return video_memory_used(address)
