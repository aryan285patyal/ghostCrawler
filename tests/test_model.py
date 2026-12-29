import base64
import io
import json
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pydantic import ValidationError

from ghostcrawler import (
    Area,
    FakeScreen,
    ModelAnswer,
    ModelError,
    ModelSettings,
    NoPositionError,
    ask,
)
from ghostcrawler.cli import main
from ghostcrawler.model import opener_for


class FakeModel:
    """A model server on this PC that always gives the same reply, and keeps what it was sent."""

    def __init__(self) -> None:
        self.reply = '{"x": 512, "y": 300}'
        self.status = 200
        self.body: bytes | None = None
        """Sent instead of a proper answer holding the reply, if given."""
        self.headers: dict[str, str] = {}
        self.delay = threading.Event()
        self.delay.set()
        self.paths: list[str] = []
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                fake.paths.append(self.path)
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append(json.loads(body))
                fake.delay.wait(5)
                answer = {"choices": [{"message": {"role": "assistant", "content": fake.reply}}]}
                self.send_response(fake.status)
                for name, value in fake.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                body = json.dumps(answer).encode() if fake.body is None else fake.body
                try:
                    self.wfile.write(body)
                except OSError:
                    pass  # The other end stopped waiting.

            def log_message(self, *_: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.settings = ModelSettings(address=self.address, name="fake")


@pytest.fixture
def model() -> Iterator[FakeModel]:
    fake = FakeModel()
    threading.Thread(target=fake.server.serve_forever, args=(0.01,), daemon=True).start()
    yield fake
    fake.delay.set()
    fake.server.shutdown()
    fake.server.server_close()


SCREEN = Image.new("RGB", (640, 400), "navy")


def test_the_answer_is_exactly_what_the_model_stated(model: FakeModel) -> None:
    answer = ask(SCREEN, "the Search button", model.settings)

    assert (answer.x, answer.y) == (512, 300)
    assert answer.reply == '{"x": 512, "y": 300}'
    assert answer.model == "fake"
    assert answer.scale == "0-1000"
    assert (answer.image_width, answer.image_height) == (640, 400)


def test_the_model_is_sent_the_whole_image_and_the_description(model: FakeModel) -> None:
    ask(SCREEN, "the Search button", model.settings)

    [request] = model.requests
    [message] = request["messages"]
    text, picture = message["content"]
    assert model.paths == ["/v1/chat/completions"]
    assert request["model"] == "fake"
    assert "the Search button" in text["text"]
    kind, data = picture["image_url"]["url"].split(",")
    assert kind == "data:image/png;base64"
    with Image.open(io.BytesIO(base64.b64decode(data))) as sent:
        assert sent.size == (640, 400)
        assert sent.getpixel((0, 0)) == (0, 0, 128)


@pytest.mark.parametrize(
    ("reply", "x", "y"),
    [
        ('```json\n{"x": 512, "y": 300}\n```', 512, 300),
        ('Here it is: {"x": 51.25, "y": 0}. Anything else?', 51.25, 0),
        ('[{"x": 512, "y": 300}]', 512, 300),
        ('{"label": "Search", "x": 512, "y": 300}', 512, 300),
        ("(512, 300)", 512, 300),
        ("The button is at (512,300).", 512, 300),
        ("[512, 300]", 512, 300),
        ('{"point_2d": [512, 300], "label": "Search"}', 512, 300),
        # Boxes, given as left, top, right and bottom, answer with their middle.
        ("[500, 280, 524, 321]", 512, 300.5),
        ("(500, 280, 524, 320)", 512, 300),
        ('```json\n[{"bbox_2d": [500, 280, 524, 320], "label": "Search"}]\n```', 512, 300),
        ("(-3, 1001)", -3, 1001),
        ('{"x1": 500, "y1": 280, "x2": 524, "y2": 320}', 512, 300),
        ('{"result": {"x": 512, "y": 300}}', 512, 300),
        ('{"label": "Not found", "x": 512, "y": 300, "image_size": [1000, 900]}', 512, 300),
        ('Maybe (9, 9)?</think>{"x": 512, "y": 300}', 512, 300),
        ('<think>Is it (9, 9)? No.</think>\n{"x": 512, "y": 300}', 512, 300),
        ('{"x": 512, "y": 300}\n\nSo it is at (512, 300).', 512, 300),
        # Thinking aloud, about the format and with sums.
        ("As asked, in the format `[x, y]`.\nCenter x = (500 + 524) / 2 = 512\n\n[512, 300]", 512, 300),
        ('The format is {"x": x, "y": y} or (X,Y), so: [512, 300]', 512, 300),
    ],
)
def test_common_reply_shapes_are_understood(
    model: FakeModel, reply: str, x: float, y: float
) -> None:
    model.reply = reply

    answer = ask(SCREEN, "the Search button", model.settings)

    assert (answer.x, answer.y) == (x, y)
    assert answer.reply == reply


@pytest.mark.parametrize(
    "reply",
    [
        "There is no Search button.",
        "",
        "{}",
        '{"x": 512}',
        '{"x": null, "y": null}',
        '{"x": true, "y": false}',
        '{"x": NaN, "y": Infinity}',
        "[1, 2, 3]",
        "[" * 5000,
        "[" * 5000 + "]" * 5000,
        "[1" + "0" * 400 + ", 2, 3, 4]",
        # Holds numbers, but not a position that can be trusted.
        '{"x": 512, "y": 300, "size": [20, 10],}',
        "{'x': 512, 'y': 300, 'size': [20, 10]}",
        '{"x": "512", "y": "300", "size": [20, 10]}',
        '{"x": [500, 524], "y": 300}',
        '{"size": [20, 10]}',
        '{"x": 500, "y": 280, "width": 24, "height": 40}',
        "The cell (3, 4) is not found",
        "The answer has the format [x, y].",
        "In the format [x, y]: [512, y]",
        "In the format [x, y]: not found",
        # Shows its working, but the position is a corner.
        "The top-left corner is [100, 300]. Center x = (100 + 200) / 2 = 150, y = 320",
        "In the format [x, y]: the corner is [100, 300], so the center is x = 150, y = 320.",
        "The corner is [100, 300], so x is (100 + 200)",
        "[51[x, y]2, 300]",
        "<think>Maybe (9, 9)",
        "<think>Maybe (9, 9)? No.</think>not found",
    ],
)
def test_a_reply_without_a_position_is_an_error_that_shows_it(
    model: FakeModel, reply: str
) -> None:
    model.reply = reply

    with pytest.raises(NoPositionError) as unusable:
        ask(SCREEN, "the Search button", model.settings)

    assert "the Search button" in str(unusable.value)
    assert reply in str(unusable.value)
    assert unusable.value.reply == reply


def test_several_positions_are_refused_rather_than_guessed_between(model: FakeModel) -> None:
    model.reply = '[{"bbox_2d": [0, 0, 10, 10]}, {"bbox_2d": [50, 50, 60, 60]}]'

    with pytest.raises(NoPositionError, match="2 different positions"):
        ask(SCREEN, "the Apply button", model.settings)


def prompt_sent(model: FakeModel) -> str:
    text: str = model.requests[-1]["messages"][0]["content"][0]["text"]
    return text


def test_the_answer_scale_is_a_setting_that_the_model_is_told(model: FakeModel) -> None:
    pixels = model.settings.model_copy(update={"answer_scale": "pixels"})

    assert ask(SCREEN, "the Search button", model.settings).scale == "0-1000"
    assert "from 0 to 1000" in prompt_sent(model)
    assert ask(SCREEN, "the Search button", pixels).scale == "pixels"
    assert "640 by 400 pixels" in prompt_sent(model)


def test_the_prompt_is_a_setting(model: FakeModel) -> None:
    settings = model.settings.model_copy(update={"prompt": "Click {description}! {x}"})

    ask(SCREEN, "the {scale} label", settings)

    assert prompt_sent(model) == "Click the {scale} label! {x}"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("answer_scale", "0-100"),
        ("prompt", "Where is it?"),
        ("timeout_s", 0),
        ("name", ""),
        ("address", "localhost:11434"),
        ("address", "file:///etc/passwd"),
        ("address", "http://"),
        ("address", "http://localhost:port/v1"),
        ("address", "http://a..b/v1"),
        ("address", "http://localhost/é"),
    ],
)
def test_a_wrong_setting_is_refused(field: str, value: Any) -> None:
    with pytest.raises(ValidationError, match=field):
        ModelSettings.model_validate({field: value})


def test_an_empty_description_is_refused_before_asking(model: FakeModel) -> None:
    with pytest.raises(ModelError, match="Describe"):
        ask(SCREEN, "  ", model.settings)

    assert model.requests == []


def test_a_server_that_is_not_running_is_named() -> None:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{unused.getsockname()[1]}/v1"

        with pytest.raises(ModelError) as failed:
            ask(SCREEN, "the Search button", ModelSettings(address=address))

    assert address in str(failed.value)
    assert "Is it running?" in str(failed.value)


def test_a_server_that_takes_too_long_is_named(model: FakeModel) -> None:
    model.delay.clear()
    settings = model.settings.model_copy(update={"timeout_s": 0.1})

    with pytest.raises(ModelError, match="did not answer within 0.1 seconds") as failed:
        ask(SCREEN, "the Search button", settings)

    assert model.address in str(failed.value)


def test_a_server_that_stalls_while_refusing_is_named() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        address = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
        connections = []

        def refuse_and_stall() -> None:
            connection, _ = server.accept()
            connections.append(connection)
            connection.sendall(b"HTTP/1.1 500 Oops\r\nContent-Length: 100\r\n\r\nhalf")

        threading.Thread(target=refuse_and_stall, daemon=True).start()
        with pytest.raises(ModelError, match="did not answer within 0.3 seconds") as failed:
            ask(SCREEN, "Save", ModelSettings(address=address, timeout_s=0.3))

    assert address in str(failed.value)
    for connection in connections:
        connection.close()


def test_what_the_server_says_is_wrong_is_passed_on(model: FakeModel) -> None:
    model.status = 404
    model.body = b'{"error": {"message": "model \'fake\' not found"}}'

    with pytest.raises(ModelError, match="404.*model 'fake' not found") as failed:
        ask(SCREEN, "the Search button", model.settings)

    assert model.address in str(failed.value)


@pytest.mark.parametrize("body", [b"<html>", b"[]", b'{"choices": []}', b"\xff"])
def test_something_else_at_the_address_is_an_error(model: FakeModel, body: bytes) -> None:
    model.body = body

    with pytest.raises(ModelError, match="not an OpenAI-compatible answer") as failed:
        ask(SCREEN, "the Search button", model.settings)

    assert model.address in str(failed.value)


def test_a_model_that_says_nothing_gives_no_position(model: FakeModel) -> None:
    model.body = b'{"choices": [{"message": {"content": null}}]}'

    with pytest.raises(NoPositionError, match="nothing"):
        ask(SCREEN, "the Search button", model.settings)


@pytest.mark.parametrize(
    "address",
    [
        "http://192.168.1.20:11434/v1",
        "https://api.example.com/v1",
        "http://127.0.0.1.example.com/v1",
        "http://localhost@example.com/v1",
        "http://0.0.0.0:11434/v1",
    ],
)
def test_screenshots_stay_on_this_pc_unless_allowed(address: str) -> None:
    with pytest.raises(ValidationError, match="not on this PC"):
        ModelSettings(address=address)

    assert ModelSettings(address=address, allow_remote=True).address == address


@pytest.mark.parametrize("name", ["qwen3.5:cloud", "gpt-oss:120b-cloud"])
def test_ollama_models_that_run_in_the_cloud_count_as_remote(name: str) -> None:
    with pytest.raises(ValidationError, match="not on this PC"):
        ModelSettings(name=name)

    assert ModelSettings(name=name, allow_remote=True).name == name


def test_changing_checked_settings_does_not_get_around_the_check(model: FakeModel) -> None:
    changed = model.settings.model_copy(update={"address": "http://192.168.1.20:11434/v1"})

    with pytest.raises(ValidationError, match="not on this PC"):
        ask(SCREEN, "Save", changed)


@pytest.mark.parametrize(
    "address", ["http://localhost:11434/v1", "http://127.0.0.1:8080/v1/", "http://[::1]:8080/v1"]
)
def test_this_pc_is_always_allowed(address: str) -> None:
    assert ModelSettings(address=address).address == address


def test_localhost_does_not_wait_for_an_address_that_nothing_listens_on(model: FakeModel) -> None:
    # Windows tries ::1 first, and takes 2 seconds to give up on it.
    settings = ModelSettings(address=model.address.replace("127.0.0.1", "localhost"))
    assert "localhost" in settings.address

    began = time.perf_counter()
    assert ask(SCREEN, "the Search button", settings).x == 512

    assert time.perf_counter() - began < 1


def test_localhost_finds_a_server_that_listens_only_on_ipv6() -> None:
    class Server6(HTTPServer):
        address_family = socket.AF_INET6

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(str(self.headers["Host"]).encode())

        def log_message(self, *_: object) -> None:
            pass

    with Server6(("::1", 0), Handler) as server:
        threading.Thread(target=server.handle_request, daemon=True).start()
        address = f"http://localhost:{server.server_port}/"

        with opener_for(address).open(address, timeout=10) as response:
            assert response.read().decode() == f"localhost:{server.server_port}"


def test_a_local_model_is_not_reached_through_a_proxy(
    model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)

    assert ask(SCREEN, "the Search button", model.settings).x == 512


def test_a_redirect_is_not_followed(model: FakeModel) -> None:
    model.status = 302
    model.headers = {"Location": model.address + "/elsewhere"}

    with pytest.raises(ModelError, match="302"):
        ask(SCREEN, "the Search button", model.settings)

    assert model.paths == ["/v1/chat/completions"]


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    file = tmp_path / "screen.png"
    Image.new("RGB", (640, 400), "navy").save(file)
    return file


def test_the_command_prints_the_models_own_numbers(
    model: FakeModel, picture: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["model", "ask", "the Search button", "--image", str(picture)]

    exit_code = main([*command, "--address", model.address, "--model", "fake"])

    assert exit_code == 0
    assert capsys.readouterr().out == "512 300 on a scale of 0 to 1000 across the image\n"
    assert "the Search button" in prompt_sent(model)


def test_every_option_reaches_the_model(
    model: FakeModel, picture: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["model", "ask", "Save", "--image", str(picture), "--address", model.address]
    options = ["--model", "other", "--prompt", "{description}: {scale}", "--answer-scale", "pixels"]

    assert main([*command, *options, "--timeout", "5"]) == 0

    assert model.requests[-1]["model"] == "other"
    assert prompt_sent(model).startswith("Save: ")
    assert "640 by 400 pixels" in prompt_sent(model)
    assert capsys.readouterr().out == "512 300 in pixels of the image\n"


def test_json_can_be_loaded_back(
    model: FakeModel, picture: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model.reply = '保存: {"x": 512, "y": 300}'
    command = ["model", "ask", "Save", "--image", str(picture), "--address", model.address]

    assert main([*command, "--json"]) == 0

    output = capsys.readouterr().out
    assert output.isascii()  # Windows cannot pipe every character to another program.
    answer = ModelAnswer.model_validate_json(output)
    assert answer.reply == model.reply
    assert (answer.x, answer.y, answer.image_width) == (512, 300, 640)


def test_without_an_image_the_chosen_monitor_is_captured(
    model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    screen = FakeScreen(
        Image.new("RGB", (500, 200), "white"), [Area(0, 0, 300, 200), Area(300, 0, 500, 100)]
    )
    command = ["model", "ask", "Save", "--address", model.address, "--answer-scale", "pixels"]

    assert main(command, screen=screen) == 0
    assert "300 by 200 pixels" in prompt_sent(model)
    assert main([*command, "--monitor", "2"], screen=screen) == 0
    assert "200 by 100 pixels" in prompt_sent(model)
    assert main([*command, "--monitor", "3"], screen=screen) == 1
    assert "There is no monitor 3" in capsys.readouterr().err


def test_problems_are_explained(
    model: FakeModel, picture: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def error(*options: str, image: Path = picture) -> str:
        assert main(["model", "ask", "Save", "--image", str(image), *options]) == 1
        output = capsys.readouterr()
        assert output.out == ""
        return output.err

    model.reply = "not found"
    assert "gave no position for Save. It replied: not found" in error("--address", model.address)
    remote = error("--address", "http://192.168.1.20:11434/v1")
    assert remote.startswith("Error: http://192.168.1.20:11434/v1 is not on this PC")
    assert error("--timeout", "0").startswith("Error: timeout_s: ")
    assert "missing.png" in error(image=tmp_path / "missing.png")
    assert model.requests[1:] == []


def test_a_remote_address_can_be_allowed(
    picture: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("no_proxy", "*")
    # Not an address of this PC, and nothing answers there.
    command = ["model", "ask", "Save", "--image", str(picture), "--address", "http://0.0.0.0:9/v1"]

    assert main(command) == 1
    assert "not on this PC" in capsys.readouterr().err
    assert main([*command, "--allow-remote"]) == 1
    assert "could not be reached" in capsys.readouterr().err
