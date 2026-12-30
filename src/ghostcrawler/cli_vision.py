"""The `ghostcrawler find` command, and the options of every command that asks a model."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, get_args

from pydantic import ValidationError

from ghostcrawler.action_file import ActionFileError, write_actions
from ghostcrawler.find import FindError, FindResult, FindSettings, find_with_image
from ghostcrawler.find_record import save_find_record
from ghostcrawler.image_file import ImageFileError, open_image
from ghostcrawler.model import NO_SSH, AnswerScale, ModelError, ModelSettings
from ghostcrawler.screen import Screen, ScreenError
from ghostcrawler.settings_file import SettingsFileError, load_model_settings
from ghostcrawler.validation import explain

if TYPE_CHECKING:
    from PIL import Image


def add_find_section(sections: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    finding = sections.add_parser(
        "find",
        help="find described things on the screen, and print where they are",
        description="Takes one screenshot, asks an AI model where each described thing is, and "
        "prints the positions in desktop pixels. Nothing is moved or clicked. The exit code is 0 "
        "only if everything was found.",
    )
    finding.add_argument(
        "descriptions",
        nargs="+",
        metavar="DESCRIPTION",
        help='what to find, each in quotes, such as "the Search button"',
    )
    finding.add_argument(
        "--monitor",
        type=int,
        metavar="N",
        help="which monitor to take a screenshot of (default: 1, the primary one); with --image, "
        "which whole monitor the image shows",
    )
    finding.add_argument(
        "--image",
        type=Path,
        metavar="FILE",
        help="look in this image instead of a new screenshot; without --monitor, positions are in "
        "pixels of the image",
    )
    finding.add_argument(
        "--full-size",
        action="store_true",
        help="send the model the whole image instead of half the size, which is slower",
    )
    finding.add_argument(
        "--no-check",
        action="store_true",
        help="do not ask the model to confirm each answer, which is faster but lets mistakes through",
    )
    add_model_options(finding)
    finding.add_argument("--json", action="store_true", help="print everything, for programs")
    finding.add_argument("--no-save", action="store_true", help="skip saving the image and Sightings")
    finding.add_argument("--output", type=Path, metavar="FILE", help="save all Sightings as YAML")
    finding.add_argument(
        "--as", dest="action_kind", choices=("move", "click"), default="move",
        help="which Actions to save with --output (default: move)",
    )


def add_model_options(command: argparse._ActionsContainer, several: bool = False) -> None:
    """The options that `model_settings` reads. With several, name is a list."""
    defaults = ModelSettings()
    command.add_argument(
        "--address",
        metavar="URL",
        help=f"where the model server is listening (default: {defaults.address}, Ollama)",
    )
    command.add_argument(
        "--allow-remote",
        action="store_true",
        default=None,
        help="allow a model that is not on this PC, which will be sent the image",
    )
    command.add_argument(
        "--ssh-host",
        metavar="HOST",
        help="use the model server on this computer, through SSH; the address is then as that "
        "computer sees it, and none turns this off (default: the saved one)",
    )
    command.add_argument(
        "--fall-back",
        action=argparse.BooleanOptionalAction,
        help="use the same model in Ollama on this PC if the SSH host or its model cannot be used",
    )
    if several:
        command.add_argument(
            "--model",
            dest="name",
            action="append",
            metavar="NAME[=SCALE]",
            help="a model to use, once for each; add =pixels or =0-1000 for one that answers on "
            f"another scale than the rest (default: {defaults.name})",
        )
    else:
        command.add_argument(
            "--model",
            dest="name",
            metavar="NAME",
            help=f"which model to use (default: {defaults.name})",
        )
    command.add_argument(
        "--answer-scale",
        choices=get_args(AnswerScale),
        help="what the model's numbers mean: 0 to 1000 across the image, or its pixels "
        f"(default: {defaults.answer_scale})",
    )
    command.add_argument(
        "--prompt",
        metavar="TEXT",
        help="the question, with {description} where the thing to find goes, "
        "and {scale} where the answer scale is explained",
    )
    command.add_argument(
        "--timeout",
        dest="timeout_s",
        type=float,
        metavar="SECONDS",
        help=f"how long the model may take to answer (default: {defaults.timeout_s:g})",
    )


def model_settings(args: argparse.Namespace) -> ModelSettings:
    """The saved settings, with what was given on the command line in their place."""
    options = {name: getattr(args, name) for name in ModelSettings.model_fields}
    given = {name: value for name, value in options.items() if value is not None}
    if "address" in given:
        given.setdefault("ssh_host", NO_SSH)  # On its own, it is one that this PC can reach.
    saved = load_model_settings()
    kept = saved.model_dump(exclude_unset=True)
    if given.get("name", saved.name) != saved.name:
        kept.pop("answer_scale", None)  # Each model has its own.
    return ModelSettings(**kept | given)


def run_find(args: argparse.Namespace, screen: Screen | None) -> int:
    try:
        if args.output is not None and args.image is not None and args.monitor is None:
            raise FindError("Add --monitor to use --output with an image file")
        settings = FindSettings(
            model=model_settings(args), full_size=args.full_size, check=not args.no_check
        )
        finding, image = _find(args, settings, screen)
        if not args.no_save:
            folder = save_find_record(args.descriptions, finding, image)
            print(f"Saved Sightings to {folder}", file=sys.stderr)
        if args.output is not None and not finding.not_found:
            contents = write_actions(
                finding.to_actions(args.action_kind),
                [sighting.description for sighting in finding.sightings],
            )
            _save_output(args.output, contents)
    except ValidationError as invalid:
        return _fail(explain(invalid))
    except KeyboardInterrupt:
        return _fail("Stopped")
    except (
        ActionFileError, FindError, ImageFileError, ModelError, ScreenError, SettingsFileError, OSError
    ) as failure:
        return _fail(str(failure))
    if args.json:
        # Only plain characters, because Windows cannot pipe every other one.
        print(json.dumps(finding.model_dump(mode="json")))
    else:
        for sighting in finding.sightings:
            place = sighting.desktop_position or f"{sighting.image_position} in the image"
            print(f"{sighting.description}: {place}")
        for missing in finding.not_found:
            _fail(str(missing))
    return 1 if finding.not_found else 0


def _save_output(path: Path, contents: str) -> None:
    path = path.resolve()
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, suffix=".new", delete=False
    ) as unfinished:
        temporary = Path(unfinished.name)
        try:
            unfinished.write(contents)
            unfinished.close()
            temporary.replace(path)
        finally:
            unfinished.close()
            temporary.unlink(missing_ok=True)


def _find(
    args: argparse.Namespace, settings: FindSettings, screen: Screen | None
) -> tuple[FindResult, "Image.Image"]:
    if args.image is None:
        return find_with_image(
            args.descriptions, monitor=args.monitor, settings=settings, screen=screen
        )
    image = open_image(args.image)
    return find_with_image(
        args.descriptions,
        monitor=args.monitor,
        image=image,
        taken_at=datetime.fromtimestamp(args.image.stat().st_mtime, UTC),
        settings=settings,
        screen=screen,
    )


def _fail(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 1
