"""The `ghostcrawler` command: a thin layer over the Python functions."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from importlib.util import find_spec
from io import TextIOWrapper
from pathlib import Path
from typing import Any, assert_never, get_args

from pydantic import ValidationError

from ghostcrawler.actions import (
    Action,
    ActionResult,
    ClickAction,
    CloseAction,
    HoldAction,
    MoveAction,
    OpenAction,
    PressAction,
    SwitchAction,
    TypeAction,
    to_find,
)
from ghostcrawler.app_names import list_apps
from ghostcrawler.apps import AppsBackend
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.cli_compare import add_compare_commands, run_compare, run_mark
from ghostcrawler.cli_vision import add_find_section, add_model_options, model_settings, run_find
from ghostcrawler.figures import FIGURE_CHOICES
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Point
from ghostcrawler.keyboard import KeyboardBackend
from ghostcrawler.list_check import check_list
from ghostcrawler.looking import target_finder
from ghostcrawler.model import ModelError, ask
from ghostcrawler.notes import hear_notes
from ghostcrawler.open_with import shown
from ghostcrawler.perform import ActionError, check_targets, perform, perform_all
from ghostcrawler.screen import Screen, ScreenError, capture
from ghostcrawler.settings import AppsSettings, Button, KeyboardSettings, MouseSettings, Speed
from ghostcrawler.settings_file import (
    SettingsFileError,
    list_settings,
    load_apps_settings,
    load_keyboard_settings,
    load_settings,
    reset_settings,
    save_setting,
    settings_path,
)
from ghostcrawler.stopping import MouseStopped
from ghostcrawler.validation import explain
from ghostcrawler.window_size import Size, read_size
from ghostcrawler.working_window import WorkingWindow

SAVED_FIRST = "Settings that you have saved replace the defaults shown here."
STOPPED = 3
"""The exit code when the user takes the mouse back. Failures are 1 and wrong options are 2."""


def main(
    argv: Sequence[str] | None = None,
    mouse: MouseBackend | None = None,
    screen: Screen | None = None,
    keyboard: KeyboardBackend | None = None,
    apps: AppsBackend | None = None,
) -> int:
    if isinstance(sys.stdout, TextIOWrapper):
        # Show what the terminal has no character for as a code, instead of failing.
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = _parser()
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        # An address without quotes can end up here, and may have a sign-in code in it.
        if args.section == "app":
            parser.error("There is more than was expected. Put quotes around each value")
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    if args.section == "bench":
        return _bench(mouse, keyboard, args.output)
    if args.section == "gui":
        return _gui(mouse, screen, keyboard, apps)
    if args.section == "run":
        return _run(args, mouse, keyboard, screen, apps)
    if args.section == "browser":
        from ghostcrawler.chrome import chrome_finder, open_chrome

        try:
            if args.command == "open":
                open_chrome(args.address)
            elif args.command == "list":
                from ghostcrawler.browser_listing import list_elements

                listing = list_elements(limit=args.limit)
                if args.json:
                    print(listing.model_dump_json(ensure_ascii=True))
                else:
                    print(f"{listing.taken_at.isoformat()} {listing.title!r} ({listing.address!r})")
                    for element in listing.elements:
                        flags = ""
                        if element.checked is not None:
                            flags += f" checked={element.checked}"
                        if element.selected is not None:
                            flags += f" selected={element.selected}"
                        print(
                            f"{element.id} {element.role!r} {element.name!r} "
                            f"{element.state}{flags} {element.area or ''} {element.context!r}"
                        )
                    if listing.omitted:
                        print(f"{listing.omitted} more elements omitted")
            else:
                print(chrome_finder(screen)(args.description, args.monitor))
        except (FindError, ScreenError, OSError) as failure:
            return _fail(str(failure))
        return 0
    if args.section == "app" and args.command == "list":
        return _list_apps(args.search, apps)
    if args.section == "settings":
        return _settings(args)
    if args.section == "screen":
        return _capture(args.monitor, args.output, screen)
    if args.section == "find":
        return _telling_notes(run_find, args, screen)
    if args.section == "model":
        if args.command == "mark":
            return run_mark(args.folder)
        if args.command == "compare":
            return run_compare(args)
        return _telling_notes(_ask, args, screen)
    if args.command == "position":
        return _position(mouse)
    try:
        if args.section == "app" and args.command == "open":
            opening = OpenAction(
                app=args.app,
                profile=args.profile,
                with_=args.with_,
                size=args.size,
                timeout_s=args.timeout,
            )
            return _perform(opening, mouse, apps=apps)
        if args.section == "app" and args.command == "close":
            return _close(SwitchAction(app=args.app, title=args.title), mouse, apps)
        if args.section == "app":
            switching = SwitchAction(app=args.app, title=args.title, size=args.size)
            return _perform(switching, mouse, apps=apps)
        if args.section == "keyboard":
            if args.command == "press":
                pressing = PressAction(keys=args.keys, times=args.times, **_wait_fields(args))
                return _perform(pressing, mouse, keyboard)
            if len(args.text) > 1:
                return _fail("Put quotes around the text")
            text = _piped_text() if args.text == ["-"] else args.text[0]
            typing = TypeAction(
                text=text, words_per_minute=args.speed, gap_variation=args.variation,
                seed=args.seed, typos=args.typos, **_wait_fields(args),
            )
            return _perform(typing, mouse, keyboard)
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
    except UnicodeDecodeError:
        return _fail("The piped text is not UTF-8")
    if args.command == "preview":
        return _preview(Point(args.start_x, args.start_y), move, args.output)
    return _perform(move, mouse)


def _telling_notes(
    command: Callable[[argparse.Namespace, Screen | None], int],
    args: argparse.Namespace,
    screen: Screen | None,
) -> int:
    with hear_notes() as notes:
        code = command(args, screen)
    for note in notes:
        print(f"Note: {note}", file=sys.stderr)
    return code


def _piped_text() -> str:
    """What another program sent, without the line end that programs add after it."""
    text = sys.stdin.buffer.read().decode("utf-8-sig")
    return text.removesuffix("\n").removesuffix("\r")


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


def _bench(
    mouse: MouseBackend | None, keyboard: KeyboardBackend | None, output: Path | None
) -> int:
    from ghostcrawler.bench import BenchError, run_bench

    try:
        report = run_bench(mouse, keyboard)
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


def _gui(
    mouse: MouseBackend | None,
    screen: Screen | None,
    keyboard: KeyboardBackend | None,
    apps: AppsBackend | None,
) -> int:
    if find_spec("PySide6") is None:
        return _fail("The GUI is not installed. To install it, run: uv sync --extra gui")
    from ghostcrawler.gui.window import open_gui

    try:
        return open_gui(mouse, screen, keyboard, apps)
    except OSError as failure:
        return _fail(str(failure))


def _run(
    args: argparse.Namespace,
    mouse: MouseBackend | None,
    keyboard: KeyboardBackend | None,
    screen: Screen | None,
    apps: AppsBackend | None,
) -> int:
    from ghostcrawler.action_file import ActionFileError, read_actions

    number = 0
    started = False
    try:
        piped = args.file == "-"
        actions = read_actions(sys.stdin.buffer.read() if piped else Path(args.file).read_bytes())
        settings, keyboard_settings = load_settings(), load_keyboard_settings()
        apps_settings = load_apps_settings()
        if args.chrome:
            from ghostcrawler.chrome import chrome_finder

            finder = chrome_finder(screen)
        else:
            finder = target_finder(model_settings(args), screen)
        if args.check:
            return _check(actions, mouse, apps)
        started = True
        results = perform_all(
            actions, mouse, settings, keyboard, keyboard_settings, finder, apps, apps_settings
        )
        for number, result in enumerate(results, start=1):
            if args.json:
                print(result.model_dump_json(ensure_ascii=True), flush=True)
            elif result.ok:
                print(f"{number}. {_describe(actions[number - 1], result)}", flush=True)
            if not result.ok:
                return _fail(f"Action {number} failed: {result.error}")
    except MouseStopped as stop:
        return _stopped(f"Stopped during Action {number + 1}: {stop}")
    except ValidationError as invalid:
        return _fail(explain(invalid))
    except (ActionFileError, ActionError, OSError, SettingsFileError) as problem:
        return _fail(str(problem))
    except KeyboardInterrupt:
        return _fail(f"Stopped during Action {number + 1}" if started else "Stopped")
    return 0


def _list_apps(search: str, apps: AppsBackend | None) -> int:
    try:
        found = list_apps(search, apps)
    except OSError as failure:
        return _fail(str(failure))
    if search and not found:
        return _fail(f'No App has "{search}" in its name')
    for app in found:
        print(app.name)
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
        settings = model_settings(args)
        if args.image:
            with Image.open(args.image) as image:
                answer = ask(image, args.description, settings)
        else:
            answer = ask(capture(args.monitor, screen).image, args.description, settings)
    except ValidationError as invalid:
        return _fail(explain(invalid))
    except KeyboardInterrupt:
        return _fail("Stopped")
    except (ModelError, ScreenError, SettingsFileError, OSError) as failure:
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


def _check(
    actions: Sequence[Action], mouse: MouseBackend | None, apps: AppsBackend | None
) -> int:
    try:
        mouse = mouse or real_mouse()
    except OSError as failure:
        print(f"Could not check that the targets are on a monitor: {failure}", file=sys.stderr)
    else:
        check_targets(actions, mouse)
    try:
        check_list(actions, WorkingWindow(apps))
    except OSError as failure:
        print(f"Could not check the Apps: {failure}", file=sys.stderr)
    for number, action in enumerate(actions, start=1):
        if wanted := to_find(action):
            description, monitor = wanted
            where = f"monitor {monitor}" if monitor else "the primary monitor"
            print(f"Action {number} will look for {description} on {where}")
    print(f"No mistakes found in {len(actions)} Action{'' if len(actions) == 1 else 's'}")
    return 0


def _settings(args: argparse.Namespace) -> int:
    try:
        if args.command == "set":
            save_setting(args.name, args.value)
            value = next(shown.value for shown in list_settings() if shown.name == args.name)
            print(f"Saved {args.name} = {value}")
        elif args.command == "reset":
            reset_settings()
            print("Every setting is back to its default")
        else:
            _show_settings()
    except SettingsFileError as problem:
        return _fail(str(problem))
    return 0


def _show_settings() -> None:
    settings = list_settings()
    path = settings_path()
    print(f"{path}{'' if path.exists() else ' (nothing saved yet)'}")
    for name, value, saved in settings:
        print(f"{name:<27}{value:<11} {'saved' if saved else 'default'}")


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


def _perform(
    action: Action,
    mouse: MouseBackend | None,
    keyboard: KeyboardBackend | None = None,
    apps: AppsBackend | None = None,
) -> int:
    try:
        settings, keyboard_settings = load_settings(), load_keyboard_settings()
        result = perform(
            action,
            mouse,
            settings,
            keyboard,
            keyboard_settings,
            apps=apps,
            apps_settings=load_apps_settings(),
        )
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


def _close(switch: SwitchAction, mouse: MouseBackend | None, apps: AppsBackend | None) -> int:
    """Close the window that a Switch goes to."""
    try:
        for result in perform_all([switch, CloseAction()], mouse, apps=apps):
            if result.error is not None:
                return _fail(result.error)
    except (ActionError, OSError) as problem:
        # The cause is the reason without "Action 1", which nobody typed.
        return _fail(str(problem.__cause__ or problem))
    except MouseStopped as stop:
        return _stopped(f"Stopped: {stop}")
    except KeyboardInterrupt:
        return _fail("Stopped")
    print(f"Closed the window of {switch.app}")
    return 0


def _describe(action: Action, result: ActionResult) -> str:
    match action:
        case MoveAction():
            holding = f" holding {action.hold}" if action.hold else ""
            return f"Moved from {result.start} to {result.end}{holding}{_found(action, result.note)}"
        case ClickAction():
            return f"Clicked {action.button} at {result.end}{_found(action, result.note)}"
        case HoldAction():
            return f"Held {action.button} at {result.end} for {action.hold_s:g} seconds"
        case TypeAction():
            count = result.typed_characters
            return f"Typed {count} character{'' if count == 1 else 's'}"
        case PressAction():
            repeated = f" {action.times} times" if action.times > 1 else ""
            return f"Pressed {action.keys}{repeated}"
        case OpenAction():
            given = "" if action.with_ is None else f" with {shown(action.with_)}"
            return f"Opened {action.app}{given}{f'. {result.note}' if result.note else ''}"
        case SwitchAction():
            return f"Switched to {action.app}"
        case CloseAction():
            return "Closed the window"
        case _:
            assert_never(action)


def _found(action: MoveAction | ClickAction, note: str | None) -> str:
    return "" if action.find is None else f", on {action.find}{f'. {note}' if note else ''}"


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
        help="confirm that the mouse and keyboard work, using a web page that watches them",
        description="Opens a web page and carries out checks on it with the real mouse and keyboard. "
        "The exit code is 0 only if every check passes.",
    )
    bench.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="also save everything the page recorded as JSON, replacing any file there",
    )
    sections.add_parser(
        "gui",
        help="open a window for building and running Actions, settings, screenshots and the Bench",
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
    run.add_argument(
        "--chrome", action="store_true", help="find buttons and links in GhostCrawler's Chrome"
    )
    browser = sections.add_parser("browser", help="use a separate Chrome profile without AI")
    commands = browser.add_subparsers(dest="command", required=True)
    opening = commands.add_parser("open", help="start Chrome with a local debugging port")
    opening.add_argument("address")
    listing = commands.add_parser("list", help="list the controls in GhostCrawler's Chrome")
    listing.add_argument("--json", action="store_true", help="print one JSON listing")
    listing.add_argument("--limit", type=int, default=100, help="maximum number of controls (1–500)")
    finding = commands.add_parser("find", help="print the desktop position of a button or link")
    finding.add_argument("description")
    finding.add_argument("--monitor", type=int)
    modes = run.add_mutually_exclusive_group()
    modes.add_argument(
        "--check", action="store_true", help="only look for mistakes, without moving anything"
    )
    modes.add_argument(
        "--json", action="store_true", help="print each result as a line of JSON, for programs"
    )
    add_model_options(
        run.add_argument_group("the AI model, for Actions that say what to find instead of x and y")
    )
    app = sections.add_parser("app", help="see which Apps are on this PC, and use their windows")
    app_commands = app.add_subparsers(dest="command", required=True)
    listing = app_commands.add_parser("list", help="print the names of the Apps in the Start menu")
    listing.add_argument(
        "search",
        metavar="TEXT",
        nargs="?",
        default="",
        help="only list names that contain this; capitals do not matter",
    )
    opening = app_commands.add_parser(
        "open",
        help="start an App in a new window, and wait until it can be used",
        description="In a file for `run`, the Actions after an Open are carried out in its window. "
        "An App that allows only one window gives that one.",
        epilog=SAVED_FIRST,
    )
    opening.add_argument(
        "app",
        metavar="APP",
        help="its name in the Start menu, or its location if several Apps have that name",
    )
    opening.add_argument(
        "--profile", metavar="NAME", help="for Chrome and Edge: a profile, as the browser shows it"
    )
    opening.add_argument(
        "--with",
        dest="with_",
        metavar="VALUE",
        help="what to open in it: a web address, or the full path of a file; in quotes",
    )
    opening.add_argument(
        "--timeout",
        type=float,
        metavar="SECONDS",
        help="how long to wait for the window before giving up "
        f"(default: {AppsSettings().open_timeout_s:g})",
    )
    _add_size_option(opening)
    switching = app_commands.add_parser(
        "switch",
        help="bring a window that is already open to the front",
        description="In a file for `run`, the Actions after a Switch are carried out in its window.",
    )
    closing = app_commands.add_parser(
        "close",
        help="close a window that is open, as its X button does",
        description="Only that window closes, and never by force. If the App asks something, such "
        "as whether to save changes, the question is left for you.",
    )
    for command in (switching, closing):
        command.add_argument(
            "app",
            metavar="APP",
            help="its name in the Start menu, or its location if several Apps have that name",
        )
        command.add_argument(
            "--title",
            metavar="TEXT",
            help="part of the window's title, to choose between several; capitals do not matter",
        )
    _add_size_option(switching)
    settings = sections.add_parser(
        "settings", help="keep your own settings, so that they need not be typed each time"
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
    add_find_section(sections)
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
    keyboard = sections.add_parser(
        "keyboard",
        help="type text or press a key or shortcut",
        description="Press Esc or move the mouse yourself to stop keyboard input.",
    )
    keys = keyboard.add_subparsers(dest="command", required=True)
    typing = keys.add_parser(
        "type",
        help="type text into the window that is in front",
        description="The window in front is usually the terminal this is run from, so use "
        "--wait-before to have time to switch to another. Typing stops if a different window "
        "comes to the front. Put options before a text that starts with a dash, and -- just "
        "before it.",
        epilog=SAVED_FIRST,
        add_help=False,  # Its -h would swallow a text such as "-hello".
        usage="ghostcrawler keyboard type [--speed WPM] [--variation NUMBER] [--seed NUMBER] "
        "[--typos RATE] [--wait-before SECONDS] "
        "[--wait-after SECONDS] TEXT",
    )
    typing.add_argument("--help", action="help", help="show this help message and exit")
    typing.add_argument(
        "text",
        nargs="+",  # So that missing quotes are explained without repeating the text.
        metavar="TEXT",
        help="in quotes; a line break presses Enter; - reads piped text, which keeps it out of the "
        "command history",
    )
    typing.add_argument(
        "--speed",
        type=float,
        metavar="WPM",
        help="words per minute, counting five characters as a word "
        f"(default: {KeyboardSettings().words_per_minute:g})",
    )
    typing.add_argument(
        "--variation", type=float, metavar="NUMBER",
        help="unevenness of the gaps, from 0 (steady) to 1 "
        f"(default: {KeyboardSettings().gap_variation:g})",
    )
    typing.add_argument(
        "--typos", type=float, metavar="RATE",
        help=f"mistyped letters per 100, corrected with Backspace (default: {KeyboardSettings().typos:g}). "
        "Use 0 for passwords and fields that react to each key",
    )
    typing.add_argument("--seed", type=int, metavar="NUMBER", help="repeat the timing and typos")
    _add_wait_options(typing)
    pressing = keys.add_parser("press", help="press a key or shortcut into the window in front")
    pressing.add_argument("keys", help="key names joined by +, such as ctrl+s")
    pressing.add_argument("--times", type=int, default=1, help="repeat the whole press")
    _add_wait_options(pressing)
    for command in (move, click, hold, preview):
        command.epilog = SAVED_FIRST
    preview.set_defaults(duration=None, hold=None, wait_before=None, wait_after=None)
    _add_path_options(preview)
    return parser


def _add_model_section(sections: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    model = sections.add_parser("model", help="try the AI model that looks at the screen")
    commands = model.add_subparsers(dest="command", required=True)
    asking = commands.add_parser(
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
    add_model_options(asking)
    asking.add_argument(
        "--json", action="store_true", help="print everything about the answer, for programs"
    )
    add_compare_commands(commands)


def _size(text: str) -> Size:
    try:
        return read_size(text)
    except ValueError as problem:
        raise argparse.ArgumentTypeError(str(problem)) from None


def _add_size_option(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--size",
        type=_size,
        metavar="SIZE",
        help="maximised, or a width and height in physical pixels, such as 1280x800; without it "
        "the window stays as it is",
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
