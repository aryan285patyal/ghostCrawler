import sys
from collections.abc import Sequence

import pytest

from ghostcrawler import App, FakeAppsBackend, list_apps
from ghostcrawler.app_names import AppNameError, find_app
from ghostcrawler.cli import main


def fake_apps(*names: str) -> FakeAppsBackend:
    return FakeAppsBackend([App(name, id=name, location=rf"C:\{name}.exe") for name in names])


def test_every_app_is_listed_in_alphabetical_order(capsys: pytest.CaptureFixture[str]) -> None:
    apps = fake_apps("Zebra Paint", "calculator", "Browser")

    assert main(["app", "list"], apps=apps) == 0
    assert capsys.readouterr().out == "Browser\ncalculator\nZebra Paint\n"


def test_searching_ignores_capitals_and_finds_any_part_of_a_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    apps = fake_apps("Zebra Paint", "Painter", "Browser")

    assert main(["app", "list", "PAINT"], apps=apps) == 0
    assert capsys.readouterr().out == "Painter\nZebra Paint\n"


def test_searching_says_so_when_nothing_fits(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["app", "list", "zzz"], apps=fake_apps("Browser")) == 1

    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == 'Error: No App has "zzz" in its name\n'


def test_python_lists_and_searches_too() -> None:
    apps = fake_apps("Notes", "Browser")

    assert [app.name for app in list_apps(apps=apps)] == ["Browser", "Notes"]
    assert [app.name for app in list_apps("note", apps)] == ["Notes"]


def test_a_refusal_by_windows_is_explained(capsys: pytest.CaptureFixture[str]) -> None:
    class RefusingApps(FakeAppsBackend):
        def apps(self) -> Sequence[App]:
            raise OSError("Windows refused")

    assert main(["app", "list"], apps=RefusingApps()) == 1
    assert capsys.readouterr().err == "Error: Windows refused\n"


def test_other_systems_get_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    assert main(["app", "list"]) == 1
    assert "only works on Windows" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["Text Editor", "text editor", "TEXT EDITOR"])
def test_a_whole_name_finds_its_app_whatever_the_capitals(name: str) -> None:
    apps = fake_apps("Text Editor Pro", "Text Editor").apps()

    assert find_app(name, apps).name == "Text Editor"


def test_several_apps_with_the_name_are_listed_so_they_can_be_told_apart() -> None:
    apps = [
        App("Notes", id="1", location=r"C:\Red\notes.exe"),
        App("notes", id="2", location=r"C:\Blue\notes.exe"),
        App("Browser", id="3", location=r"C:\browser.exe"),
    ]

    with pytest.raises(AppNameError) as refused:
        find_app("Notes", apps)

    assert str(refused.value) == (
        'Several Apps are called "Notes". Give the location of one instead of the name:\n'
        "notes: C:\\Blue\\notes.exe\n"
        "Notes: C:\\Red\\notes.exe"
    )


def test_the_location_is_offered_if_it_tells_even_one_app_apart() -> None:
    apps = [App("Notes", id=str(n), location=place) for n, place in enumerate("AAB")]

    with pytest.raises(AppNameError, match="Give the location of one instead of the name"):
        find_app("Notes", apps)


def test_apps_that_share_a_location_are_not_said_to_be_told_apart_by_it() -> None:
    apps = [
        App("Mail", id="1", location="https://example.com"),
        App("Calendar", id="2", location="https://example.com"),
    ]

    with pytest.raises(AppNameError) as refused:
        find_app("https://example.com", apps)

    assert str(refused.value).startswith('Several Apps are called "https://example.com":\n')


@pytest.mark.parametrize(
    ("name", "suggested"),
    [
        ("editor", ["Text Editor", "Text Editor Pro"]),  # Part of a name.
        ("Txet Editro", ["Text Editor"]),  # A spelling mistake.
        ("CALCULATR", ["Calculator"]),
    ],
)
def test_an_unknown_name_is_refused_with_similar_ones(name: str, suggested: list[str]) -> None:
    apps = fake_apps("Text Editor Pro", "Calculator", "Text Editor", "Zebra").apps()

    with pytest.raises(AppNameError) as refused:
        find_app(name, apps)

    first, *similar = str(refused.value).splitlines()
    assert first == f'There is no App called "{name}". Similar names:'
    assert set(suggested) <= set(similar)
    assert "Zebra" not in similar


def test_similar_names_are_few_and_given_once() -> None:
    apps = fake_apps(*(f"Tool {number}" for number in range(20)), "Tool 1", "tool").apps()

    with pytest.raises(AppNameError) as refused:
        find_app("too", apps)

    similar = str(refused.value).splitlines()[1:]
    assert len(similar) == len(set(similar)) == 5


def test_a_name_like_no_other_says_how_to_see_them_all() -> None:
    with pytest.raises(AppNameError) as refused:
        find_app("qqqq", fake_apps("Browser").apps())

    assert str(refused.value) == (
        'There is no App called "qqqq". To see them all, run: ghostcrawler app list'
    )


def test_an_app_does_not_show_its_id() -> None:
    app = App("Portal", id="https://example.com/?code=secret", location="https://example.com")

    assert "secret" not in repr(app)
