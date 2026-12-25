"""What an App may be given to open: one web address or one existing file."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ghostcrawler import (
    ActionError,
    App,
    AppWindow,
    ClickAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    OpenAction,
    Profile,
    TypeAction,
    perform,
    perform_all,
    write_actions,
)
from ghostcrawler.action_file import ActionFileError, read_actions
from ghostcrawler.cli import main

BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
WORK = Profile("Work", id="Profile 1")
HOME = Profile("Home", id="Profile 2")
CLICK = ClickAction(x=30, y=40, duration_s=0)
SECRET = "SECRET"
ADDRESS = f"https://me:{SECRET}@example.com:8080/{SECRET}?code={SECRET}#{SECRET}"


@pytest.fixture
def mouse() -> FakeMouseBackend:
    return FakeMouseBackend()


@pytest.fixture
def apps() -> FakeAppsBackend:
    apps = FakeAppsBackend([BROWSER, NOTES], [FakeWindow(NOTES, "Shopping list")])
    apps.browser_profiles = {BROWSER: [WORK, HOME]}
    return apps


# What may be given


@pytest.mark.parametrize(
    ("given", "passed"),
    [
        ("https://example.com", "https://example.com"),
        ("HTTP://example.com:80/a?b=c&d=%20#e", "HTTP://example.com:80/a?b=c&d=%20#e"),
        ("http://[::1]:8000/", "http://[::1]:8000/"),
        ('https://example.com/a "b" --c', "https://example.com/a%20%22b%22%20--c"),
        ("https://example.com?q=<'`\\", "https://example.com?q=%3C'%60%5C"),
        ("https://bücher.example/ü", "https://bücher.example/%C3%BC"),
        ("https://example.com/;calc|a^b$(c)", "https://example.com/;calc|a^b$(c)"),
    ],
)
def test_an_address_is_given_as_one_value_without_spaces_or_quotes(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, given: str, passed: str
) -> None:
    action = OpenAction(app="browser", with_=given)

    result = perform(action, mouse, apps=apps)

    assert result.error is None
    assert apps.opened_with == [(BROWSER, None, passed)]
    assert action.with_ == given


@pytest.mark.parametrize("name", ["a b.txt", "it's; & 100% (new) ^$,=.txt", "-x --y.txt", "ü"])
def test_a_file_can_have_an_unusual_name(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, tmp_path: Path, name: str
) -> None:
    file = tmp_path / name
    file.touch()

    [result] = perform_all(
        [OpenAction(app="Notes", with_=file.as_posix())], mouse, apps=apps
    )

    assert result.error is None
    assert apps.opened_with == [(NOTES, None, str(file))]


HOSTILE = [
    "",
    " ",
    "-",
    "--profile-directory=Other",
    "/c calc",
    "calc.exe",
    "notes.txt",
    r"..\notes.txt",
    r"\notes.txt",
    "C:notes.txt",
    r"C:\notes.txt --option",
    r'C:\notes.txt" --option "',
    r"C:\notes.txt:hidden",
    "C:\\notes.txt\n--option",
    "C:\\notes.txt\0",
    "C:\\",
    "C:\\folder\\",
    r"\\server\share\notes.txt",
    r"\\?\C:\notes.txt",
    r"\\.\pipe\notes",
    "//server/share/notes.txt",
    "file:///C:/notes.txt",
    "javascript:alert(1)",
    "data:text/html,x",
    "ms-settings:",
    "search-ms:query=x",
    "ftp://example.com",
    "view-source:https://example.com",
    "https:example.com",
    "https:/example.com",
    "https://",
    "https:///path",
    "http://?x",
    " https://example.com",
    "https://example.com/ ",
    "https://example.com --option",
    'https://example.com" --option',
    "https://example.com\t--option",
    "https://example.com/\n--option",
    r"https://example.com\@other.example",
    "https://user:a/b@example.com:x",
    "https://exa mple.com",
    "https://example.com:port",
    "https://example.com/\ud800",
    "--single-argument https://example.com",
]


@pytest.mark.parametrize("value", HOSTILE)
def test_anything_else_is_refused_before_the_run(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, value: str
) -> None:
    with pytest.raises((ValidationError, ActionError)) as refused:
        list(perform_all([CLICK, OpenAction(app="Browser", with_=value)], mouse, apps=apps))

    if len(value) > len("https://"):
        assert value not in str(refused.value)
    assert apps.opened_with == [] and mouse.calls == []


def test_a_file_must_exist_and_not_be_a_folder(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, tmp_path: Path
) -> None:
    for path in (tmp_path / "gone.txt", tmp_path):
        with pytest.raises(ActionError) as refused:
            list(perform_all([CLICK, OpenAction(app="Notes", with_=str(path))], mouse, apps=apps))
        assert str(refused.value) == (
            f'Action 2: with: There is no file called "{path.name}" in that folder'
        )
    assert mouse.calls == []


def test_a_file_that_goes_during_the_run_is_not_opened(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, tmp_path: Path
) -> None:
    file = tmp_path / "list.txt"
    file.touch()
    results = perform_all([CLICK, OpenAction(app="Notes", with_=str(file))], mouse, apps=apps)
    next(results)
    file.unlink()

    assert "There is no file" in (next(results).error or "")
    assert apps.opened_with == []


def test_an_app_that_cannot_be_given_one_is_a_failure(
    mouse: FakeMouseBackend, apps: FakeAppsBackend
) -> None:
    apps.takes_nothing = [NOTES]

    result = perform(OpenAction(app="Notes", with_=ADDRESS), mouse, apps=apps)

    assert result.error == "Windows could not open Notes: It cannot be given anything to open"
    assert result.error and SECRET not in result.model_dump_json()


# Profiles


def test_a_profile_is_found_whatever_its_capitals(
    mouse: FakeMouseBackend, apps: FakeAppsBackend
) -> None:
    actions = [
        OpenAction(app="Browser", profile="hOME"),
        OpenAction(app="Browser", profile="work", with_="https://example.com"),
    ]

    assert all(result.ok for result in perform_all(actions, mouse, apps=apps))
    assert apps.opened_with == [
        (BROWSER, HOME, None),
        (BROWSER, WORK, "https://example.com"),
    ]


def test_an_unknown_profile_is_refused_before_the_run_and_the_valid_ones_are_listed(
    mouse: FakeMouseBackend, apps: FakeAppsBackend
) -> None:
    with pytest.raises(ActionError) as refused:
        list(perform_all([CLICK, OpenAction(app="browser", profile="Wrok")], mouse, apps=apps))

    assert str(refused.value) == (
        'Action 2: profile: Browser has no profile called "Wrok". It has:\nHome\nWork'
    )
    assert mouse.calls == [] and apps.opened_with == []


def test_a_profile_for_another_app_is_refused(
    mouse: FakeMouseBackend, apps: FakeAppsBackend
) -> None:
    with pytest.raises(ActionError, match="^Action 1: profile: Notes has no profiles to choose"):
        list(perform_all([OpenAction(app="Notes", profile="Work")], mouse, apps=apps))


def test_of_two_profiles_with_one_name_each_is_chosen_by_its_folder(
    mouse: FakeMouseBackend, apps: FakeAppsBackend
) -> None:
    other = Profile("work", id="Profile 3")
    apps.browser_profiles = {BROWSER: [WORK, HOME, other]}

    refused = perform(OpenAction(app="Browser", profile="Work"), mouse, apps=apps)
    chosen = perform(OpenAction(app="Browser", profile="profile 3"), mouse, apps=apps)

    assert refused.error == (
        'Browser has several profiles called "Work". '
        "Give the folder of one instead of the name:\nWork: Profile 1\nwork: Profile 3"
    )
    assert chosen.ok and apps.opened_with == [(BROWSER, other, None)]


# Files and the command line


def test_a_file_keeps_both(tmp_path: Path) -> None:
    actions = [
        OpenAction(app="Browser", profile="Work: 1", with_=ADDRESS),
        OpenAction(app="Notes", with_=r"C:\My notes\a 'b' #c.txt"),
    ]

    text = write_actions(actions)

    assert text.startswith("actions:\n  - type: open\n    app: Browser\n    profile: ")
    assert f'    with: "{ADDRESS}"\n' in text and "with_" not in text
    assert read_actions(text) == actions
    assert OpenAction.model_validate_json(actions[0].model_dump_json()) == actions[0]


def test_the_command_takes_both(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["app", "open", "Browser", "--profile", "work", "--with", ADDRESS]

    assert main(command, mouse, apps=apps) == 0

    assert capsys.readouterr().out == "Opened Browser with https://example.com:8080\n"
    assert apps.opened_with == [(BROWSER, WORK, ADDRESS)]


# No secret of an address is shown


def test_a_run_shows_only_the_site_or_the_files_name(
    mouse: FakeMouseBackend,
    apps: FakeAppsBackend,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    notes = tmp_path / "notes.txt"
    notes.touch()
    file = tmp_path / "list.yaml"
    actions = [OpenAction(app="Browser", with_=ADDRESS), OpenAction(app="Notes", with_=str(notes))]
    file.write_text(write_actions(actions), encoding="utf-8")

    assert main(["run", str(file), "--check"], mouse, apps=apps) == 0
    assert main(["run", str(file), "--json"], mouse, apps=apps) == 0
    shown = capsys.readouterr()
    assert SECRET not in shown.out + shown.err
    assert main(["run", str(file)], mouse, apps=apps) == 0

    assert capsys.readouterr().out == (
        "1. Opened Browser with https://example.com:8080\n2. Opened Notes with notes.txt\n"
    )


def chain(problem: BaseException | None) -> str:
    """Everything that a log of an exception could show."""
    shown = ""
    while problem:
        shown += f"{problem} {problem!r}"
        hidden = problem.__suppress_context__
        problem = problem.__cause__ or (None if hidden else problem.__context__)
    return shown


def test_no_repr_or_error_shows_it() -> None:
    assert SECRET not in repr(OpenAction(app="Browser", with_=ADDRESS))
    bad = f"https://exa mple.com/{SECRET}"
    with pytest.raises(ValidationError) as from_python:
        OpenAction(app="Browser", with_=bad)
    with pytest.raises(ActionFileError) as from_file:
        read_actions(json.dumps({"actions": [{"type": "open", "app": "Browser", "with": bad}]}))
    assert "with" in str(from_file.value)
    for problem in (from_python.value, from_file.value):
        assert SECRET not in chain(problem)


@pytest.mark.parametrize("rest", [f"b={SECRET}", SECRET, f"{SECRET}: 1", f"{SECRET},{SECRET}"])
def test_an_address_without_quotes_is_not_repeated(rest: str) -> None:
    """The part after a comma becomes a field of its own."""
    with pytest.raises(ActionFileError) as unquoted:
        read_actions(f"actions: [{{type: open, app: B, with: https://example.com/a,{rest}}}]")

    assert "in quotes" in str(unquoted.value)
    assert SECRET not in chain(unquoted.value)


@pytest.mark.parametrize(
    "arguments",
    [
        ["Browser", f"https://example.com/{SECRET}"],
        ["Browser", "--with", "https://example.com/a", SECRET],
        ["Browser", "--with", f"example.com/{SECRET}"],
        ["Nothing", "--with", ADDRESS],
        ["Browser", "--profile", "None", "--with", ADDRESS],
    ],
)
def test_a_wrong_command_does_not_repeat_it(
    mouse: FakeMouseBackend,
    apps: FakeAppsBackend,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
) -> None:
    try:
        assert main(["app", "open", *arguments], mouse, apps=apps) == 1
    except SystemExit as wrong:
        assert wrong.code == 2

    shown = capsys.readouterr()
    assert shown.err and SECRET not in shown.out + shown.err
    assert apps.opened_with == []


@pytest.mark.parametrize("scheme", ["", "https://"])
def test_a_window_named_after_its_address_does_not_show_it(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, scheme: str
) -> None:
    """As a browser names one while its page is loading."""
    title = f"{scheme}Example.com:8080/{SECRET}?code=a {SECRET} - Browser"
    apps.opens = FakeWindow(BROWSER, title)
    results = perform_all(
        [OpenAction(app="Browser", with_=ADDRESS), TypeAction(text="x")],
        mouse,
        keyboard=FakeKeyboardBackend(),
        apps=apps,
    )
    assert next(results).ok
    assert apps.front
    apps.front.showing = False

    failed = next(results).error or ""

    assert "xample.com" in failed and "is not there any more" in failed
    assert SECRET not in failed


@pytest.mark.parametrize(
    "title",
    [
        f"other.example/in?code={SECRET} - Browser",
        f"bücher.example./in?code={SECRET}",
        f'example.com/?a="b&code={SECRET}" - Browser',
        f"localhost:8000/?code={SECRET}",
    ],
)
def test_nor_does_one_named_after_another_address(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, title: str
) -> None:
    """The page may have sent the browser on to another site."""
    apps.opens = FakeWindow(BROWSER, title, responds_after=None)

    result = perform(
        OpenAction(app="Browser", with_="http://localhost:8000/in"), mouse, apps=apps
    )

    assert "did not respond" in (result.error or "") and SECRET not in (result.error or "")


def test_nor_does_a_later_command(
    mouse: FakeMouseBackend, capsys: pytest.CaptureFixture[str]
) -> None:
    title = f"example.com/in?code={SECRET} - Browser"
    apps = FakeAppsBackend([BROWSER], [FakeWindow(BROWSER, title), FakeWindow(BROWSER, "Other")])

    assert main(["app", "close", "Browser"], mouse, apps=apps) == 1

    shown = capsys.readouterr().err
    assert "example.com" in shown and "Other" in shown and SECRET not in shown


def test_other_titles_are_shown_as_they_are(
    mouse: FakeMouseBackend, apps: FakeAppsBackend
) -> None:
    title = "3.5/10 and/or a/b.txt, #1 - Notes 2.0"
    apps.opens = FakeWindow(NOTES, title, responds_after=None)

    assert title in (perform(OpenAction(app="Notes"), mouse, apps=apps).error or "")


def test_a_window_named_after_its_file_shows_only_the_files_name(
    mouse: FakeMouseBackend, apps: FakeAppsBackend, tmp_path: Path
) -> None:
    file = tmp_path / "notes.txt"
    file.touch()
    apps.opens = FakeWindow(NOTES, f"{str(file).upper()} - Notes", responds_after=None)

    [result] = perform_all([OpenAction(app="Notes", with_=str(file))], mouse, apps=apps)

    assert result.error == (
        'The window "notes.txt - Notes" of Notes did not respond within 30 seconds'
    )


def test_a_refusal_does_not_show_it(mouse: FakeMouseBackend) -> None:
    class Telling(FakeAppsBackend):
        def open_app_with(self, app: App, profile: Profile | None, value: str | None) -> None:
            raise FileNotFoundError(2, "Not found", value)

        def is_showing(self, window: AppWindow) -> bool:
            raise AssertionError

    result = perform(OpenAction(app="Browser", with_=ADDRESS), mouse, apps=Telling([BROWSER]))

    assert "Not found" in (result.error or "")
    assert SECRET not in (result.error or "")
