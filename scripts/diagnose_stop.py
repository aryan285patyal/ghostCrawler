"""Temporary: shows what Windows reports while a real hand presses Esc and moves the mouse.

Run with: uv run python scripts/diagnose_stop.py
It only counts Esc presses and mouse movement. No other key is looked at, and nothing is saved.
"""

import ctypes
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import ghostcrawler
from ghostcrawler import MouseStopped, MoveAction, Point, perform
from ghostcrawler import windows as gw
from ghostcrawler.backend import real_mouse

ESC = 0x1B
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [
    wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class KeyEvent(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD)]


class MouseEvent(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("data", wintypes.DWORD), ("flags", wintypes.DWORD)]


seen = {"esc real": 0, "esc injected": 0, "moves real": 0, "moves injected": 0, "px real": 0}


@HOOKPROC
def on_key(code: int, message: int, address: int) -> int:
    if code == 0 and message in (0x100, 0x104):
        event = KeyEvent.from_address(address)
        if event.vk == ESC:
            seen["esc injected" if event.flags & 0x10 else "esc real"] += 1
    return int(user32.CallNextHookEx(None, code, message, address))


@HOOKPROC
def on_mouse(code: int, message: int, address: int) -> int:
    if code == 0 and message == 0x200:
        event = MouseEvent.from_address(address)
        if event.flags & 1:
            seen["moves injected"] += 1
        else:
            at = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(at))
            seen["moves real"] += 1
            seen["px real"] += abs(event.pt.x - at.x) + abs(event.pt.y - at.y)
    return int(user32.CallNextHookEx(None, code, message, address))


def listen() -> None:
    module = kernel32.GetModuleHandleW(None)
    hooks = [
        user32.SetWindowsHookExW(13, on_key, module, 0),
        user32.SetWindowsHookExW(14, on_mouse, module, 0),
    ]
    print("hooks installed:", [bool(hook) for hook in hooks], flush=True)
    message = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        pass


def watch(moving: bool, seconds: float = 6) -> None:
    mouse = real_mouse()
    for name in seen:
        seen[name] = 0
    start = put = mouse.position()
    esc_down = esc_since = samples = strayed = furthest = 0
    began = time.perf_counter()
    while (passed := time.perf_counter() - began) < seconds:
        state = user32.GetAsyncKeyState(ESC)
        esc_down += state < 0
        esc_since += state & 1
        at = mouse.position()
        samples += 1
        off = abs(at.x - put.x) + abs(at.y - put.y)
        strayed += off
        furthest = max(furthest, off)
        if moving:
            mouse.move_to(Point(start.x + round(passed * 30), start.y))
            put = mouse.position()
        time.sleep(0.008)
    print(f"  polled {samples} times: Esc down {esc_down}, Esc since {esc_since}")
    print(f"  pointer off by up to {furthest} px, {strayed} px in all")
    print(f"  hooks: {seen}", flush=True)


def countdown(what: str) -> None:
    print(f"\n{what}", flush=True)
    for left in (3, 2, 1):
        print(f"  starting in {left}", flush=True)
        time.sleep(1)
    print("  GO", flush=True)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    commit = subprocess.run(["git", "log", "--oneline", "-1"], cwd=root, capture_output=True)
    print("commit:", commit.stdout.decode(errors="replace").strip()[:60])
    package = Path(ghostcrawler.__file__).resolve()
    print("runs the code in this folder:", package.is_relative_to(root))
    print("Esc is watched in the background:", hasattr(gw, "_escape"))
    print("Windows:", sys.getwindowsversion()[:3], "Python:", sys.version.split()[0])
    print("administrator:", bool(ctypes.windll.shell32.IsUserAnAdmin()))
    print("remote session:", bool(user32.GetSystemMetrics(0x1000)))
    threading.Thread(target=listen, daemon=True).start()
    time.sleep(0.5)

    countdown("1 of 3. When it says GO, tap Esc a few times AND move the mouse in circles")
    watch(moving=False)
    countdown("2 of 3. The same again. This time the pointer is also being moved for you")
    watch(moving=True)
    countdown("3 of 3. A real Move. Tap Esc once, and if it carries on, move the mouse")
    at = real_mouse().position()
    began = time.perf_counter()
    try:
        result = perform(MoveAction(x=at.x + (200 if at.x < 600 else -200), y=at.y, duration_s=6))
        print("  NOT stopped:", result)
    except MouseStopped as stop:
        print(f"  Stopped after {time.perf_counter() - began:.1f} s: {stop}")
    print("\nDone. Please copy everything above.")


main()
