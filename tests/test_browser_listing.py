import pytest

from ghostcrawler import Point, list_elements
from ghostcrawler.browser_finder import BrowserPage, BrowserTarget, Viewport
from ghostcrawler.browser_listing import ElementListing
from ghostcrawler.cli import main


def test_a_listing_distinguishes_duplicates_and_reports_omissions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    page = BrowserPage(
        Viewport(Point(-1000, 80), 500, 300, 1.5),
        (
            BrowserTarget("button", "Save", (50, 20), bounds=(40, 10, 60, 30)),
            BrowserTarget("button", "Save", (100, 20), bounds=(90, 10, 110, 30)),
            BrowserTarget("button", "Hidden", (0, 0), "hidden"),
            BrowserTarget("link", "More", (30, 40), bounds=(20, 30, 40, 50)),
        ),
        title="Example",
        address="https://example.test/products?token=secret#private",
    )
    monkeypatch.setattr("ghostcrawler.chrome.read_browser_page", lambda: page)
    listing = list_elements(limit=2)
    assert listing.title == "Example" and listing.address == "https://example.test/products"
    assert listing.taken_at.tzinfo is not None
    assert listing.omitted == 1
    first, second = listing.elements
    assert first.id != second.id and first.name == second.name == "Save"
    assert first.context != second.context
    assert first.state == "visible"
    assert first.area and (first.area.left, first.area.top, first.area.right, first.area.bottom) == (
        -940, 95, -910, 125
    )
    assert first.area != second.area
    assert main(["browser", "list", "--json", "--limit", "2"]) == 0
    printed = capsys.readouterr()
    assert "secret" not in printed.out + printed.err and "private" not in printed.out
    saved = ElementListing.model_validate_json(printed.out)
    assert saved.omitted == 1 and len(saved.elements) == 2
    assert saved.elements[0].id != first.id


def test_plain_output_reports_the_limit_and_never_shows_credentials(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    page = BrowserPage(
        Viewport(Point(0, 0), 800, 600, 1),
        (
            BrowserTarget("button", "Close", (50, 40), bounds=(40, 30, 60, 50), disabled=True),
            BrowserTarget("link", "Offscreen", (-1, -1)),
        ),
        title="Example\n\x1b[2J", address="https://user:secret@example.test/path?token=secret",
    )
    monkeypatch.setattr("ghostcrawler.chrome.read_browser_page", lambda: page)
    assert main(["browser", "list", "--limit", "1"]) == 0
    output = capsys.readouterr().out
    assert "disabled" in output and "1 more elements omitted" in output
    assert "secret" not in output
    assert "\x1b" not in output and "Example\n" not in output
    assert list_elements().elements[1].state == "out of sight"


def test_unnamed_and_partially_visible_controls_are_preserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = BrowserPage(
        Viewport(Point(0, 0), 800, 600, 1),
        (
            BrowserTarget("button", "", (-5, 20), bounds=(-20, 10, 10, 30)),
            BrowserTarget("button", "Save", (-1, -1)),
            BrowserTarget("button", "Save", (-1, -1)),
        ),
    )
    monkeypatch.setattr("ghostcrawler.chrome.read_browser_page", lambda: page)
    unnamed, first, second = list_elements().elements
    assert unnamed.name == "" and unnamed.area and unnamed.area.left == 0
    assert first.context != second.context
