"""Keeps the user's own settings between runs, in a TOML file in their config folder."""

import json
import os
import sys
import tomllib
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, ValidationError

from ghostcrawler.settings import KeyboardSettings, MouseSettings
from ghostcrawler.validation import explain


class SettingsFileError(Exception):
    """The saved settings could not be read or changed. The message is shown to the user."""


class _SettingsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mouse: MouseSettings = MouseSettings()
    keyboard: KeyboardSettings = KeyboardSettings()


def settings_path() -> Path:
    if sys.platform == "win32":
        folder = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    else:
        folder = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(folder) / "ghostcrawler" / "settings.toml"


class ShownSetting(NamedTuple):
    name: str
    value: str
    saved: bool


def load_settings() -> MouseSettings:
    """The saved mouse settings, with the default for any that are not saved.

    Raises SettingsFileError if the file is damaged.
    """
    return _read().mouse


def load_keyboard_settings() -> KeyboardSettings:
    """`load_settings` for the keyboard."""
    return _read().keyboard


def show_settings() -> list[ShownSetting]:
    """Every setting. Raises SettingsFileError if the file is damaged."""
    settings = _read()
    return [
        ShownSetting(
            f"{section}.{field}", str(value).removesuffix(".0"), field in group.model_fields_set
        )
        for section, group in settings
        for field, value in group
    ]


def _read() -> _SettingsFile:
    path = settings_path()
    try:
        # Notepad can put a mark at the start, which utf-8-sig skips.
        found = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
        return _SettingsFile.model_validate(found, strict=True)
    except (FileNotFoundError, NotADirectoryError):
        return _SettingsFile()
    except ValidationError as invalid:
        problem = explain(invalid)
    except (ValueError, RecursionError) as failure:
        problem = str(failure)
    except OSError as failure:
        raise SettingsFileError(f"Could not read the settings file: {failure}") from failure
    raise SettingsFileError(
        f"The settings file {path} has a mistake: {problem}. "
        "Correct it, or run `ghostcrawler settings reset` to go back to the defaults"
    )


def save_setting(name: str, value: str) -> None:
    """Save one setting, such as mouse.duration_s.

    Raises SettingsFileError, leaving the file as it was, if anything is wrong.
    """
    names = [f"{section}.{field}" for section, group in _SettingsFile() for field, _ in group]
    if name not in names:
        valid = ", ".join(names)
        raise SettingsFileError(f"There is no setting called {name!r}. The settings are: {valid}")
    section, field = name.split(".")
    settings = _read()
    group: MouseSettings | KeyboardSettings = getattr(settings, section)
    try:
        changed = type(group).model_validate(group.model_dump(exclude_unset=True) | {field: value})
    except ValidationError as invalid:
        raise SettingsFileError(explain(invalid, f"{section}.")) from invalid
    _write(settings.model_copy(update={section: changed}))


def reset_settings() -> None:
    """Forget every saved setting, even if the file is damaged."""
    try:
        settings_path().unlink(missing_ok=True)
    except NotADirectoryError:
        return
    except OSError as failure:
        raise SettingsFileError(f"Could not reset the settings: {failure}") from failure


def _write(settings: _SettingsFile) -> None:
    # The values are only numbers and simple words, which JSON and TOML write the same way.
    lines = []
    for section, group in settings:
        saved = group.model_dump(exclude_unset=True)
        if saved:
            lines += [f"[{section}]", *(f"{k} = {json.dumps(v)}" for k, v in saved.items()), ""]
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written beside it and then swapped in, so that a failure cannot leave half a file.
        # The name is a new one each time, in case two copies of the program save at once.
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".new", delete=False
        ) as unfinished:
            unfinished.write("\n".join(lines))
        try:
            Path(unfinished.name).replace(path)
        except OSError:
            Path(unfinished.name).unlink(missing_ok=True)
            raise
    except OSError as failure:
        raise SettingsFileError(f"Could not save the settings: {failure}") from failure
