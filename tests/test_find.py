import base64
import io
import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from PIL import Image

from ghostcrawler import (
    Area,
    ClickAction,
    FakeMouseBackend,
    FakeScreen,
    FindError,
    FindResult,
    FindSettings,
    ModelError,
    ModelSettings,
    MoveAction,
    Point,
    ScreenError,
    ShownWindow,
    find,
)
from ghostcrawler.action_file import read_actions
from ghostcrawler.cli import main

LEFT = Area(-800, 0, 0, 600)
PRIMARY = Area(0, 0, 1000, 500)


CHECK_WORDS = ("very center", "dot with", "If I click")
"""Words that are only in the questions of each kind of check. The dot is asked about twice."""


class FakeModel:
    """A model server that has an answer ready for each description, and says yes to every check."""

    def __init__(self) -> None:
        self.positions: dict[str, str] = {}
        """What it replies when asked where each described thing is."""
        self.checks: dict[str, str] = dict.fromkeys(CHECK_WORDS, "yes")
        """What it replies to a question with these words in it."""
        self.asked: list[tuple[str, Image.Image]] = []
        """Each question, with the image that came with it."""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                text, picture = request["messages"][0]["content"]
                png = base64.b64decode(picture["image_url"]["url"].partition(",")[2])
                fake.asked.append((text["text"], Image.open(io.BytesIO(png))))
                message = {"message": {"content": fake.reply_to(text["text"])}}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [message]}).encode())

            def log_message(self, *_: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.settings = FindSettings(model=ModelSettings(address=self.address, name="fake"))

    def reply_to(self, question: str) -> str:
        for word, reply in self.checks.items():
            if word in question:
                return reply
        return next(reply for thing, reply in self.positions.items() if thing in question)


@pytest.fixture
def model() -> Iterator[FakeModel]:
    fake = FakeModel()
    threading.Thread(target=fake.server.serve_forever, args=(0.01,), daemon=True).start()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def screen() -> FakeScreen:
    """Two monitors, with the primary one on the right."""
    return FakeScreen(Image.new("RGB", (1800, 600), "navy"), [PRIMARY, LEFT])


@pytest.fixture(autouse=True)
def local_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "local-data"
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    monkeypatch.setenv("XDG_DATA_HOME", str(folder))
    return folder / "ghostcrawler" / "sightings"


def test_find_saves_the_image_marks_and_a_loadable_record_even_if_one_is_missing(
    model: FakeModel, local_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from ghostcrawler.find_record import FindRecord

    image = Image.new("RGB", (320, 225), "navy")
    image.putpixel((160, 112), (255, 20, 147))
    replies = {"top left": "[0, 0]", "hidden": "not found", "bottom right": "[1000, 1000]"}
    model.positions = replies
    args = ["find", *replies, "--address", model.address, "--json", "--no-check", "--full-size"]

    assert main(args, screen=FakeScreen(image)) == 1
    [folder] = local_data.iterdir()
    printed = capsys.readouterr()
    assert str(folder) in printed.err
    result = FindResult.model_validate_json(printed.out)
    record = FindRecord.model_validate_json((folder / "request.json").read_bytes())
    assert record.descriptions == tuple(replies)
    assert record.result == result
    assert [item.description for item in record.result.not_found] == ["hidden"]
    with Image.open(folder / "image.png") as original:
        assert original.size == image.size
        assert original.tobytes() == image.tobytes()
        assert all(sent.tobytes() == original.tobytes() for _, sent in model.asked)
    with Image.open(folder / "marked.png") as marked:
        assert marked.size == image.size
        for point in ((0, 0), (319, 224)):
            assert marked.getpixel(point) == (255, 230, 0)
        # At 225% scaling, both inward labels retain white lettering on black.
        scaled = marked.resize((142, 100), Image.Resampling.LANCZOS)
        for box in ((0, 0, 26, 22), (116, 78, 142, 100)):
            pixels = [
                pixel for pixel in scaled.crop(box).get_flattened_data() if isinstance(pixel, tuple)
            ]
            assert any(min(pixel) > 200 for pixel in pixels)
            assert any(max(pixel) < 30 for pixel in pixels)


def test_tiny_image_has_room_for_each_number_without_covering_the_dot(
    model: FakeModel, local_data: Path
) -> None:
    model.positions = {"first": "[0, 0]", "second": "[0, 0]"}
    screen = FakeScreen(Image.new("RGB", (1, 1), "navy"))
    assert main(["find", *model.positions, "--address", model.address, "--no-check",
                 "--full-size"], screen=screen) == 0
    [folder] = local_data.iterdir()
    with Image.open(folder / "marked.png") as marked:
        assert marked.getpixel((0, 0)) == (255, 230, 0)
        assert marked.width > 1
        for y in (0, marked.height // 2):
            label = marked.crop((5, y, marked.width, y + marked.height // 2))
            assert (255, 255, 255) in label.get_flattened_data()
            assert (0, 0, 0) in label.get_flattened_data()


def test_two_requests_in_the_same_second_keep_separate_records(
    model: FakeModel, screen: FakeScreen, local_data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Clock:
        @staticmethod
        def now(tz: object) -> datetime:
            return datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)

    monkeypatch.setattr("ghostcrawler.find_record.datetime", Clock)
    model.positions = {"first": "[500, 500]", "second": "[900, 900]"}
    for description in model.positions:
        assert main(["find", description, "--address", model.address], screen=screen) == 0

    folders = list(local_data.iterdir())
    assert len(folders) == 2
    assert all(folder.name.startswith("20261225-120000-") for folder in folders)
    assert {
        json.loads((folder / "request.json").read_bytes())["descriptions"][0] for folder in folders
    } == {"first", "second"}


def test_no_save_does_not_create_local_data(
    model: FakeModel, screen: FakeScreen, local_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model.positions = {"Search": "[500, 500]"}
    assert main(["find", "Search", "--no-save", "--address", model.address], screen=screen) == 0
    assert not local_data.parents[1].exists()
    assert "Saved Sightings" not in capsys.readouterr().err

def test_a_found_thing_has_its_place_in_the_image_and_on_the_desktop(
    model: FakeModel, screen: FakeScreen
) -> None:
    model.positions["the Search button"] = '{"x": 250, "y": 500}'

    [sighting] = find(
        ["the Search button"], monitor=2, settings=model.settings, screen=screen
    ).sightings

    assert sighting.description == "the Search button"
    assert sighting.image_position == Point(200, 300)
    assert sighting.desktop_position == Point(-600, 300)
    assert sighting.monitor == LEFT


@pytest.mark.parametrize("click", [False, True])
def test_find_exports_an_ordered_action_file(
    model: FakeModel, screen: FakeScreen, tmp_path: Path, click: bool
) -> None:
    description = '"Label" #1\n- type: click'
    model.positions = {description: "[250, 500]", "second label": "[750, 500]"}
    result = find(list(model.positions), monitor=2, settings=model.settings, screen=screen)
    output = tmp_path / "found.yaml"
    mouse = FakeMouseBackend(monitors=[PRIMARY, LEFT])
    args = ["find", *model.positions, "--address", model.address, "--monitor", "2",
            "--output", str(output)]
    if click:
        args += ["--as", "click"]

    assert main(args, mouse=mouse, screen=screen) == 0
    assert mouse.calls == []
    content = output.read_text(encoding="utf-8")
    action = ClickAction if click else MoveAction
    assert read_actions(content) == [action(x=-600, y=300), action(x=-200, y=300)]
    assert result.to_actions("click" if click else "move") == read_actions(content)
    assert '  # "Label" #1\n  # - type: click\n' in content
    assert main(["run", str(output), "--check"], mouse=mouse) == 0
    assert main(["run", str(output)], mouse=mouse) == 0
    places = [point for call, point in mouse.calls if call == "move"]
    assert places.index(Point(-600, 300)) < places.index(Point(-200, 300))
    assert len([call for call, _ in mouse.calls if call == "press"]) == (2 if click else 0)


@pytest.mark.parametrize("existing", [False, True])
def test_missing_sighting_leaves_the_output_alone(
    model: FakeModel, screen: FakeScreen, tmp_path: Path, existing: bool
) -> None:
    model.positions = {"present": "[250, 500]", "missing": "not found"}
    result = find(list(model.positions), settings=model.settings, screen=screen)
    with pytest.raises(FindError, match="some were not found"):
        result.to_actions()

    output = tmp_path / "found.yaml"
    earlier = b"actions:\n  - type: press\n    keys: tab\n"
    if existing:
        output.write_bytes(earlier)
    args = ["find", *model.positions, "--address", model.address, "--output", str(output)]
    assert main(args, screen=screen) == 1
    if existing:
        assert output.read_bytes() == earlier
    else:
        assert not output.exists()


def test_output_with_an_unplaced_image_is_refused_before_asking_the_model(
    model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    picture = tmp_path / "photo.png"
    Image.new("RGB", (100, 100)).save(picture)
    output = tmp_path / "found.yaml"
    args = ["find", "present", "--image", str(picture), "--output", str(output),
            "--address", model.address]
    assert main(args) == 1
    assert "Add --monitor" in capsys.readouterr().err
    assert not model.asked
    assert not output.exists()

def test_the_model_is_sent_half_the_size_unless_told_otherwise(
    model: FakeModel, screen: FakeScreen
) -> None:
    model.positions["the Search button"] = '{"x": 250, "y": 500}'
    full_size = model.settings.model_copy(update={"full_size": True})

    find(["the Search button"], settings=model.settings, screen=screen)
    find(["the Search button"], settings=full_size, screen=screen)

    sizes = [image.size for question, image in model.asked if "Output the center point" in question]
    assert sizes == [(500, 250), (1000, 500)]


def test_an_answer_in_pixels_of_the_smaller_image_gives_the_right_desktop_pixel(
    model: FakeModel, screen: FakeScreen
) -> None:
    model.positions["the Search button"] = '{"x": 100, "y": 150}'
    in_pixels = ModelSettings(address=model.address, name="fake", answer_scale="pixels")

    [sighting] = find(
        ["the Search button"], monitor=2, settings=FindSettings(model=in_pixels), screen=screen
    ).sightings

    assert sighting.image_position == Point(200, 300)
    assert sighting.desktop_position == Point(-600, 300)
    assert (sighting.answer.x, sighting.answer.y, sighting.answer.scale) == (100, 150, "pixels")
    assert (sighting.image_width, sighting.image_height) == (800, 600)


def test_a_missing_thing_is_named_and_the_others_are_still_found(
    model: FakeModel, screen: FakeScreen
) -> None:
    model.positions = {
        "the Search button": "[100, 100]",
        "the Upload resume button": "not found",
        "the Cancel button": "[900, 900]",
    }

    finding = find(list(model.positions), settings=model.settings, screen=screen)

    assert [sighting.description for sighting in finding.sightings] == [
        "the Search button",
        "the Cancel button",
    ]
    [missing] = finding.not_found
    assert missing.description == "the Upload resume button"
    assert missing.reply == "not found"


@pytest.mark.parametrize("reply", ["[-1, 500]", "[500, 1001]"])
def test_a_position_outside_the_image_counts_as_not_found(
    model: FakeModel, screen: FakeScreen, reply: str
) -> None:
    model.positions["the Search button"] = reply

    finding = find(["the Search button"], settings=model.settings, screen=screen)

    assert finding.sightings == ()
    [missing] = finding.not_found
    assert "outside the image" in missing.reason
    assert missing.reply == reply


def test_the_far_edge_of_the_scale_is_the_last_pixel(model: FakeModel, screen: FakeScreen) -> None:
    model.positions["the corner"] = "[1000, 1000]"

    [sighting] = find(["the corner"], settings=model.settings, screen=screen).sightings

    assert sighting.desktop_position == Point(999, 499)


def test_every_description_is_about_the_same_screenshot(model: FakeModel) -> None:
    class ChangingScreen(FakeScreen):
        grabs = 0

        def grab(self, area: Area) -> Image.Image:
            self.grabs += 1
            return Image.new("RGB", (area.width, area.height), (self.grabs, 0, 0))

    model.positions = {"the Search button": "[100, 100]", "the Cancel button": "[900, 900]"}
    changing = ChangingScreen(Image.new("RGB", (100, 100)))

    find(list(model.positions), settings=model.settings, screen=changing)

    sent = [image.getpixel((0, 0)) for question, image in model.asked if "Output the center point" in question]
    assert sent == [(1, 0, 0), (1, 0, 0)]


def test_the_whole_request_fails_if_the_model_cannot_be_reached(screen: FakeScreen) -> None:
    nowhere = FindSettings(model=ModelSettings(address="http://127.0.0.1:1/v1", timeout_s=5))

    with pytest.raises(ModelError, match="could not be reached"):
        find(["the Search button"], settings=nowhere, screen=screen)


@pytest.mark.parametrize("descriptions", [[], ["the Search button", " "]])
def test_there_must_be_something_to_find(
    model: FakeModel, screen: FakeScreen, descriptions: list[str]
) -> None:
    with pytest.raises(FindError, match="Describe what to find"):
        find(descriptions, settings=model.settings, screen=screen)

    assert model.asked == []


def test_each_answer_is_checked_on_a_full_size_close_up_around_it(model: FakeModel) -> None:
    desktop = Image.new("RGB", (2000, 1000), "navy")
    desktop.paste("red", (500, 300, 501, 301))
    model.positions["the red pixel"] = "[250, 300]"

    [sighting] = find(
        ["the red pixel"], settings=model.settings, screen=FakeScreen(desktop)
    ).sightings

    assert sighting.checked
    _, (dot, dotted), (middle, plain), (_, wide) = model.asked
    assert "inside the red pixel?" in dot
    assert "center of this image the red pixel?" in middle
    assert plain.size == dotted.size == (600, 300)
    assert plain.getpixel((300, 150)) == (255, 0, 0)
    assert dotted.getpixel((300, 150)) == (255, 235, 0)
    assert wide.size == (1200, 600)
    assert wide.getpixel((600, 300)) == (255, 235, 0)


def test_the_answer_is_in_the_middle_of_its_close_up_even_in_a_corner(model: FakeModel) -> None:
    desktop = Image.new("RGB", (1000, 500), "navy")
    desktop.paste("red", (999, 499, 1000, 500))
    model.positions["the red pixel"] = "[1000, 1000]"

    find(["the red pixel"], settings=model.settings, screen=FakeScreen(desktop))

    _, _, (_, plain), (_, wide) = model.asked
    assert plain.getpixel((300, 150)) == (255, 0, 0)
    assert plain.getpixel((299, 149)) == (0, 0, 128)
    assert plain.getpixel((301, 151)) == (128, 128, 128)
    assert wide.getpixel((580, 280)) == (0, 0, 128)
    assert wide.getpixel((620, 320)) == (128, 128, 128)


@pytest.mark.parametrize("reply", [
        "no",
        "No, it is a yes-shaped logo",
        "Yes or no? No.",
        "Yes, but the dot is beside it, so no",
        "Yes, it is not on it",
        "",
        "<think>yes</think>no",
    ])
def test_an_answer_that_two_checks_do_not_confirm_is_not_found(
    model: FakeModel, screen: FakeScreen, reply: str
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    model.checks["dot with"] = reply

    finding = find(["the Search button"], settings=model.settings, screen=screen)

    assert finding.sightings == ()
    [missing] = finding.not_found
    assert "(500, 250)" in missing.reason
    assert missing.reply == reply


@pytest.mark.parametrize("check", ["very center", "If I click"])
def test_one_check_that_doubts_is_outvoted_by_the_others(
    model: FakeModel, screen: FakeScreen, check: str
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    model.checks[check] = "no"

    [sighting] = find(["the Search button"], settings=model.settings, screen=screen).sightings

    assert sighting.checked


def test_two_different_checks_that_doubt_are_enough(model: FakeModel, screen: FakeScreen) -> None:
    model.positions["the Search button"] = "[500, 500]"
    model.checks |= {"very center": "no", "If I click": "no"}

    assert not find(["the Search button"], settings=model.settings, screen=screen).sightings


@pytest.mark.parametrize(("reply", "checks"), [("yes", 3), ("no", 2)])
def test_no_more_is_asked_than_it_takes_to_decide(
    model: FakeModel, screen: FakeScreen, reply: str, checks: int
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    model.checks = dict.fromkeys(CHECK_WORDS, reply)

    find(["the Search button"], settings=model.settings, screen=screen)

    assert len(model.asked) == 1 + checks


@pytest.mark.parametrize("reply", ["Yes.", "**yes**", "<think>no?</think> yes", "Yes, it is"])
def test_a_check_can_say_yes_in_different_ways(
    model: FakeModel, screen: FakeScreen, reply: str
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    model.checks = dict.fromkeys(CHECK_WORDS, reply)

    assert find(["the Search button"], settings=model.settings, screen=screen).sightings


def test_checking_can_be_turned_off(model: FakeModel, screen: FakeScreen) -> None:
    model.positions["the Search button"] = "[500, 500]"
    unchecked = model.settings.model_copy(update={"check": False})

    [sighting] = find(["the Search button"], settings=unchecked, screen=screen).sightings

    assert not sighting.checked
    assert len(model.asked) == 1


def test_a_screenshot_records_when_it_was_taken_and_the_front_window_there(
    model: FakeModel,
) -> None:
    front = ShownWindow("Notes", Area(0, 0, 400, 500))
    behind = ShownWindow("Browser", Area(0, 0, 900, 500))
    screen = FakeScreen(Image.new("RGB", (1000, 500)), windows=[front, behind])
    model.positions = {"in both": "[100, 500]", "in one": "[800, 500]", "in none": "[950, 500]"}

    finding = find(list(model.positions), settings=model.settings, screen=screen)

    assert [sighting.window for sighting in finding.sightings] == [front, behind, None]
    [taken_at] = {sighting.taken_at for sighting in finding.sightings}
    assert taken_at is not None
    assert timedelta(0) <= datetime.now(UTC) - taken_at < timedelta(minutes=1)


def test_an_image_without_a_monitor_gives_no_desktop_position(model: FakeModel) -> None:
    model.positions["the Search button"] = "[500, 500]"
    taken_at = datetime(2026, 12, 24, 9, 30, tzinfo=UTC)

    [sighting] = find(
        ["the Search button"],
        image=Image.new("RGBA", (300, 200)),
        taken_at=taken_at,
        settings=model.settings,
    ).sightings

    assert sighting.image_position == Point(150, 100)
    assert sighting.desktop_position is None
    assert sighting.monitor is None
    assert sighting.window is None
    assert sighting.taken_at == taken_at


def test_an_image_of_a_monitor_gives_desktop_positions(
    model: FakeModel, screen: FakeScreen
) -> None:
    model.positions["the Search button"] = "[250, 500]"

    [sighting] = find(
        ["the Search button"],
        image=Image.new("RGB", (800, 600)),
        monitor=2,
        settings=model.settings,
        screen=screen,
    ).sightings

    assert sighting.desktop_position == Point(-600, 300)
    assert sighting.monitor == LEFT
    assert sighting.window is None  # It may have changed since the image was made.
    assert sighting.taken_at is None


def test_an_image_must_be_exactly_the_size_of_its_monitor(
    model: FakeModel, screen: FakeScreen
) -> None:
    with pytest.raises(FindError, match="799 by 600 pixels.* 800 by 600"):
        find(
            ["the Search button"],
            image=Image.new("RGB", (799, 600)),
            monitor=2,
            settings=model.settings,
            screen=screen,
        )

    assert model.asked == []


def test_an_image_of_an_unknown_monitor_is_refused(model: FakeModel, screen: FakeScreen) -> None:
    with pytest.raises(ScreenError, match="There is no monitor 3"):
        find(["x"], image=Image.new("RGB", (9, 9)), monitor=3, settings=model.settings, screen=screen)


def test_the_command_reports_what_it_found_and_names_what_it_did_not(
    model: FakeModel, screen: FakeScreen, capsys: pytest.CaptureFixture[str]
) -> None:
    model.positions = {
        "the Search button": "[250, 500]",
        "the Upload resume button": "It is not found here",
        "the Cancel button": "[750, 500]",
    }
    mouse = FakeMouseBackend()

    options = ["--monitor", "2", "--address", model.address, "--model", "fake"]
    code = main(["find", *model.positions, *options], mouse, screen)

    printed = capsys.readouterr()
    assert code == 1
    assert printed.out.splitlines() == [
        "the Search button: (-600, 300)",
        "the Cancel button: (-200, 300)",
    ]
    assert "the Upload resume button" in printed.err
    assert "It is not found here" in printed.err
    assert mouse.calls == []


def test_the_command_succeeds_when_everything_is_found(
    model: FakeModel, screen: FakeScreen, capsys: pytest.CaptureFixture[str]
) -> None:
    model.positions["the Search button"] = "[500, 500]"

    assert main(["find", "the Search button", "--address", model.address], screen=screen) == 0

    assert capsys.readouterr().out == "the Search button: (500, 250)\n"


def test_the_printed_json_can_be_loaded_again(
    model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    window = ShownWindow("Notes \N{GHOST}", Area(0, 0, 1000, 500))
    screen = FakeScreen(Image.new("RGB", (1000, 500)), windows=[window])
    model.positions = {"the Search button": "[500, 500]", "the Cancel button": "not found"}

    code = main(
        ["find", *model.positions, "--json", "--address", model.address], screen=screen
    )

    printed = capsys.readouterr().out
    assert code == 1
    assert printed.isascii()
    finding = FindResult.model_validate_json(printed)
    [sighting] = finding.sightings
    assert sighting.desktop_position == Point(500, 250)
    assert sighting.window == window
    assert sighting.taken_at is not None
    assert [missing.description for missing in finding.not_found] == ["the Cancel button"]


def test_the_command_can_look_in_an_image_file(
    model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    file = tmp_path / "page.png"
    Image.new("RGB", (300, 200)).save(file)

    options = ["--image", str(file), "--address", model.address]
    assert main(["find", "the Search button", *options]) == 0
    assert capsys.readouterr().out == "the Search button: (150, 100) in the image\n"

    assert main(["find", "the Search button", *options, "--json"]) == 0
    [sighting] = FindResult.model_validate_json(capsys.readouterr().out).sightings
    assert sighting.taken_at == datetime.fromtimestamp(file.stat().st_mtime, UTC)


def test_the_command_can_send_everything_and_skip_the_checks(
    model: FakeModel, screen: FakeScreen
) -> None:
    model.positions["the Search button"] = "[500, 500]"

    options = ["--full-size", "--no-check", "--address", model.address]
    assert main(["find", "the Search button", *options], screen=screen) == 0

    [(_, sent)] = model.asked
    assert sent.size == (1000, 500)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--monitor", "7"], "There is no monitor 7"),
        (["--image", "missing.png"], "missing.png"),
        (["--address", "http://example.com/v1"], "not on this PC"),
        (["--address", "http://127.0.0.1:1/v1"], "could not be reached"),
    ],
)
def test_the_command_explains_what_went_wrong(
    screen: FakeScreen, capsys: pytest.CaptureFixture[str], options: list[str], message: str
) -> None:
    assert main(["find", "the Search button", *options], screen=screen) == 1

    printed = capsys.readouterr()
    assert printed.out == ""
    assert message in printed.err


def test_a_pixel_just_past_the_edge_is_outside(model: FakeModel, screen: FakeScreen) -> None:
    model.positions["the corner"] = "[500, 250]"
    in_pixels = ModelSettings(address=model.address, name="fake", answer_scale="pixels")

    result = find(["the corner"], settings=FindSettings(model=in_pixels), screen=screen)

    assert "outside the image" in result.not_found[0].reason


def test_several_positions_are_reported_as_that(model: FakeModel, screen: FakeScreen) -> None:
    model.positions["the button"] = "[100, 100] [900, 400]"

    [missing] = find(["the button"], settings=model.settings, screen=screen).not_found

    assert missing.reason == "The model gave 2 different positions for the button"


def test_a_time_without_a_time_zone_is_refused_first(model: FakeModel) -> None:
    with pytest.raises(FindError, match="time zone"):
        find(["x"], image=Image.new("RGB", (9, 9)), taken_at=datetime(2026, 1, 1))

    assert model.asked == []


def test_one_description_must_still_be_in_a_list(screen: FakeScreen) -> None:
    with pytest.raises(FindError, match="in a list"):
        find("the Search button", screen=screen)


def test_the_command_explains_an_image_it_cannot_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "page.png"
    Image.new("RGB", (300, 200)).save(file)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)

    assert main(["find", "x", "--image", str(file)]) == 1
    assert "Could not read the image" in capsys.readouterr().err
