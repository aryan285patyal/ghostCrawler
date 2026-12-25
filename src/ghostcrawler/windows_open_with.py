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
from uuid import UUID

from ghostcrawler.open_with import is_address

SHGFI_EXETYPE = 0x2000
CLSCTX_LOCAL_SERVER = 4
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


def _guid(text: str) -> ctypes.Array[ctypes.c_char]:
    return ctypes.create_string_buffer(UUID(text).bytes_le, 16)


CLSID_ApplicationActivationManager = _guid("45ba127d-10a8-46ea-8ab7-56ea9078943c")
IID_IApplicationActivationManager = _guid("2e941141-7f97-4756-ba1d-9decde894a3d")
IID_IShellItem = _guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")
IID_IShellItemArray = _guid("b63ea76d-1f85-456f-a19c-48159efa858b")

# Private handles, so these signatures do not affect other users of ctypes.windll.
shell32 = ctypes.WinDLL("shell32")
shell32.SHGetFileInfoW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.UINT,
    wintypes.UINT,
]
shell32.SHGetFileInfoW.restype = ctypes.c_size_t
shell32.SHCreateItemFromParsingName.argtypes = [
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
shell32.SHCreateItemFromParsingName.restype = ctypes.HRESULT
shell32.SHCreateShellItemArrayFromShellItem.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
shell32.SHCreateShellItemArrayFromShellItem.restype = ctypes.HRESULT
ole32 = ctypes.WinDLL("ole32")
ole32.CoCreateInstance.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
ole32.CoCreateInstance.restype = ctypes.HRESULT

# Methods of COM objects, by their place in the object's table.
_release = ctypes.WINFUNCTYPE(wintypes.ULONG)(2, "Release")
_activate_for_file = ctypes.WINFUNCTYPE(
    ctypes.HRESULT,
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(wintypes.DWORD),
)(4, "ActivateForFile")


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


def activate_for_file(app_id: str, file: str) -> None:
    """Have a Store App open a file. This thread must already be prepared for using COM."""
    if is_address(file):
        raise OSError("It cannot be given a web address. Only browsers that are not from the Store can")
    if "!" not in app_id or not opens_files_like(app_id, file):
        raise OSError("It cannot be given this kind of file")
    made: list[ctypes.c_void_p] = []

    def new() -> ctypes.c_void_p:
        made.append(ctypes.c_void_p())
        return made[-1]

    try:
        item, items, manager = new(), new(), new()
        shell32.SHCreateItemFromParsingName(file, None, IID_IShellItem, ctypes.byref(item))
        shell32.SHCreateShellItemArrayFromShellItem(item, IID_IShellItemArray, ctypes.byref(items))
        ole32.CoCreateInstance(
            CLSID_ApplicationActivationManager,
            None,
            CLSCTX_LOCAL_SERVER,
            IID_IApplicationActivationManager,
            ctypes.byref(manager),
        )
        _activate_for_file(manager, app_id, items, None, ctypes.byref(wintypes.DWORD()))
    finally:
        for each in filter(None, made):
            _release(each)


def opens_files_like(app_id: str, file: str) -> bool:
    """Whether a Store App says that it opens such files, and gets their path as one value."""
    ways = [
        way
        for ending in filter(None, ("*", ntpath.splitext(file)[1]))
        for name, _ in _values(winreg.HKEY_CLASSES_ROOT, rf"{ending}\OpenWithProgids")
        for way in [dict(_values(winreg.HKEY_CLASSES_ROOT, rf"{name}\Shell\open"))]
        if str(way.get("AppUserModelID", "")).casefold() == app_id.casefold()
    ]
    return bool(ways) and all(_keeps_whole(way.get("Parameters")) for way in ways)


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
