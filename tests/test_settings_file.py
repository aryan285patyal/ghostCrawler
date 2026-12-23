import json
from pathlib import Path

import pytest

from ghostcrawler import FakeMouseBackend, MouseSettings, load_settings
from ghostcrawler import settings_file
from ghostcrawler.cli import main

NEW_VALUES = {
    "duration_s": 0.8,
    "sample_rate_hz": 60.0,
    "speed": "constant",
    "curve_std": 0.0,
    "jitter_std_px": 5.123456789,
    "jitter_spacing_px": 80.0,
    "figure": "random",
    "figure_size_px": 250.0,
    "click_hold_s": 0.2,
    "wait_before_s": 1.0,
    "wait_after_s": 0.00001,
}
STILL = ["--curve", "0", "--jitter", "0"]


@pytest.fixture
def file(config_folder: Path) -> Path:
    return config_folder / "ghostcrawler" / "settings.toml"


def write(file: Path, text: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def set_value(name: str, value: object) -> int:
    return main(["settings", "set", name, str(value)])


def test_every_setting_can_be_saved_and_shown(capsys: pytest.CaptureFixture[str]) -> None:
    assert set(NEW_VALUES) == set(MouseSettings.model_fields)
    for name, value in NEW_VALUES.items():
        assert set_value(f"mouse.{name}", value) == 0

    assert load_settings() == MouseSettings.model_validate(NEW_VALUES)
    capsys.readouterr()
    assert main(["settings", "show"]) == 0
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    for name, value in NEW_VALUES.items():
        assert [f"mouse.{name}", str(value).removesuffix(".0"), "saved"] in lines


def test_show_tells_saved_values_from_defaults(
    file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_value("mouse.jitter_std_px", 2)  # The same as the default, but saved all the same.
    capsys.readouterr()

    main(["settings", "show"])

    shown = capsys.readouterr().out
    assert str(file) in shown
    lines = [line.split() for line in shown.splitlines()]
    assert ["mouse.jitter_std_px", "2", "saved"] in lines
    assert ["mouse.duration_s", "0.5", "default"] in lines


def test_show_works_before_anything_is_saved(
    file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["settings", "show"]) == 0
    shown = capsys.readouterr().out
    assert str(file) in shown and "saved" not in shown.replace("nothing saved yet", "")
    assert not file.exists()


def test_a_saved_value_is_used_until_an_option_beats_it(file: Path) -> None:
    set_value("mouse.click_hold_s", 0.3)
    before = file.read_bytes()
    saved, chosen = FakeMouseBackend(), FakeMouseBackend()

    main(["mouse", "click"], saved)
    main(["mouse", "click", "--click-hold", "0.1"], chosen)

    assert ("wait", 0.3) in saved.calls
    assert ("wait", 0.1) in chosen.calls
    assert file.read_bytes() == before


def test_saved_values_apply_to_moves_holds_action_files_and_previews(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_value("mouse.duration_s", 0)
    set_value("mouse.wait_before_s", 7)
    actions = tmp_path / "actions.json"
    actions.write_text(json.dumps({"actions": [{"type": "move", "x": 9, "y": 9}]}))
    for command in ["mouse move 9 9", "mouse hold --for 2", f"run {actions}"]:
        mouse = FakeMouseBackend()
        assert main(command.split(" ", 3 if "run" not in command else 1), mouse) == 0
        assert mouse.calls[0] == ("wait", 7)
        assert len(mouse.moves) <= 1

    set_value("mouse.speed", "constant")
    output = tmp_path / "preview.png"
    main(["mouse", "preview", "0", "0", "200", "0", "--output", str(output), *STILL, "--seed", "1"])
    still = output.read_bytes()
    set_value("mouse.speed", "natural")
    main(["mouse", "preview", "0", "0", "200", "0", "--output", str(output), *STILL, "--seed", "1"])
    assert output.read_bytes() != still


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("mouse.duration_s", "-1", "greater than or equal to 0"),
        ("mouse.duration_s", "fast", "valid number"),
        ("mouse.duration_s", "nan", "finite number"),
        ("mouse.speed", "quick", "'natural' or 'constant'"),
        ("mouse.figure", "square", "must be none, circle, triangle or random"),
    ],
)
def test_an_invalid_value_leaves_the_file_unchanged(
    file: Path, capsys: pytest.CaptureFixture[str], name: str, value: str, problem: str
) -> None:
    set_value("mouse.curve_std", 0.1)
    before = file.read_bytes()

    assert set_value(name, value) == 1

    error = capsys.readouterr().err
    assert error.startswith(f"Error: {name}: ") and problem in error
    assert file.read_bytes() == before


@pytest.mark.parametrize("name", ["mouse.seed", "duration_s", "screen.duration_s", "mouse", ""])
def test_an_unknown_name_lists_the_valid_ones(
    file: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    assert set_value(name, 1) == 1
    error = capsys.readouterr().err
    assert all(f"mouse.{valid}" in error for valid in MouseSettings.model_fields)
    assert not file.exists()


@pytest.mark.parametrize(
    "text",
    [
        "[mouse",
        "[mouse]\nduration_s = fast",
        "[mouse]\nduration_s = -1",
        "[mouse]\nduration_s = true",
        '[mouse]\nduration_s = "1"',
        "[mouse]\ndurations = 1",
        "[mice]\nduration_s = 1",
        "mouse = 5",
        "x = " + "[" * 5000,
    ],
)
def test_a_damaged_file_is_explained_and_can_be_reset(
    file: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    write(file, text)
    mouse = FakeMouseBackend()

    for command in ["settings show", "settings set mouse.curve_std 0", "mouse click"]:
        assert main(command.split(), mouse) == 1
        error = capsys.readouterr().err
        assert str(file) in error and "settings reset" in error
        assert "Traceback" not in error
    assert mouse.calls == []
    assert file.read_text(encoding="utf-8") == text

    assert main(["settings", "reset"]) == 0
    assert load_settings() == MouseSettings()


def test_a_file_that_is_not_text_is_explained(
    file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(file, "")
    file.write_bytes(b"\xff\xfe\x00")

    assert main(["settings", "show"]) == 1
    assert str(file) in capsys.readouterr().err


def test_a_file_written_by_notepad_is_read(file: Path) -> None:
    write(file, "")
    file.write_bytes(b"\xef\xbb\xbf[mouse]\r\nduration_s = 2 # slow\r\n")

    assert load_settings().duration_s == 2


def test_reset_restores_the_defaults(capsys: pytest.CaptureFixture[str]) -> None:
    set_value("mouse.duration_s", 3)

    assert main(["settings", "reset"]) == 0
    assert load_settings() == MouseSettings()
    assert main(["settings", "reset"]) == 0  # Nothing left to reset is fine.


def test_a_folder_that_cannot_be_written_is_explained(
    file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file.parent.write_text("a file where the folder should be")

    assert set_value("mouse.duration_s", 1) == 1
    assert "Error: " in capsys.readouterr().err
    assert main(["mouse", "position"], FakeMouseBackend()) == 0


def test_python_does_not_use_saved_values_unless_asked() -> None:
    from ghostcrawler import ClickAction, perform

    set_value("mouse.click_hold_s", 0.3)
    mouse, asked = FakeMouseBackend(), FakeMouseBackend()

    perform(ClickAction(), mouse)
    perform(ClickAction(), asked, load_settings())

    assert ("wait", 0.08) in mouse.calls
    assert ("wait", 0.3) in asked.calls


def test_two_copies_saving_at_once_leave_a_whole_file(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save, replace = settings_file.save_setting, Path.replace
    interrupted: list[bool] = []

    def replace_late(self: Path, target: Path) -> Path:
        if not interrupted:
            interrupted.append(True)
            save("mouse.duration_s", "2")  # The other copy starts and finishes just before this.
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", replace_late)

    assert set_value("mouse.curve_std", 0.1) == 0
    assert load_settings().curve_std == 0.1
    assert [path.name for path in file.parent.iterdir()] == ["settings.toml"]


def test_a_failed_save_leaves_nothing_behind(file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", refuse)

    assert set_value("mouse.curve_std", 0.1) == 1
    assert list(file.parent.iterdir()) == []


def test_zeros_and_none_beat_saved_values() -> None:
    set_value("mouse.duration_s", 1)
    set_value("mouse.wait_before_s", 5)
    set_value("mouse.figure", "circle")
    mouse = FakeMouseBackend()
    options = ["--duration", "0.1", "--wait-before", "0", "--figure", "none", *STILL]

    assert main(["mouse", "move", "300", "0", *options], mouse) == 0
    assert {point.y for point in mouse.moves} == {0}
    assert ("wait", 5) not in mouse.calls


def test_check_notices_a_damaged_settings_file(
    file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(file, "[mouse")
    actions = tmp_path / "actions.json"
    actions.write_text(json.dumps({"actions": [{"type": "click"}]}))

    assert main(["run", str(actions), "--check"], FakeMouseBackend()) == 1
    assert str(file) in capsys.readouterr().err
