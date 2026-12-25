"""How a program is started with something to open. No App is opened, and nothing of this PC shown."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from ghostcrawler import windows_open_with
from ghostcrawler.apps import App, Profile, real_apps
from ghostcrawler.browser_profiles import profiles_folder, read_profiles
from ghostcrawler.open_with import as_given, checked
from ghostcrawler.windows_apps import WindowsAppsBackend, _Shortcut
from ghostcrawler.windows_open_with import require_takes, start_program, start_store_app
from ghostcrawler.windows_opening import SHELLEXECUTEINFOW

CHROME = r"c:\program files\google\chrome\application\chrome.exe"
EDGE = r"c:\program files (x86)\microsoft\edge\application\msedge.exe"
SYSTEM = Path(os.environ["WINDIR"])
APP = App("Example", id="example", location="example")
WORK = Profile("Work", id="Profile 1")

UNUSUAL = [
    "https://example.com/;calc&calc|calc%20$(calc)^`calc`,'calc'?a=b&c=%22d%22",
    'https://example.com/a b "c" --option \\" \\',
    "https://example.com/%PATH%/!PATH!",
    r"C:\My notes\-x --y & calc; $(calc) %PATH% 'it' ^,= (1)",
]


@pytest.mark.parametrize("value", UNUSUAL)
def test_a_program_gets_a_value_as_one(value: str, tmp_path: Path) -> None:
    """With a real program, which is only the Python that runs this, and has no window."""
    out = tmp_path / "given.json"
    write = "import json, sys; open(sys.argv[1], 'w').write(json.dumps(sys.argv[2:]))"
    given = as_given(checked(value))

    start_program(sys.executable, ["-c", write, str(out), "--first", given])

    deadline = time.perf_counter() + 20
    while not out.exists() or not out.read_text():
        assert time.perf_counter() < deadline
        time.sleep(0.02)
    assert json.loads(out.read_text()) == ["--first", given]


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """What would have been started."""
    calls: list[Any] = []

    def record(command: list[str], **more: Any) -> None:
        assert more["executable"] == command[0] and not more.get("shell")
        calls.append(command)

    monkeypatch.setattr(subprocess, "Popen", record)
    return calls


def backend(program: str, arguments: str = "", app: App = APP) -> WindowsAppsBackend:
    apps = WindowsAppsBackend()
    apps._shortcuts = {app: _Shortcut(program, arguments)}
    return apps


@pytest.mark.parametrize("program", [CHROME, EDGE])
@pytest.mark.parametrize("arguments", ["", "--source-shortcut-location=2"])
def test_a_browser_opens_a_new_window_in_the_profile(
    started: list[Any], program: str, arguments: str
) -> None:
    apps = backend(program, arguments)

    apps.open_app_with(APP, WORK, None)
    apps.open_app_with(APP, WORK, "https://example.com")
    apps.open_app_with(APP, None, r"C:\a b.html")

    assert started == [
        [program, "--profile-directory=Profile 1", "--new-window"],
        [program, "--profile-directory=Profile 1", "--new-window", "https://example.com"],
        [program, "--new-window", r"C:\a b.html"],
    ]


@pytest.mark.parametrize(
    ("program", "arguments"),
    [
        (CHROME, "--app-id=abc"),  # A website that was made into an App.
        (CHROME, '--profile-directory="Profile 2"'),
        (r"c:\other\chrome.exe", ""),
        (r"c:\tools\notes.exe", ""),
        ("", ""),
    ],
)
def test_nothing_else_has_profiles(started: list[Any], program: str, arguments: str) -> None:
    apps = backend(program, arguments)

    assert apps.profiles(APP) == []
    with pytest.raises(OSError, match="no profiles"):
        apps.open_app_with(APP, WORK, "https://example.com")
    assert started == []


@pytest.mark.parametrize(
    ("program", "arguments", "reason"),
    [
        (str(SYSTEM / "System32" / "cmd.exe"), "", "run it as a command"),
        (str(SYSTEM / "System32/WindowsPowerShell/v1.0/powershell.exe"), "", "as a command"),
        (sys.executable, "", "run it as a command"),
        (str(SYSTEM / "explorer.exe"), "", "run it as a command"),
        (r"c:\nowhere\notes.exe", "", "run it as a command"),
        (str(SYSTEM / "System32" / "control.exe"), "", "run it as a command"),
        (r"c:\tools\start.bat", "", "not a program"),
        (r"c:\tools\help.chm", "", "not a program"),
        (r"c:\tools\update.exe", "--start notes.exe", "options of its own"),
        (CHROME, "--kiosk", "options of its own"),
        ("", "", "cannot be given"),
    ],
)
def test_an_app_that_could_take_a_value_for_something_else_is_not_given_one(
    started: list[Any], program: str, arguments: str, reason: str
) -> None:
    for value in ("https://example.com/c&calc", r"C:\a;calc.txt"):
        with pytest.raises(OSError, match=reason) as refused:
            backend(program, arguments).open_app_with(APP, None, value)
        assert "calc" not in str(refused.value)
    assert started == []


def test_an_ordinary_program_is_given_a_file_but_no_address() -> None:
    program = str(SYSTEM / "System32" / "charmap.exe")

    require_takes(program, r"C:\a.txt")
    with pytest.raises(OSError, match="not a browser"):
        require_takes(program, "https://example.com")


def test_a_browser_is_known_by_what_it_told_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    program = str(SYSTEM / "System32" / "charmap.exe")
    registry = {
        r"SOFTWARE\RegisteredApplications": [("Example", r"SOFTWARE\Example\Abilities")],
        r"SOFTWARE\Example\Abilities\URLAssociations": [("https", "ExampleURL")],
        r"ExampleURL\shell\open\command": [("", f'"{program.upper()}" -url "%1"')],
    }
    monkeypatch.setattr(
        windows_open_with, "_values", lambda hive, path: iter(registry.get(path, []))
    )

    require_takes(program, "https://example.com")


@pytest.mark.parametrize(
    ("parameters", "allowed"),
    [
        (None, True),
        ('"%1"', True),
        ('/open "%1"', True),
        ("%1", False),
        ("/c %1", False),
        ('/c "start %1"', False),
        ('"%1" %*', False),
    ],
)
def test_a_store_app_gets_a_file_only_as_one_value(
    monkeypatch: pytest.MonkeyPatch, parameters: str | None, allowed: bool
) -> None:
    way: list[tuple[str, object]] = [("AppUserModelID", "Example.Notes_1!App")]
    if parameters:
        way.append(("Parameters", parameters))
    registry: dict[str, list[tuple[str, object]]] = {
        r".txt\OpenWithProgids": [("AppX0", ""), ("AppX1", "")],
        r"AppX0\Shell\open": [("AppUserModelID", "Another!App")],
        r"AppX1\Shell\open": way,
        r"AppX1\Shell\open\command": [("DelegateExecute", "{1}")],
    }
    asked: list[tuple[object, ...]] = []

    def note(info: SHELLEXECUTEINFOW) -> None:
        asked.append((info.lpVerb, info.lpFile, info.lpClass, info.lpParameters))

    monkeypatch.setattr(windows_open_with, "execute", note)
    monkeypatch.setattr(
        windows_open_with, "_values", lambda hive, path: iter(registry.get(path, []))
    )

    if allowed:
        start_store_app("example.notes_1!app", r"C:\a b.txt")
        assert asked == [("open", r"C:\a b.txt", "AppX1", None)]
        asked.clear()
    else:
        with pytest.raises(OSError, match="this kind of file"):
            start_store_app("example.notes_1!app", r"C:\a b.txt")
    # Without this, Windows would put the path into a command itself.
    registry[r"AppX1\Shell\open\command"] = [("", '"C:\\a.exe" %1')]
    for app, file in [
        ("example.notes_1!app", r"C:\a b.txt"),
        ("example.notes_1!app", r"C:\a b.png"),
        ("Other!App", r"C:\a b.txt"),
    ]:
        with pytest.raises(OSError, match="this kind of file"):
            start_store_app(app, file)
    with pytest.raises(OSError, match="web address"):
        start_store_app("example.notes_1!app", "https://example.com")
    assert asked == []


# Profiles, all invented


def test_the_names_are_those_that_the_browser_shows(tmp_path: Path) -> None:
    listed = {
        "Default": {"name": "Work", "shortcut_name": "Someone (Work)"},
        "Profile 1": {"name": "Profile 1", "shortcut_name": "Home", "is_using_default_name": True},
        "Profile 2": {"name": "Person 2", "is_using_default_name": True},
    }
    (tmp_path / "Local State").write_text(
        json.dumps({"profile": {"info_cache": listed}}), encoding="utf-8"
    )

    assert read_profiles(tmp_path) == [
        Profile("Work", "Default"),
        Profile("Home", "Profile 1"),
        Profile("Person 2", "Profile 2"),
    ]


def test_a_browser_that_was_never_used_has_none(tmp_path: Path) -> None:
    assert read_profiles(tmp_path) == []


@pytest.mark.parametrize("contents", ["", "[]", "{}", '{"profile": {"info_cache": {"a": "SECRET"}}}'])
def test_a_list_that_cannot_be_read_is_explained(tmp_path: Path, contents: str) -> None:
    (tmp_path / "Local State").write_text(contents, encoding="utf-8")

    with pytest.raises(OSError, match="cannot be read") as failure:
        read_profiles(tmp_path)

    assert failure.value.__cause__ is None and "SECRET" not in str(failure.value)


def test_a_browser_reads_its_own_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = tmp_path / "Microsoft" / "Edge" / "User Data"
    folder.mkdir(parents=True)
    contents = '{"profile": {"info_cache": {"Default": {"name": "Work"}}}}'
    (folder / "Local State").write_text(contents, encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert backend(EDGE).profiles(APP) == [Profile("Work", "Default")]
    assert backend(CHROME).profiles(APP) == []


def test_the_browsers_on_this_pc_are_recognised() -> None:
    """Only says how many, never which profiles they have."""
    apps = real_apps()
    assert isinstance(apps, WindowsAppsBackend)
    found = [app for app in apps.apps() if app.id in ("Chrome", "MSEdge")]

    unknown = sum(not profiles_folder(*apps._shortcut_of(app)) for app in found)
    assert unknown == 0
