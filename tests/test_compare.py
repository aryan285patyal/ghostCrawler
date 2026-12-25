"""Comparing models on a test set, with a server whose models answer as each test decides."""

import base64
import io
import json
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from ghostcrawler import Area, FindSettings, ModelSettings, Point, TestSetError
from ghostcrawler.cli import main
from ghostcrawler.compare import Counts, ModelReport, compare
from ghostcrawler.ollama import unload_others
from ghostcrawler.test_set import (
    MarkedImage,
    Question,
    TestSet,
    images_in,
    load_test_set,
    save_test_set,
)

SEARCH = Question(description="the Search button", boxes=(Area(100, 100, 201, 151),))
CANCEL = Question(description="the Cancel button", boxes=(Area(500, 300, 601, 351),))
UPLOAD = Question(description="the Upload button", boxes=())
HELP = Question(description="the Help link", boxes=())
DELETE = Question(
    description="a Delete button", boxes=(Area(10, 10, 21, 21), Area(10, 400, 21, 411))
)

ALL_RIGHT = {
    "the Search button": "[150, 250]",  # Its middle, (150, 125) in an image of 1000 by 500.
    "the Cancel button": "[550, 650]",
    "the Upload button": "not found",
    "the Help link": "not found",
    "a Delete button": "[15, 810]",
}


class Server:
    """An Ollama server. A model that is not in answers is not installed."""

    def __init__(self) -> None:
        self.answers: dict[str, dict[str, str]] = {}
        self.broken: dict[str, set[str]] = {}
        """The descriptions for which each model gives an error instead."""
        self.loaded: list[str] = []
        self.asked: list[tuple[str, str]] = []
        self.sizes: set[tuple[int, int]] = set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send(200, {"models": [{"name": name} for name in fake.loaded]})

            def do_POST(self) -> None:
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                name = request["model"]
                if self.path == "/api/generate":
                    assert request["keep_alive"] == 0
                    fake.loaded.remove(name)
                    self.send(200, {"done": True})
                    return
                text, picture = request["messages"][0]["content"]
                fake.asked.append((name, text["text"]))
                png = base64.b64decode(picture["image_url"]["url"].partition(",")[2])
                if "center point" in text["text"]:
                    fake.sizes.add(Image.open(io.BytesIO(png)).size)
                if name not in fake.answers:
                    self.send(404, {"error": "model not found"})
                elif any(each in text["text"] for each in fake.broken.get(name, ())):
                    self.send(500, {"error": "out of memory"})
                else:
                    if name not in fake.loaded:
                        fake.loaded.append(name)
                    reply = fake.reply(name, text["text"])
                    self.send(200, {"choices": [{"message": {"content": reply}}]})

            def send(self, code: int, body: Any) -> None:
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *_: object) -> None:
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.http.server_port}/v1"

    def reply(self, model: str, question: str) -> str:
        if "center point" not in question:
            return "yes"
        return next(said for thing, said in self.answers[model].items() if thing in question)

    def model(self, name: str) -> FindSettings:
        return FindSettings(model=ModelSettings(address=self.address, name=name))


@pytest.fixture
def server() -> Iterator[Server]:
    fake = Server()
    threading.Thread(target=fake.http.serve_forever, args=(0.01,), daemon=True).start()
    yield fake
    fake.http.shutdown()
    fake.http.server_close()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Two marked screenshots, with every kind of question."""
    for name in ("a.png", "b.png"):
        Image.new("RGB", (1000, 500), "navy").save(tmp_path / name)
    marked = (
        MarkedImage(file="a.png", questions=(SEARCH, UPLOAD, DELETE)),
        MarkedImage(file="b.png", questions=(CANCEL, HELP)),
    )
    save_test_set(tmp_path, TestSet(images=marked))
    return tmp_path


def test_a_model_that_is_always_right(server: Server, folder: Path) -> None:
    server.answers["good"] = ALL_RIGHT

    [report] = compare(folder, [server.model("good")], video_memory=lambda _: None)

    assert report.gave_up is None and report.video_memory_bytes is None
    summary = report.summary
    assert summary.one == Counts(right=2)
    assert summary.missing == Counts(right=2)
    assert summary.several == Counts(right=1)
    assert (summary.typical_px, summary.largest_px) == (0, 0)
    assert [each.question for each in report.answers] == [SEARCH, UPLOAD, DELETE, CANCEL, HELP]


def test_each_kind_of_mistake_is_counted_apart(server: Server, folder: Path) -> None:
    server.answers["poor"] = {
        "the Search button": "[180, 330]",  # (180, 165) is below the box, 50 px from its middle.
        "the Cancel button": "[550, 670]",  # (550, 335) is in it, 10 px from its middle.
        "the Upload button": "[1, 1]",
        "the Help link": "not found",
        "a Delete button": "[12, 24], [12, 810]",  # Pointing at both is pointing at neither.
    }

    [report] = compare(folder, [server.model("poor")], video_memory=lambda _: None)

    summary = report.summary
    assert summary.one == Counts(right=1, wrong=1)
    assert summary.missing == Counts(right=1, wrong=1)
    assert summary.several == Counts(many=1)
    assert (summary.typical_px, summary.largest_px) == (30, 50)
    search = report.answers[0]
    assert (search.position, search.from_middle_px) == (Point(180, 165), 50)
    assert "2 different positions" in (report.answers[2].reason or "")


def test_times_and_memory(server: Server, folder: Path) -> None:
    server.answers["good"] = ALL_RIGHT
    used = iter([5, 7, 6, 6, 6, 6])

    [report] = compare(folder, [server.model("good")], video_memory=lambda _: next(used))

    assert report.video_memory_bytes == 7
    times = sorted(each.time_s for each in report.answers)
    assert report.summary.typical_s == times[2] and report.summary.longest_s == times[4]
    changed = [
        each.model_copy(update={"time_s": s, "verdict": o})
        for each, s, o in zip(
            report.answers, (4, 2, 9, 3, 120), ("right", "wrong", "right", "right", "failed")
        )
    ]
    summary = report.model_copy(update={"answers": tuple(changed)}).summary
    assert (summary.typical_s, summary.longest_s) == (3.5, 9)


def test_a_model_that_does_not_load_leaves_the_others(server: Server, folder: Path) -> None:
    server.answers |= {"first": ALL_RIGHT, "last": ALL_RIGHT}
    models = [server.model(name) for name in ("first", "not installed", "last")]

    first, middle, last = compare(folder, models, video_memory=lambda _: None)

    assert first.summary.one == last.summary.one == Counts(right=2)
    assert middle.not_asked == 5
    assert middle.answers == () and middle.gave_up and "model not found" in middle.gave_up


def test_one_failed_answer_does_not_end_a_model(server: Server, folder: Path) -> None:
    server.answers["shaky"] = ALL_RIGHT
    server.broken["shaky"] = {"the Search button"}

    [report] = compare(folder, [server.model("shaky")], video_memory=lambda _: None)

    assert report.gave_up is None
    assert report.summary.one == Counts(right=1, failed=1)
    assert report.summary.one.answered == 1


def test_a_model_that_keeps_failing_is_given_up_on(server: Server, folder: Path) -> None:
    server.answers["bad"] = ALL_RIGHT
    server.broken["bad"] = {"button"}  # The first four questions.

    [report] = compare(folder, [server.model("bad")], video_memory=lambda _: None)

    assert (len(report.answers), report.not_asked) == (3, 2)
    assert report.gave_up and "3 times in a row" in report.gave_up
    assert "out of memory" in report.gave_up


def test_other_models_are_unloaded_but_not_the_one_that_is_next(
    server: Server, folder: Path
) -> None:
    server.answers |= {"one": ALL_RIGHT, "two": ALL_RIGHT}
    server.loaded = ["left over", "one:latest"]
    seen = []

    def video_memory(_: str) -> None:
        seen.append(list(server.loaded))

    for _ in compare(folder, [server.model("one"), server.model("two")], video_memory=video_memory):
        pass

    assert seen[0] == ["one:latest", "one"]
    assert seen[-1] == ["two"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda folder: (folder / "b.png").unlink(), "Could not read the image"),
        (lambda folder: (folder / "b.png").write_text("no"), "Could not read the image"),
        (
            lambda folder: Image.new("RGB", (550, 500)).save(folder / "b.png"),
            "b.png: the box of the Cancel button is outside the image",
        ),
        (lambda folder: save_test_set(folder, TestSet()), "Nothing is marked"),
        (lambda folder: (folder / "test-set.json").write_text("{"), "has mistakes"),
        (
            lambda folder: (folder / "test-set.json").write_text(
                '{"images": [{"file": "../a.png", "questions": []}]}'
            ),
            "the name of a file in the folder itself",
        ),
    ],
)
def test_a_test_set_with_a_mistake_is_refused_before_any_model_is_asked(
    server: Server, folder: Path, change: Any, message: str
) -> None:
    server.answers["good"] = ALL_RIGHT
    change(folder)

    with pytest.raises(TestSetError, match=message):
        next(compare(folder, [server.model("good")]))

    assert server.asked == []


def test_marks_are_read_back_as_they_were_saved(folder: Path) -> None:
    [first, second] = load_test_set(folder).images

    assert first.questions == (SEARCH, UPLOAD, DELETE)
    assert [each.kind for each in first.questions] == ["one", "missing", "several"]
    assert second.file == "b.png"
    assert images_in(folder) == ["a.png", "b.png"]


def test_git_adds_nothing_from_a_test_folder(folder: Path, server: Server) -> None:
    server.answers["good"] = ALL_RIGHT
    subprocess.run(["git", "init", "-q", folder.parent], check=True)
    main(["model", "compare", str(folder), "--address", server.address, "--model", "good"])

    subprocess.run(["git", "-C", folder.parent, "add", "-A"], check=True)

    staged = subprocess.run(
        ["git", "-C", folder.parent, "ls-files", folder.name], check=True, capture_output=True
    )
    assert staged.stdout == b""


@pytest.mark.parametrize("own", [".git", ".gitignore"])
def test_a_folder_with_other_uses_is_refused_and_left_as_it_is(tmp_path: Path, own: str) -> None:
    if own == ".git":
        (tmp_path / own).mkdir()
    else:
        (tmp_path / own).write_text("dist/\n")

    with pytest.raises(TestSetError, match="only for a test set"):
        save_test_set(tmp_path, TestSet())

    assert [each.name for each in tmp_path.iterdir()] == [own]


def test_the_command_prints_a_table_and_saves_everything(
    server: Server, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers |= {"good": ALL_RIGHT, "blind": dict.fromkeys(ALL_RIGHT, "not found")}
    models = ["--model", "good", "--model", "blind", "--model", "absent"]

    code = main(["model", "compare", str(folder), "--address", server.address, *models])

    said = capsys.readouterr()
    assert code == 1  # One of them could not be asked.
    rows = {line[:24].strip(): line[24:].split("  ") for line in said.out.splitlines()}
    found = [cell.strip() for cell in rows["One match: found"] if cell.strip()]
    assert found == ["2 of 2", "0 of 2", "-"]
    assert "good: 5 of 5, the Help link" in said.err
    assert "absent: The model server" in said.err
    [file] = (folder / "results").iterdir()
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert [each["settings"]["model"]["name"] for each in saved["reports"]] == [
        "good",
        "blind",
        "absent",
    ]
    assert saved["reports"][0]["summary"]["one"]["right"] == 2
    assert saved["reports"][0]["answers"][0]["position"] == {"x": 150, "y": 125}


def test_a_model_can_have_its_own_answer_scale(
    server: Server, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # In pixels of the half-size image that it is sent.
    server.answers["org/a:1b"] = ALL_RIGHT | {"the Search button": "[75, 62]"}
    server.answers["b"] = ALL_RIGHT
    models = ["--model", "org/a:1b=pixels", "--model", "b"]

    assert main(["model", "compare", str(folder), "--address", server.address, *models]) == 0

    [file] = (folder / "results").iterdir()
    a, b = json.loads(file.read_text(encoding="utf-8"))["reports"]
    assert a["answers"][0]["verdict"] == b["answers"][0]["verdict"] == "right"
    assert a["settings"]["model"]["name"] == "org/a:1b"


def test_stopping_keeps_the_models_that_were_done(
    server: Server,
    folder: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server.answers |= {"done": ALL_RIGHT, "stopped": ALL_RIGHT}

    def stop_at_the_second(step: str) -> None:
        if step.startswith("stopped: 2"):
            raise KeyboardInterrupt

    monkeypatch.setattr("ghostcrawler.cli_compare._tell", stop_at_the_second)
    models = ["--model", "done", "--model", "stopped"]

    assert main(["model", "compare", str(folder), "--address", server.address, *models]) == 1

    said = capsys.readouterr()
    assert "Stopped" in said.err and "2 of 2" in said.out
    [file] = (folder / "results").iterdir()
    assert len(json.loads(file.read_text(encoding="utf-8"))["reports"]) == 1


def test_images_are_sent_as_find_sends_them(server: Server, folder: Path) -> None:
    server.answers["good"] = ALL_RIGHT

    reports: list[ModelReport] = list(compare(folder, [server.model("good")]))

    assert server.sizes == {(500, 250)}
    assert len([1 for _, question in server.asked if "very center" in question]) == 3
    assert reports[0].settings.check


@pytest.mark.parametrize("name", ["evil.example/v1", "x-cloud"])
def test_a_remote_model_is_refused(
    folder: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    where = ["--address", f"http://{name}"] if "/" in name else ["--model", name]

    assert main(["model", "compare", str(folder), *where]) == 1
    assert "not on this PC" in capsys.readouterr().err


def test_a_folder_that_lets_some_images_through_to_git_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("*\n!*.png\n")

    with pytest.raises(TestSetError, match="only for a test set"):
        save_test_set(tmp_path, TestSet())


def test_images_that_are_already_in_git_are_noticed(server: Server, folder: Path) -> None:
    server.answers["good"] = ALL_RIGHT
    subprocess.run(["git", "init", "-q", folder.parent], check=True)
    subprocess.run(["git", "-C", folder.parent, "add", "-f", f"{folder.name}/a.png"], check=True)

    with pytest.raises(TestSetError, match="a.png is already in git"):
        next(compare(folder, [server.model("good")]))

    assert server.asked == []


def test_the_wrong_folder_is_left_as_it_is(tmp_path: Path) -> None:
    (tmp_path / "work.txt").write_text("mine")

    assert main(["model", "compare", str(tmp_path)]) == 1

    assert [each.name for each in tmp_path.iterdir()] == ["work.txt"]


def test_an_image_that_goes_during_the_run_loses_nothing_else(
    server: Server,
    folder: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server.answers |= {"first": ALL_RIGHT, "second": ALL_RIGHT}

    def lose_an_image(step: str) -> None:
        if step.startswith("second: 2"):
            (folder / "b.png").unlink()

    monkeypatch.setattr("ghostcrawler.cli_compare._tell", lose_an_image)
    models = ["--model", "first", "--model", "second"]

    assert main(["model", "compare", str(folder), "--address", server.address, *models]) == 1

    said = capsys.readouterr()
    assert "second: Could not read the image" in said.err
    [found] = [line for line in said.out.splitlines() if "One match: found" in line]
    assert found.split("  ")[-1].strip() == "1 of 1" and "2 of 2" in found
    [not_asked] = [line for line in said.out.splitlines() if "Not asked" in line]
    assert not_asked.split()[-2:] == ["0", "2"]


def test_results_that_cannot_be_saved_are_still_printed(
    server: Server, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers["good"] = ALL_RIGHT
    (folder / "results").write_text("in the way")

    assert main(
        ["model", "compare", str(folder), "--address", server.address, "--model", "good"]
    ) == 1

    said = capsys.readouterr()
    assert "2 of 2" in said.out and "Saved" not in said.out
    assert "Could not save" in said.err


def test_one_model_on_two_scales_can_be_told_apart(
    server: Server, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers["m"] = ALL_RIGHT
    models = ["--model", "m", "--model", "m=pixels"]

    main(["model", "compare", str(folder), "--address", server.address, *models])

    assert capsys.readouterr().out.splitlines()[0].split() == ["m", "m=pixels"]


def test_only_a_server_on_this_pc_is_measured_or_told_to_unload(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[object] = []
    monkeypatch.setattr("ghostcrawler.ollama._ask", lambda *each: asked.append(each))
    remote = ModelSettings(address="http://192.0.2.1:11434/v1", allow_remote=True)

    unload_others(remote)

    assert asked == []
    if sys.platform == "win32":
        from ghostcrawler.windows_video_memory import video_memory_used

        assert video_memory_used(remote.address) is None
