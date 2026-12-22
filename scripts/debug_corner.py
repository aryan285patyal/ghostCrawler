"""TEMPORARY [DEBUG-m0v3]: which ways of reaching (0, 0) does Windows accept? Takes about 10 s.

Run on Windows with: uv run python scripts/debug_corner.py
"""

import ctypes
import time
from collections.abc import Callable

from ghostcrawler import Point
from ghostcrawler.windows import INPUT, MOUSEINPUT, WindowsMouseBackend, user32

MOVE, NOCOALESCE, VIRTUALDESK, ABSOLUTE = 0x0001, 0x2000, 0x4000, 0x8000
WHOLE = MOVE | ABSOLUTE | VIRTUALDESK


def send(*moves: tuple[int, int], flags: int = WHOLE) -> None:
    events = (INPUT * len(moves))(
        *(INPUT(type=0, mi=MOUSEINPUT(dx=x, dy=y, dwFlags=flags)) for x, y in moves)
    )
    user32.SendInput(len(moves), events, ctypes.sizeof(INPUT))


def main() -> None:
    mouse = WindowsMouseBackend()
    primary = next(m for m in mouse.monitors() if Point(0, 0) in m)
    width, height = primary.width, primary.height
    away = Point(width * 3 // 5, height * 7 // 10)
    print("screen", width, height, "swap", user32.GetSystemMetrics(23))

    def report(name: str, act: Callable[[], None], start: Point = away) -> None:
        outcomes = []
        for _ in range(3):
            user32.SetCursorPos(start.x, start.y)
            time.sleep(0.03)
            began = mouse.position()
            act()
            time.sleep(0.05)
            end = mouse.position()
            outcomes.append("no move" if end == began else str(end))
        print(f"  {name:34} {' '.join(outcomes)}")

    print("1. pixels along the edges, sent the way GhostCrawler does")
    for x, y in [(0, 0), (1, 0), (0, 1), (2, 0), (0, 2), (100, 0), (0, 100),
                 (width - 1, 0), (0, height - 1), (width - 1, height - 1)]:  # fmt: skip
        report(f"pixel ({x}, {y})", lambda x=x, y=y: mouse.move_to(Point(x, y)))  # type: ignore[misc]

    print("2. raw absolute values")
    px, py = 65536 // width, 65536 // height
    for x, y in [(0, 0), (1, 1), (0, py // 2), (px // 2, 0), (px // 2, py // 2),
                 (px - 1, py - 1), (px // 2, py + py // 2), (px + px // 2, py // 2)]:  # fmt: skip
        report(f"raw ({x}, {y})", lambda x=x, y=y: send((x, y)))  # type: ignore[misc]

    print("3. other ways to (0, 0)")
    raw = (px // 2, py // 2)
    beside = (px + px // 2, py + py // 2)
    report("primary monitor only", lambda: send(raw, flags=MOVE | ABSOLUTE))
    report("no coalescing", lambda: send(raw, flags=WHOLE | NOCOALESCE))
    report("sent twice", lambda: send(raw, raw))
    report("(1, 1) then (0, 0)", lambda: send(beside, raw))
    report("relative -1 -1 from (1, 1)", lambda: send((-1, -1), flags=MOVE), Point(1, 1))
    report("relative -9 -9 from (1, 1)", lambda: send((-9, -9), flags=MOVE), Point(1, 1))
    report("GhostCrawler's way from (1, 1)", lambda: mouse.move_to(Point(0, 0)), Point(1, 1))
    report("SetCursorPos(0, 0)", lambda: user32.SetCursorPos(0, 0))


if __name__ == "__main__":
    main()
