"""The `ghostcrawler model mark` and `ghostcrawler model compare` commands."""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from ghostcrawler.cli_vision import add_model_options, model_settings
from ghostcrawler.compare import Comparison, Counts, ModelReport, compare, save_comparison
from ghostcrawler.find import FindSettings
from ghostcrawler.model import AnswerScale, ModelSettings
from ghostcrawler.test_set import TestSetError, keep_out_of_git
from ghostcrawler.validation import explain


def add_compare_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    marking = commands.add_parser(
        "mark",
        help="mark things in screenshots, to compare models on",
        description="Opens a window with each screenshot in a folder, where you draw a box around "
        "each thing that a model should find.",
    )
    marking.add_argument(
        "folder", type=Path, metavar="FOLDER", help="a folder used only for test screenshots"
    )
    comparing = commands.add_parser(
        "compare",
        help="see which model finds the most in your marked screenshots",
        description="Asks each model to find everything you marked, and prints how many it got "
        "right. Nothing is moved or clicked. The details are saved in the folder.",
    )
    comparing.add_argument(
        "folder", type=Path, metavar="FOLDER", help="the folder you marked the screenshots in"
    )
    add_model_options(comparing, several=True)
    comparing.add_argument(
        "--full-size",
        action="store_true",
        help="send the models the whole image instead of half the size, which is slower",
    )
    comparing.add_argument(
        "--no-check",
        action="store_true",
        help="do not ask the models to confirm each answer, to see what they say first",
    )


def run_mark(folder: Path) -> int:
    if find_spec("PySide6") is None:
        return _fail("The GUI is not installed. To install it, run: uv sync --extra gui")
    from ghostcrawler.gui.marking import open_marking

    try:
        return open_marking(folder)
    except (TestSetError, OSError) as failure:
        return _fail(str(failure))


def run_compare(args: argparse.Namespace) -> int:
    reports: list[ModelReport] = []
    saved: Path | None = None
    stopped = False
    try:
        models = [
            FindSettings(model=model, full_size=args.full_size, check=not args.no_check)
            for model in _models(args)
        ]
        if args.folder.is_dir():
            keep_out_of_git(args.folder)  # Now, and not after an hour of asking.
        started_at = datetime.now(UTC)
        try:
            for report in compare(args.folder, models, tell=_tell):
                reports.append(report)
                # After each one, so that nothing later can lose it.
                comparison = Comparison(started_at=started_at, reports=tuple(reports))
                saved = save_comparison(args.folder, comparison)
        except KeyboardInterrupt:
            stopped = True
    except ValidationError as invalid:
        return _fail(explain(invalid))
    except (TestSetError, OSError) as failure:
        return _fail(str(failure))
    if reports:
        print(_table(reports))
        for report in reports:
            if report.gave_up:
                _fail(f"{report.settings.model.name}: {report.gave_up}")
        print(f"Saved {saved}")
    if stopped:
        return _fail("Stopped. The model that was being asked is left out")
    return 1 if any(report.gave_up for report in reports) else 0


def _models(args: argparse.Namespace) -> list[ModelSettings]:
    """One for each --model, which can end with an answer scale of its own."""
    models = []
    for text in args.name or [None]:
        options = vars(args) | {"name": text}
        name, equals, scale = (text or "").rpartition("=")
        if equals and scale in get_args(AnswerScale):
            options |= {"name": name, "answer_scale": scale}
        models.append(model_settings(argparse.Namespace(**options)))
    return models


def _table(reports: Sequence[ModelReport]) -> str:
    rows = [["", *(report.settings.model.name for report in reports)]]

    def add(title: str, cells: list[str]) -> None:
        rows.append([title, *cells])

    summaries = [report.summary for report in reports]
    ones = [summary.one for summary in summaries]
    missing = [summary.missing for summary in summaries]
    several = [summary.several for summary in summaries]
    add("One match: found", [_share(each.right, each) for each in ones])
    add("  pointed elsewhere", [_share(each.wrong, each) for each in ones])
    add("  not found", [_share(each.not_found, each) for each in ones])
    add("  from the middle", [_range(s.typical_px, s.largest_px, "px", 0) for s in summaries])
    add("Missing: pointed anyway", [_share(each.wrong, each) for each in missing])
    add("Several: found one", [_share(each.right, each) for each in several])
    add("  pointed elsewhere", [_share(each.wrong, each) for each in several])
    add("  not found", [_share(each.not_found, each) for each in several])
    failures = [s.one.failed + s.missing.failed + s.several.failed for s in summaries]
    add("Failed to answer", [str(each) for each in failures])
    add("Time for each", [_range(s.typical_s, s.longest_s, "s", 1) for s in summaries])
    add("Video memory", [_gigabytes(report.video_memory_bytes) for report in reports])
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    )


def _share(count: int, counts: Counts) -> str:
    return f"{count} of {counts.answered}" if counts.answered else "-"


def _range(typical: float | None, most: float | None, unit: str, digits: int) -> str:
    if typical is None or most is None:
        return "-"
    return f"{typical:.{digits}f} {unit}, at most {most:.{digits}f} {unit}"


def _gigabytes(count: int | None) -> str:
    return "not known" if count is None else f"{count / 1e9:.1f} GB"


def _tell(step: str) -> None:
    print(step, file=sys.stderr, flush=True)


def _fail(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 1
