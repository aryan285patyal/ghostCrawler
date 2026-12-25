"""A folder of screenshots with marked boxes, to try vision models on.

It keeps itself out of git, because screenshots can show private things.
"""

import os
import subprocess
from collections import Counter
from pathlib import Path
from typing import Annotated, ClassVar, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError, model_validator

from ghostcrawler.geometry import Area
from ghostcrawler.validation import explain

FILE_NAME = "test-set.json"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

Kind = Literal["one", "missing", "several"]
"""How many things in the image match the description."""


class TestSetError(Exception):
    """The test set cannot be used. The message is shown to the user."""

    __test__ = False  # It is not a pytest test.


def _something(description: str) -> str:
    if not description.strip():
        raise ValueError("say what to find")
    return description


def _name_only(file: str) -> str:
    # A path could lead out of the folder, to where git does not ignore the image.
    if not file or file != Path(file).name or set(file) & set('/\\:'):
        raise ValueError("must be the name of a file in the folder itself")
    return file


class Question(BaseModel):
    """Something to look for in one image, and every place where it is right to find it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    description: Annotated[str, AfterValidator(_something)]
    boxes: tuple[Area, ...]
    """In pixels of the image. None at all means that it is not in the image."""

    @model_validator(mode="after")
    def _has_real_boxes(self) -> Self:
        if any(box.width < 1 or box.height < 1 or min(box.left, box.top) < 0 for box in self.boxes):
            raise ValueError("a box must be inside the image, and at least one pixel in size")
        return self

    @property
    def kind(self) -> Kind:
        return "missing" if not self.boxes else "one" if len(self.boxes) == 1 else "several"


class MarkedImage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    file: Annotated[str, AfterValidator(_name_only)]
    questions: tuple[Question, ...]

    @model_validator(mode="after")
    def _asks_once(self) -> Self:
        for description, times in Counter(each.description for each in self.questions).items():
            if times > 1:
                raise ValueError(f"{description} is there {times} times")
        return self


class TestSet(BaseModel):
    __test__: ClassVar[bool] = False  # It is not a pytest test.

    model_config = ConfigDict(extra="forbid", frozen=True)

    images: tuple[MarkedImage, ...] = ()

    @model_validator(mode="after")
    def _lists_once(self) -> Self:
        for file, times in Counter(each.file.lower() for each in self.images).items():
            if times > 1:
                raise ValueError(f"{file} is there {times} times")
        return self


def load_test_set(folder: Path) -> TestSet:
    """The marked images of a folder, or none if nothing is marked yet.

    Raises TestSetError if there are mistakes in it, and OSError if it cannot be read.
    """
    if not folder.is_dir():
        raise TestSetError(f"There is no folder {folder}")
    try:
        text = (folder / FILE_NAME).read_bytes()
    except FileNotFoundError:
        return TestSet()
    try:
        return TestSet.model_validate_json(text)
    except ValidationError as invalid:
        raise TestSetError(f"{folder / FILE_NAME} has mistakes: {explain(invalid)}") from invalid


def save_test_set(folder: Path, test_set: TestSet) -> None:
    """Raises TestSetError if the folder cannot be kept out of git, and OSError."""
    keep_out_of_git(folder)
    write_safely(folder / FILE_NAME, test_set.model_dump_json(indent=2) + "\n")


def write_safely(file: Path, text: str) -> None:
    """Replace the file in one go, so that a crash cannot leave half of it."""
    unfinished = file.with_name(file.name + ".new")
    unfinished.write_text(text, encoding="utf-8")
    os.replace(unfinished, file)


def images_in(folder: Path) -> list[str]:
    return sorted(each.name for each in folder.iterdir() if each.suffix.lower() in IMAGE_TYPES)


def keep_out_of_git(folder: Path) -> None:
    """Make git ignore everything in the folder, if it does not already.

    Raises TestSetError for a folder that has other uses, where that would hide the user's work.
    """
    if tracked := _in_git(folder):
        raise TestSetError(
            f"Use a folder only for a test set. In {folder}, {tracked[0]} is already in git"
        )
    ignored = folder / ".gitignore"
    if ignored.exists():
        rules = ignored.read_text(encoding="utf-8", errors="replace").splitlines()
        # A line with ! makes an exception.
        if "*" in rules and not any(rule.startswith("!") for rule in rules):
            return
    elif not (folder / ".git").exists():
        ignored.write_text("# Screenshots can show private things.\n*\n", encoding="utf-8")
        return
    raise TestSetError(
        f"Use a folder only for a test set. {folder} has its own git settings, "
        "so its images could be added to git by accident"
    )


def _in_git(folder: Path) -> list[str]:
    """The files in the folder that git already has. Ignoring them would do nothing."""
    try:
        listed = subprocess.run(
            ["git", "-C", str(folder), "ls-files", "-z"], capture_output=True, check=False
        )
    except OSError:
        return []  # Without git, nothing can be added to it.
    return listed.stdout.decode(errors="replace").split("\0")[:-1]
