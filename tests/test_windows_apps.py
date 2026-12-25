"""Checks the list that Windows gives. It only reads, and never shows a name from this PC."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

from ghostcrawler.apps import real_apps
from ghostcrawler.windows_apps import location

START_MENU = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; ConvertTo-Json @(Get-StartApps)"


def test_the_list_is_the_one_in_the_start_menu() -> None:
    shown = subprocess.run(
        ["powershell", "-NoProfile", "-Command", START_MENU], capture_output=True, check=True
    )
    expected = {(app["Name"], app["AppID"]) for app in json.loads(shown.stdout.decode("utf-8-sig"))}

    # In a thread of its own, as in the GUI.
    with ThreadPoolExecutor() as threads:
        apps = threads.submit(real_apps().apps).result()

    found = {(app.name, app.id) for app in apps}
    different = len(found ^ expected)  # Only a number, so that a failure shows no names.
    assert different == 0
    nowhere = sum(not app.location for app in apps)
    assert nowhere == 0


@pytest.mark.parametrize(
    ("app_id", "shown"),
    [
        (r"C:\Tools\notes.exe", r"C:\Tools\notes.exe"),
        ("Example.Notes_abc123!App", "Example.Notes_abc123!App"),
        ("https://user:pass@example.com:8080/in?code=secret#x", "https://example.com:8080"),
        ("https://example.com?next=a@b", "https://example.com"),
        # A folder that Windows has a fixed code for: its own one.
        (r"{F38BF404-1D43-42F2-9305-67DE0B28FC23}\notes.exe", rf"{os.environ['WINDIR']}\notes.exe"),
        (
            r"{00000000-0000-0000-0000-000000000001}\notes.exe",
            r"{00000000-0000-0000-0000-000000000001}\notes.exe",
        ),
        (rf"{{{'-' * 36}}}\notes.exe", rf"{{{'-' * 36}}}\notes.exe"),
    ],
)
def test_a_location_can_be_read_and_has_no_secrets(app_id: str, shown: str) -> None:
    assert location(app_id).casefold() == shown.casefold()
