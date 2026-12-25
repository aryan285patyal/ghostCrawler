"""Starting a program with something to open, through Win32.

Never through a shell, nor with the command that Windows has on record for a kind of file: some of
those have no quotes around the path, so that a space in it would start another option.
"""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_open_with only works on Windows")

import ctypes
import ntpath
import os
import re
import subprocess
import winreg
from collections.abc import Iterator, Sequence
from ctypes import wintypes

from ghostcrawler.open_with import is_address
from ghostcrawler.windows_opening import (
    SEE_MASK_FLAG_NO_UI,
    SEE_MASK_NOASYNC,
    SHELLEXECUTEINFOW,
    SW_SHOWNORMAL,
    execute,
)

SHGFI_EXETYPE = 0x2000
SEE_MASK_CLASSNAME = 0x1
RUNS_WHAT_IT_IS_GIVEN = {
    "control.exe",
    "explorer.exe",
    "hh.exe",
    "javaw.exe",
    "mintty.exe",
    "mmc.exe",
    "mshta.exe",
    "msiexec.exe",
    "pythonw.exe",
    "pyw.exe",
    "regedit.exe",
    "regsvr32.exe",
    "rundll32.exe",
    "windowsterminal.exe",
    "wscript.exe",
    "wt.exe",
}
"""Programs without a console that can take a path or an address for something to run."""

# A private handle, so these signatures do not affect other users of ctypes.windll.
shell32 = ctypes.WinDLL("shell32")
shell32.SHGetFileInfoW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.UINT,
    wintypes.UINT,
]
shell32.SHGetFileInfoW.restype = ctypes.c_size_t


def start_program(program: str, arguments: Sequence[str]) -> None:
    """Start it by the path of its program, with each argument as one value."""
    subprocess.Popen(
        [program, *arguments],
        executable=program,  # So that nothing else can be taken for it.
        cwd=ntpath.dirname(program),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # So that Ctrl+C in the terminal does not end it.
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def require_takes(program: str, value: str) -> None:
    """Raise OSError unless this program can safely be given a value that was checked."""
    if ntpath.splitext(program)[1].lower() != ".exe":
        raise OSError("It cannot be given anything to open, because it is not a program")
    if _has_console(program) or ntpath.basename(program).lower() in RUNS_WHAT_IT_IS_GIVEN:
        # A command prompt is one, and would run a part of the value.
        raise OSError("It cannot be given anything to open, because it might run it as a command")
    if is_address(value) and not _opens_addresses(program):
        raise OSError("It cannot be given a web address, because it is not a browser")


def start_store_app(app_id: str, file: str) -> None:
    """Have a Store App open a file, as choosing it under "Open with" does. This thread must
    already be prepared for using COM."""
    if is_address(file):
        raise OSError("It cannot be given a web address. Only browsers that are not from the Store can")
    kind = _kind_opened_by(app_id, file)
    if kind is None:
        raise OSError("It cannot be given this kind of file")
    execute(
        SHELLEXECUTEINFOW(
            cbSize=ctypes.sizeof(SHELLEXECUTEINFOW),
            fMask=SEE_MASK_CLASSNAME | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI,
            lpVerb="open",
            lpFile=file,
            lpClass=kind,
            nShow=SW_SHOWNORMAL,
        )
    )


def _kind_opened_by(app_id: str, file: str) -> str | None:
    """Windows' name for such files as this Store App opens them, if it says that it does and
    gets their path as one value."""
    ways = {
        name: dict(_values(winreg.HKEY_CLASSES_ROOT, rf"{name}\Shell\open"))
        for ending in filter(None, (ntpath.splitext(file)[1], "*"))
        for name, _ in _values(winreg.HKEY_CLASSES_ROOT, rf"{ending}\OpenWithProgids")
    }
    own = {
        name: way
        for name, way in ways.items()
        if str(way.get("AppUserModelID", "")).casefold() == app_id.casefold()
    }
    if all(_keeps_whole(way.get("Parameters")) and _is_handed_over(name) for name, way in own.items()):
        return next(iter(own), None)
    return None


def _is_handed_over(kind: str) -> bool:
    """Whether Windows passes the file to a part of itself that starts Store Apps, instead of
    putting its path into a command."""
    command = dict(_values(winreg.HKEY_CLASSES_ROOT, rf"{kind}\Shell\open\command"))
    return bool(command.get("DelegateExecute"))


def _keeps_whole(parameters: object) -> bool:
    """Whether the path, called %1, is in quotes. Windows does that if an App does not say how."""
    return parameters is None or bool(re.fullmatch(r'([^%"]*"%1")?[^%"]*', str(parameters)))


def _has_console(program: str) -> bool:
    """Also if Windows cannot tell."""
    # The kind of program is in the lower half, and for one with windows of its own the version
    # of Windows that it is for is in the upper half.
    kind: int = shell32.SHGetFileInfoW(program, 0, None, 0, SHGFI_EXETYPE)
    return kind >> 16 == 0


def _opens_addresses(program: str) -> bool:
    """Whether it told Windows that it can be the browser."""
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for _, abilities in _values(hive, r"SOFTWARE\RegisteredApplications"):
            for scheme, name in _values(hive, rf"{abilities}\URLAssociations"):
                if scheme.lower() == "https":
                    command = dict(
                        _values(winreg.HKEY_CLASSES_ROOT, rf"{name}\shell\open\command")
                    )
                    started = os.path.normcase(str(command.get("", ""))).removeprefix('"')
                    if started.startswith(os.path.normcase(program)):
                        return True
    return False


def _values(hive: int, path: str) -> Iterator[tuple[str, object]]:
    """The names and values in one place of the registry. None if it is not there."""
    try:
        with winreg.OpenKey(hive, path) as key:
            found = [winreg.EnumValue(key, at)[:2] for at in range(winreg.QueryInfoKey(key)[1])]
    except OSError:
        return
    yield from found
