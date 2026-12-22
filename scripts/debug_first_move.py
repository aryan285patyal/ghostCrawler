"""TEMPORARY [DEBUG-m0v3]: why can an instant Move fail to leave its start? Takes about 30 s.

Run on Windows with: uv run python scripts/debug_first_move.py
"""

import ctypes
import platform
import subprocess
import sys
import time
from ctypes import wintypes

from ghostcrawler import Point
from ghostcrawler.windows import WindowsMouseBackend, user32

GIVE_UP_S = 1.5


class CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("pt", wintypes.POINT),
    ]


def cursor_state() -> str:
    info = CURSORINFO(cbSize=ctypes.sizeof(CURSORINFO))
    if not user32.GetCursorInfo(ctypes.byref(info)):
        return "unreadable"
    return {0: "hidden", 1: "showing", 2: "suppressed"}.get(info.flags, str(info.flags))


def place(point: Point) -> None:
    """Put the pointer somewhere without SendInput."""
    user32.SetCursorPos(point.x, point.y)
    time.sleep(0.05)


def trial(mouse: WindowsMouseBackend, target: Point) -> str:
    """One SendInput move, then watch what the pointer does."""
    before, state = mouse.position(), cursor_state()
    began = time.perf_counter()
    mouse.move_to(target)
    sent = time.perf_counter()
    seen: list[str] = []
    last = before
    while (now := time.perf_counter()) - began < GIVE_UP_S:
        position = mouse.position()
        if position != last:
            seen.append(f"{position}@{(now - began) * 1000:.1f}ms")
            last = position
        if position == target:
            break
        time.sleep(0.0005)
    verdict = f"arrived {(now - began) * 1000:6.1f}ms" if last == target else "NEVER ARRIVED  "
    slow = " <-- over 100ms" if last == target and now - began > 0.1 else ""
    return (
        f"{verdict} {before} -> {target} send={(sent - began) * 1000:.1f}ms "
        f"cursor={state} seen={seen[:4]}{slow}"
    )


def main() -> None:
    mouse = WindowsMouseBackend()
    if len(sys.argv) == 3:
        print(trial(mouse, Point(int(sys.argv[1]), int(sys.argv[2]))))
        return

    first = trial(mouse, Point(0, 0))
    primary = next(m for m in mouse.monitors() if Point(0, 0) in m)
    away = Point(primary.width * 3 // 5, primary.height * 7 // 10)
    clip = wintypes.RECT()
    user32.GetClipCursor(ctypes.byref(clip))
    print(platform.platform(), "monitors", [str(m) for m in mouse.monitors()])
    print("dpi", user32.GetDpiForSystem(), "clip", clip.left, clip.top, clip.right, clip.bottom)
    print("\nA. very first input of the run\n  ", first)

    print("\nB. first input of a new process, alternating targets")
    for target in [Point(0, 0), Point(100, 100)] * 3:
        place(away)
        child = [sys.executable, __file__, str(target.x), str(target.y)]
        print("  ", subprocess.run(child, capture_output=True, text=True).stdout.strip())

    print("\nC. same process, back to back")
    for target in [Point(0, 0), Point(100, 100), Point(1, 1)] * 3:
        place(away)
        print("  ", trial(mouse, target))

    print("\nD. after 4 s without input")
    for target in [Point(0, 0), Point(100, 100)]:
        place(away)
        time.sleep(4)
        print("  ", trial(mouse, target))

    print("\nE. no SetCursorPos in between, only SendInput")
    for target in [away, Point(0, 0), away, Point(100, 100)]:
        print("  ", trial(mouse, target))


if __name__ == "__main__":
    main()
