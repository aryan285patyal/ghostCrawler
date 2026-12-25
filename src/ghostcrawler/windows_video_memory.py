"""How much video memory a model server uses, as Windows counts it.

Ollama's own figure leaves out about 1 GB of what it uses for images.
"""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_video_memory only works on Windows")

import ctypes
import re
from ctypes import wintypes
from urllib.parse import urlsplit

from ghostcrawler.model import is_this_pc

_COUNTER = r"\GPU Process Memory(*)\Dedicated Usage"
_LARGE = 0x400  # PDH_FMT_LARGE
_MORE_DATA = 0x800007D2  # PDH_MORE_DATA
_TOO_SMALL = 122  # ERROR_INSUFFICIENT_BUFFER
_LISTENERS = 3  # TCP_TABLE_OWNER_PID_LISTENER
_PROCESSES = 0x2  # TH32CS_SNAPPROCESS
_NO_HANDLE = ctypes.c_void_p(-1).value

_pdh = ctypes.WinDLL("pdh")
_iphlpapi = ctypes.WinDLL("iphlpapi")
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# PDH gives its errors as unsigned numbers.
for _function in (
    _pdh.PdhOpenQueryW,
    _pdh.PdhAddEnglishCounterW,
    _pdh.PdhCollectQueryData,
    _pdh.PdhGetFormattedCounterArrayW,
    _iphlpapi.GetExtendedTcpTable,
):
    _function.restype = wintypes.DWORD
_pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
_pdh.PdhAddEnglishCounterW.argtypes = [
    wintypes.HANDLE,
    wintypes.LPCWSTR,
    ctypes.c_size_t,
    ctypes.POINTER(wintypes.HANDLE),
]
_pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
_pdh.PdhCloseQuery.argtypes = [wintypes.HANDLE]
_pdh.PdhGetFormattedCounterArrayW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
_iphlpapi.GetExtendedTcpTable.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.DWORD),
    wintypes.BOOL,
    wintypes.ULONG,
    ctypes.c_int,
    wintypes.ULONG,
]
_kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class _Value(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("large", ctypes.c_longlong)]


class _Item(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("value", _Value)]


class _Process(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("id", wintypes.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("file", wintypes.WCHAR * 260),
    ]


for _step in (_kernel32.Process32FirstW, _kernel32.Process32NextW):
    _step.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Process)]


def video_memory_used(address: str) -> int | None:
    """The bytes used now by the server that listens at address, and what it started.

    None if that is not known, such as for a server at the other end of a tunnel.
    """
    if not is_this_pc(address):
        return None
    parts = urlsplit(address)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    servers = _listening_on(port)
    parents = _parents()
    family = set(servers)
    while more := {each for each, parent in parents.items() if parent in family} - family:
        family |= more
    return sum(used for process, used in _used_by_process() if process in family) or None


def _listening_on(port: int) -> set[int]:
    found = set()
    # The rows of IPv4 and IPv6, as counts of 32-bit numbers: the length, the port, the process.
    for family, length, port_at, process_at in ((2, 6, 2, 5), (23, 14, 5, 13)):
        size = wintypes.DWORD(0)
        table = ctypes.create_string_buffer(0)
        # It can grow between asking for its size and reading it.
        while (
            error := _iphlpapi.GetExtendedTcpTable(
                table, ctypes.byref(size), False, family, _LISTENERS, 0
            )
        ) == _TOO_SMALL:
            table = ctypes.create_string_buffer(size.value)
        if error:
            continue
        numbers = memoryview(table.raw[: len(table) // 4 * 4]).cast("I")
        for start in range(1, 1 + numbers[0] * length, length):
            in_network_order = numbers[start + port_at].to_bytes(4, "little")
            if int.from_bytes(in_network_order[:2], "big") == port:
                found.add(numbers[start + process_at])
    return found


def _parents() -> dict[int, int]:
    snapshot = _kernel32.CreateToolhelp32Snapshot(_PROCESSES, 0)
    if snapshot == _NO_HANDLE:
        return {}
    try:
        process = _Process(size=ctypes.sizeof(_Process))
        parents = {}
        more = _kernel32.Process32FirstW(snapshot, ctypes.byref(process))
        while more:
            parents[process.id] = process.parent
            more = _kernel32.Process32NextW(snapshot, ctypes.byref(process))
        return parents
    finally:
        _kernel32.CloseHandle(snapshot)


def _used_by_process() -> list[tuple[int, int]]:
    """Each process with the bytes it uses, once for each graphics card."""
    query, counter = wintypes.HANDLE(), wintypes.HANDLE()
    if _pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)):
        return []
    try:
        if _pdh.PdhAddEnglishCounterW(query, _COUNTER, 0, ctypes.byref(counter)):
            return []
        if _pdh.PdhCollectQueryData(query):
            return []
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        buffer = ctypes.create_string_buffer(0)
        while (
            error := _pdh.PdhGetFormattedCounterArrayW(
                counter, _LARGE, ctypes.byref(size), ctypes.byref(count), buffer
            )
        ) == _MORE_DATA:
            buffer = ctypes.create_string_buffer(size.value)
        if error:
            return []
        items = ctypes.cast(buffer, ctypes.POINTER(_Item))
        used = []
        for item in items[: count.value]:
            process = re.match(r"pid_(\d+)_", item.name)
            if process and item.value.status in (0, 1):  # Valid, or new since the last time.
                used.append((int(process[1]), item.value.large))
        return used
    finally:
        _pdh.PdhCloseQuery(query)
