from pathlib import Path

import pytest

from ghostcrawler import (
    KeyboardSettings,
    MouseSettings,
    SettingsFileError,
    load_keyboard_settings,
    load_settings,
    save_settings,
)
from ghostcrawler.settings_file import list_settings, save_setting


@pytest.fixture
def file(config_folder: Path) -> Path:
    return config_folder / "ghostcrawler" / "settings.toml"


def saved_names() -> set[str]:
    return {setting.name for setting in list_settings() if setting.saved}


def test_several_settings_are_saved_together(file: Path) -> None:
    save_setting("mouse.duration_s", "0.8")

    save_settings({"mouse.curve_std": "0.1", "keyboard.words_per_minute": 60, "mouse.speed": "constant"})

    assert load_settings() == MouseSettings(duration_s=0.8, curve_std=0.1, speed="constant")
    assert load_keyboard_settings() == KeyboardSettings(words_per_minute=60)
    assert saved_names() == {
        "mouse.duration_s",
        "mouse.curve_std",
        "mouse.speed",
        "keyboard.words_per_minute",
    }


def test_the_file_is_the_same_as_when_saved_one_at_a_time(file: Path) -> None:
    changes = {"mouse.speed": "constant", "keyboard.wait_after_s": "2", "mouse.duration_s": "1"}
    for name, value in changes.items():
        save_setting(name, value)
    one_at_a_time = file.read_bytes()
    file.unlink()

    save_settings(changes)

    assert file.read_bytes() == one_at_a_time


def test_every_mistake_is_explained_and_nothing_is_saved(file: Path) -> None:
    save_setting("mouse.duration_s", "0.8")
    before = file.read_bytes()

    with pytest.raises(SettingsFileError) as caught:
        save_settings(
            {
                "mouse.curve_std": "0.1",
                "mouse.figure": "square",
                "mouse.duration_s": "-1",
                "keyboard.words_per_minute": "fast",
            }
        )

    problems = caught.value.problems
    assert set(problems) == {"mouse.figure", "mouse.duration_s", "keyboard.words_per_minute"}
    assert problems["mouse.figure"] == "must be none, circle, triangle or random"
    assert "greater than or equal to 0" in problems["mouse.duration_s"]
    for name, problem in problems.items():
        assert f"{name}: {problem}" in str(caught.value)
    assert file.read_bytes() == before


def test_an_unknown_name_saves_nothing(file: Path) -> None:
    with pytest.raises(SettingsFileError, match="no setting called 'mouse.colour'") as caught:
        save_settings({"mouse.curve_std": "0.1", "mouse.colour": "red"})

    assert caught.value.problems == {}
    assert not file.exists()


def test_a_damaged_file_is_left_as_it_was(file: Path) -> None:
    file.parent.mkdir()
    file.write_text("[mouse", encoding="utf-8")

    with pytest.raises(SettingsFileError, match="settings reset"):
        save_settings({"mouse.curve_std": "0.1"})

    assert file.read_text(encoding="utf-8") == "[mouse"


def test_a_failed_write_leaves_the_file_as_it_was(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_setting("mouse.duration_s", "0.8")
    before = file.read_bytes()

    def refuse(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", refuse)

    with pytest.raises(SettingsFileError, match="in use"):
        save_settings({"mouse.curve_std": "0.1", "mouse.duration_s": "2"})

    assert file.read_bytes() == before
    assert list(file.parent.iterdir()) == [file]


def test_no_changes_write_no_file(file: Path) -> None:
    save_settings({})

    assert not file.exists()
