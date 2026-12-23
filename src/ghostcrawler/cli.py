"""The `ghostcrawler` command: a thin layer over the Python functions."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, assert_never, get_args

from pydantic import ValidationError

from ghostcrawler.actions import Action, ActionResult, ClickAction, HoldAction, MoveAction
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.figures import FIGURE_CHOICES
from ghostcrawler.geometry import Point
from ghostcrawler.model import AnswerScale, ModelError, ModelSettings, ask
from ghostcrawler.perform import ActionError, check_targets, perform, perform_all
from ghostcrawler.screen import Screen, ScreenError, capture
from ghostcrawler.settings import Button, MouseSettings, Speed
from ghostcrawler.settings_file import (
    NAME_PREFIX,
    SettingsFileError,
    load_settings,
    reset_settings,
    save_setting,
    settings_path,
)
from ghostcrawler.stopping import MouseStopped
from ghostcrawler.validation import explain

SAVED_FIRST = "Settings that you have saved replace the defaults shown here."
STOPPED = 3
"""The exit code when the user takes the mouse back. Failures are 1 and wrong options are 2."""


def main(
    argv: Sequence[str] | None = None,
    mouse: MouseBackend | None = None,
    screen: Screen | None = None,
) -> int:
    args = _parser().parse_args(argv)
    if args.section == "bench":
        return _bench(mouse, args.output)
    if args.section == "run":
        return _run(args.file, args.check, args.json, mouse)
    if args.section == "settings":
        return _settings(args)
    if args.section == "screen":
        return _capture(args.monitor, args.output, screen)
    if args.section == "model":
        return _ask(args, screen)
    if args.command == "position":
        return _position(mouse)
    try:
        if args.command == "hold":
            hold = HoldAction(button=args.button, hold_s=args.hold_s, **_wait_fields(args))
            return _perform(hold, mouse)
        if args.command == "click":
            click = ClickAction(
                button=args.button,
                click_hold_s=args.click_hold,
                **_path_fields(args),
                **_wait_fields(args),
            )
            return _perform(click, mouse)
        move = MoveAction(hold=args.hold, **_path_fields(args), **_wait_fields(args))
    except ValidationError as invalid:
        return _fail(explain(invalid))
    if args.command == "preview":
        return _preview(Point(args.start_x, args.start_y), move, args.output)
    return _perform(move, mouse)


def _wait_fields(args: argparse.Namespace) -> dict[str, Any]:
    return {"wait_before_s": args.wait_before, "wait_after_s": args.wait_after}


def _path_fields(args: argparse.Namespace) -> dict[str, Any]:
    """The fields of every Action that can move the pointer."""
    return {
        "x": args.x,
        "y": args.y,
        "duration_s": args.duration,
        "speed": args.speed,
        "curve_std": args.curve,
        "jitter_std_px": args.jitter,
        "jitter_spacing_px": args.jitter_spacing,
        "figure": args.figure,
        "figure_size_px": args.figure_size,
        "figure_at": args.figure_at,
        "seed": args.seed,
    }


def _bench(mouse: MouseBackend | None, output: Path | None) -> int:
    from ghostcrawler.bench import BenchError, run_bench

    try:
        report = run_bench(mouse)
    except MouseStopped as stop:
        return _stopped(f"Stopped: {stop}")
    except KeyboardInterrupt:
        return _fail("Stopped")
    except (BenchError, OSError) as failure:
        return _fail(str(failure))
    for check in report.checks:
        print(f"{check.status.upper()}  {check.name}")
        for ok, detail in check.findings:
            print(f"      {'' if ok else 'WRONG: '}{detail}")
    passed = sum(check.status == "pass" for check in report.checks)
    print(f"{passed} of {len(report.checks)} checks passed")
    if output:
        try:
            output.write_text(report.model_dump_json(indent=1), encoding="utf-8")
        except OSError as failure:
            return _fail(str(failure))
        print(f"Saved {output.resolve()}")
    return 0 if report.ok else 1


def _run(file: str, check: bool, as_json: bool, mouse: MouseBackend | None) -> int:
    from ghostcrawler.action_file import ActionFileError, read_actions

    number = 0
    started = False
    try:
        actions = read_actions(sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes())
        settings = load_settings()
        if check:
            return _check(actions, mouse)
        started = True
        for number, result in enumerate(perform_all(actions, mouse, settings), start=1):
            if as_json:
                print(result.model_dump_json(), flush=True)
            elif result.ok:
                print(f"{number}. {_describe(actions[number - 1], result)}", flush=True)
            if not result.ok:
                return _fail(f"Action {number} failed: {result.error}")
    except MouseStopped as stop:
        return _stopped(f"Stopped during Action {number + 1}: {stop}")
    except (ActionFileError, ActionError, OSError, SettingsFileError) as problem:
        return _fail(str(problem))
    except KeyboardInterrupt:
        return _fail(f"Stopped during Action {number + 1}" if started else "Stopped")
    return 0


def _capture(monitor: int, output: Path, screen: Screen | None) -> int:
    try:
        screenshot = capture(monitor, screen)
        screenshot.image.save(output, "PNG")
    except (ScreenError, OSError) as failure:
        return _fail(str(failure))
    print(f"Saved {output.resolve()}")
    print(f"It shows {screenshot.area} of the desktop")
    return 0


def _ask(args: argparse.Namespace, screen: Screen | None) -> int:
    from PIL import Image  # Loaded only when needed, because it is slow.

    try:
        options = {name: getattr(args, name) for name in ModelSettings.model_fields}
        given = {name: value for name, value in options.items() if value is not None}
        settings = ModelSettings(**given)
        if args.image:
            with Image.open(args.image) as image:
                answer = ask(image, args.description, settings)
        else:
            answer = ask(capture(args.monitor, screen).image, args.description, settings)
    except ValidationError as invalid:
        return _fail(explain(invalid))
    except KeyboardInterrupt:
        return _fail("Stopped")
    except (ModelError, ScreenError, OSError) as failure:
        return _fail(str(failure))
    if args.json:
        # Only plain characters, because Windows cannot pipe every other one.
        print(json.dumps(answer.model_dump()))
    else:
        meaning = {
            "0-1000": "on a scale of 0 to 1000 across the image",
            "pixels": "in pixels of the image",
        }[answer.scale]
        print(f"{answer.x} {answer.y} {meaning}")
    return 0


def _check(actions: Sequence[Action], mouse: MouseBackend | None) -> int:
    try:
        mouse = mouse or real_mouse()
    except OSError as failure:
        print(f"Could not check that the targets are on a monitor: {failure}", file=sys.stderr)
    else:
        check_targets(actions, mouse)
    print(f"No mistakes found in {len(actions)} Action{'' if len(actions) == 1 else 's'}")
    return 0


def _settings(args: argparse.Namespace) -> int:
    try:
        if args.command == "set":
            settings = save_setting(args.name, args.value)
            print(f"Saved {args.name} = {_shown(settings, args.name.removeprefix(NAME_PREFIX))}")
        elif args.command == "reset":
            reset_settings()
            print("Every setting is back to its default")
        else:
            _show_settings(load_settings())
    except SettingsFileError as problem:
        return _fail(str(problem))
    return 0


def _show_settings(settings: MouseSettings) -> None:
    path = settings_path()
    print(f"{path}{'' if path.exists() else ' (nothing saved yet)'}")
    for name in MouseSettings.model_fields:
        source = "saved" if name in settings.model_fields_set else "default"
        print(f"{NAME_PREFIX + name:<24}{_shown(settings, name):<12}{source}")


def _shown(settings: MouseSettings, name: str) -> str:
    return str(getattr(settings, name)).removesuffix(".0")


def _position(mouse: MouseBackend | None) -> int:
    try:
        position = (mouse or real_mouse()).position()
    except OSError as failure:
        return _fail(str(failure))
    print(position.x, position.y)
    return 0


def _preview(start: Point, action: MoveAction, output: Path) -> int:
    # Loaded only when needed: importing Pillow would slow down every other command.
    from ghostcrawler.preview import PreviewError, save_preview

    try:
        save_preview(start, action, output, load_settings())
    except (PreviewError, OSError, SettingsFileError) as failure:
        return _fail(str(failure))
    print(f"Saved {output.resolve()}")
    return 0


def _perform(action: Action, mouse: MouseBackend | None) -> int:
    try:
        result = perform(action, mouse, load_settings())
    except SettingsFileError as problem:
        return _fail(str(problem))
    except MouseStopped as stop:
        return _stopped(f"Stopped: {stop}")
    except KeyboardInterrupt:
        return _fail("Stopped")
    if result.error is not None:
        return _fail(result.error)
    print(_describe(action, result))
    return 0


def _describe(action: Action, result: ActionResult) -> str:
    match action:
        case MoveAction():
            holding = f" holding {action.hold}" if action.hold else ""
            return f"Moved from {result.start} to {result.end}{holding}"
        case ClickAction():
            return f"Clicked {action.button} at {result.end}"
        case HoldAction():
            return f"Held {action.button} at {result.end} for {action.hold_s:g} seconds"
        case _:
            assert_never(action)


def _fail(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 1


def _stopped(message: str) -> int:
    print(message, file=sys.stderr)
    return STOPPED


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ghostcrawler")
    sections = parser.add_subparsers(dest="section", required=True)
    bench = sections.add_parser(
        "bench",
        help="confirm that Moves, Clicks and Holds work, using a web page that watches the mouse",
        description="Opens a web page and carries out checks on it with the real mouse. "
        "The exit code is 0 only if every check passes.",
    )
    bench.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="also save everything the page recorded as JSON, replacing any file there",
    )
    run = sections.add_parser(
        "run",
        help="carry out the Actions listed in a file, in order",
        description="The whole file is checked before anything moves. "
        "A failure stops the run there, and so does pressing Esc or moving the mouse yourself.",
    )
    run.add_argument(
        "file", metavar="FILE", help="YAML or JSON with a list called actions; - reads piped input"
    )
    modes = run.add_mutually_exclusive_group()
    modes.add_argument(
        "--check", action="store_true", help="only look for mistakes, without moving anything"
    )
    modes.add_argument(
        "--json", action="store_true", help="print each result as a line of JSON, for programs"
    )
    settings = sections.add_parser(
        "settings", help="keep your own mouse settings, so that they need not be typed each time"
    )
    changes = settings.add_subparsers(dest="command", required=True)
    changes.add_parser("show", help="print every setting, and where the saved ones are kept")
    setting = changes.add_parser(
        "set",
        help="save one setting",
        description="An option such as --duration still beats a saved setting, for that run only.",
    )
    setting.add_argument("name", metavar="NAME", help="such as mouse.duration_s")
    setting.add_argument("value", metavar="VALUE")
    changes.add_parser("reset", help="go back to the defaults")
    screen = sections.add_parser("screen", help="take a picture of the screen")
    capturing = screen.add_subparsers(dest="command", required=True).add_parser(
        "capture",
        help="save a screenshot of one whole monitor",
        description="Saves a PNG with one pixel for each physical pixel of the monitor.",
    )
    capturing.add_argument(
        "--monitor",
        type=int,
        default=1,
        metavar="N",
        help="1 is the primary monitor, and the others follow from left to right "
        "(default: %(default)s)",
    )
    capturing.add_argument(
        "--output",
        type=Path,
        default=Path("screenshot.png"),
        metavar="FILE",
        help="where to save the picture, replacing any there (default: %(default)s)",
    )
    _add_model_section(sections)
    mouse = sections.add_parser(
        "mouse",
        help="read and move the mouse pointer",
        description="Press Esc or move the mouse yourself to stop a command that is using it.",
    )
    commands = mouse.add_subparsers(dest="command", required=True)
    commands.add_parser("position", help="print the pointer's coordinates")
    move = commands.add_parser(
        "move",
        help="move the pointer to a coordinate",
        description="Coordinates are physical pixels from the primary monitor's top-left. "
        "Monitors to its left or above have negative coordinates.",
    )
    move.add_argument("x", type=int, metavar="X")
    move.add_argument("y", type=int, metavar="Y")
    move.add_argument(
        "--hold",
        choices=get_args(Button),
        help="keep a button pressed for the whole Move, to drag something or select text",
    )
    _add_duration_option(move)
    _add_path_options(move)
    click = commands.add_parser(
        "click",
        help="click where the pointer is, or move to a coordinate and click there",
        description="With X and Y, moves there first, like `mouse move`.",
    )
    click.add_argument("x", type=int, metavar="X", nargs="?")
    click.add_argument("y", type=int, metavar="Y", nargs="?")
    _add_button_option(click)
    click.add_argument(
        "--click-hold",
        type=float,
        metavar="SECONDS",
        help="time between press and release; some apps ignore a click that is too quick "
        f"(default: {MouseSettings().click_hold_s})",
    )
    _add_duration_option(click)
    _add_path_options(click)
    hold = commands.add_parser(
        "hold",
        help="keep a button pressed where the pointer is, then release it",
        description="To keep a button pressed during a Move, use `mouse move X Y --hold left`.",
    )
    _add_button_option(hold)
    hold.add_argument(
        "--for",
        dest="hold_s",
        type=float,
        required=True,
        metavar="SECONDS",
        help="how long to keep the button pressed",
    )
    for command in (move, click, hold):
        _add_wait_options(command)
    preview = commands.add_parser(
        "preview",
        help="save a picture of sample paths without moving the pointer",
        description="Draws several paths from (X1, Y1) to (X2, Y2) at actual size.",
    )
    for name, label in [("start_x", "X1"), ("start_y", "Y1"), ("x", "X2"), ("y", "Y2")]:
        preview.add_argument(name, type=int, metavar=label)
    preview.add_argument(
        "--output",
        type=Path,
        default=Path("preview.png"),
        metavar="FILE",
        help="where to save the picture, replacing any there (default: %(default)s)",
    )
    for command in (move, click, hold, preview):
        command.epilog = SAVED_FIRST
    preview.set_defaults(duration=None, hold=None, wait_before=None, wait_after=None)
    _add_path_options(preview)
    return parser


def _add_model_section(sections: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    defaults = ModelSettings()
    model = sections.add_parser("model", help="try the AI model that looks at the screen")
    asking = model.add_subparsers(dest="command", required=True).add_parser(
        "ask",
        help="ask the model where something is, and print the numbers it answers",
        description="Prints the model's own numbers, which are not a position for the mouse yet. "
        "Nothing is moved or clicked.",
    )
    asking.add_argument(
        "description", metavar="DESCRIPTION", help='what to find, such as "the Search button"'
    )
    source = asking.add_mutually_exclusive_group()
    source.add_argument(
        "--image", type=Path, metavar="FILE", help="look in this image instead of a new screenshot"
    )
    source.add_argument(
        "--monitor",
        type=int,
        default=1,
        metavar="N",
        help="which monitor to take a screenshot of (default: %(default)s, the primary one)",
    )
    asking.add_argument(
        "--address",
        metavar="URL",
        help=f"where the model server is listening (default: {defaults.address}, Ollama)",
    )
    asking.add_argument(
        "--allow-remote",
        action="store_true",
        default=None,
        help="allow a model that is not on this PC, which will be sent the image",
    )
    asking.add_argument(
        "--model",
        dest="name",
        metavar="NAME",
        help=f"which model to use (default: {defaults.name})",
    )
    asking.add_argument(
        "--answer-scale",
        choices=get_args(AnswerScale),
        help="what the model's numbers mean: 0 to 1000 across the image, or its pixels "
        f"(default: {defaults.answer_scale})",
    )
    asking.add_argument(
        "--prompt",
        metavar="TEXT",
        help="the question, with {description} where the thing to find goes, "
        "and {scale} where the answer scale is explained",
    )
    asking.add_argument(
        "--timeout",
        dest="timeout_s",
        type=float,
        metavar="SECONDS",
        help=f"how long the model may take to answer (default: {defaults.timeout_s:g})",
    )
    asking.add_argument(
        "--json", action="store_true", help="print everything about the answer, for programs"
    )


def _add_button_option(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--button",
        choices=get_args(Button),
        default="left",
        help="left is the main button, even if you have swapped them (default: %(default)s)",
    )


def _add_wait_options(command: argparse.ArgumentParser) -> None:
    defaults = MouseSettings()
    command.add_argument(
        "--wait-before",
        type=float,
        metavar="SECONDS",
        help=f"how long to wait before starting (default: {defaults.wait_before_s:g})",
    )
    command.add_argument(
        "--wait-after",
        type=float,
        metavar="SECONDS",
        help=f"how long to wait after finishing (default: {defaults.wait_after_s:g})",
    )


def _add_duration_option(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--duration",
        type=float,
        metavar="SECONDS",
        help="how long the Move takes; 0 goes straight there "
        f"(default: {MouseSettings().duration_s})",
    )


def _add_path_options(command: argparse.ArgumentParser) -> None:
    defaults = MouseSettings()
    command.add_argument(
        "--speed",
        choices=get_args(Speed),
        help="natural speeds up and slows down as a hand does; constant does not "
        f"(default: {defaults.speed})",
    )
    command.add_argument(
        "--curve",
        type=float,
        metavar="FRACTION",
        help="how far the path typically bows to one side, as a fraction of its length; "
        f"0 turns it off (default: {defaults.curve_std:g})",
    )
    command.add_argument(
        "--jitter",
        type=float,
        metavar="PIXELS",
        help="how far the path typically wanders to either side; 0 turns Jitter off "
        f"(default: {defaults.jitter_std_px:g})",
    )
    command.add_argument(
        "--jitter-spacing",
        type=float,
        metavar="PIXELS",
        help="distance between random offsets; larger is a gentler wander, smaller is shakier "
        f"(default: {defaults.jitter_spacing_px:g})",
    )
    command.add_argument(
        "--figure",
        choices=FIGURE_CHOICES,
        help=f"a shape to trace part-way, before carrying on (default: {defaults.figure})",
    )
    command.add_argument(
        "--figure-size",
        type=float,
        metavar="PIXELS",
        help=f"how wide the Figure is (default: {defaults.figure_size_px:g})",
    )
    command.add_argument(
        "--figure-at",
        type=float,
        metavar="FRACTION",
        help="how far along to trace the Figure, from 0 to 1 (default: random, 0.2 to 0.8)",
    )
    command.add_argument(
        "--seed", type=int, metavar="NUMBER", help="repeat the same random path every time"
    )
