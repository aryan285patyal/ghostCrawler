"""The `ghostcrawler` command: a thin layer over `perform`."""

import argparse
import sys
from collections.abc import Sequence

from pydantic import ValidationError

from ghostcrawler.actions import MoveAction
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.perform import perform
from ghostcrawler.settings import MouseSettings


def main(argv: Sequence[str] | None = None, mouse: MouseBackend | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "position":
        return _position(mouse)
    try:
        action = MoveAction(x=args.x, y=args.y, duration_s=args.duration)
    except ValidationError as invalid:
        return _fail(_explain(invalid))
    return _perform(action, mouse)


def _position(mouse: MouseBackend | None) -> int:
    try:
        position = (mouse or real_mouse()).position()
    except OSError as failure:
        return _fail(str(failure))
    print(position.x, position.y)
    return 0


def _perform(action: MoveAction, mouse: MouseBackend | None) -> int:
    result = perform(action, mouse)
    if result.error is not None:
        return _fail(result.error)
    print(f"Moved from {result.start} to {result.end}")
    return 0


def _explain(invalid: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, problem['loc']))}: {problem['msg']}" for problem in invalid.errors()
    )


def _fail(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ghostcrawler")
    sections = parser.add_subparsers(dest="section", required=True)
    mouse = sections.add_parser("mouse", help="read and move the mouse pointer")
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
        "--duration",
        type=float,
        metavar="SECONDS",
        help="how long the Move takes; 0 goes straight there "
        f"(default: {MouseSettings().duration_s})",
    )
    return parser
