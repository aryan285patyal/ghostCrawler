"""The `ghostcrawler find` command, and the options of every command that asks a model."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from ghostcrawler.find import FindError, FindResult, FindSettings, find
from ghostcrawler.model import AnswerScale, ModelError, ModelSettings
from ghostcrawler.screen import Screen, ScreenError
from ghostcrawler.validation import explain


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
    options = {name: getattr(args, name) for name in ModelSettings.model_fields}
    return ModelSettings(**{name: value for name, value in options.items() if value is not None})


def run_find(args: argparse.Namespace, screen: Screen | None) -> int:
    try:
        settings = FindSettings(
            model=model_settings(args), full_size=args.full_size, check=not args.no_check
        )
        finding = _find(args, settings, screen)
    except ValidationError as invalid:
        return _fail(explain(invalid))
    except KeyboardInterrupt:
        return _fail("Stopped")
    except (FindError, ModelError, ScreenError, OSError) as failure:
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


def _find(args: argparse.Namespace, settings: FindSettings, screen: Screen | None) -> FindResult:
    if args.image is None:
        return find(args.descriptions, monitor=args.monitor, settings=settings, screen=screen)
    from PIL import Image  # Loaded only when needed, because it is slow.

    try:
        with Image.open(args.image) as file:
            image = file.convert("RGB")
    except (SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as broken:
        raise FindError(f"Could not read the image {args.image}: {broken}") from broken
    return find(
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
