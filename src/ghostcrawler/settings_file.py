"""Keeps the user's own MouseSettings between runs, in a TOML file in their config folder."""

import json
import os
import sys
import tomllib
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, ConfigDict, ValidationError

from ghostcrawler.settings import MouseSettings
from ghostcrawler.validation import explain

NAME_PREFIX = "mouse."


class SettingsFileError(Exception):
    """The saved settings could not be read or changed. The message is shown to the user."""


class _SettingsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mouse: MouseSettings = MouseSettings()


def settings_path() -> Path:
    if sys.platform == "win32":
        folder = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    else:
        folder = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(folder) / "ghostcrawler" / "settings.toml"


def load_settings() -> MouseSettings:
    """The saved settings, with the default for any that are not saved.

    `model_fields_set` tells which are saved. Raises SettingsFileError if the file is damaged.
    """
    path = settings_path()
    try:
        # Notepad can put a mark at the start, which utf-8-sig skips.
        found = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
        return _SettingsFile.model_validate(found, strict=True).mouse
    except (FileNotFoundError, NotADirectoryError):
        return MouseSettings()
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


def save_setting(name: str, value: str) -> MouseSettings:
    """Save one setting, such as mouse.duration_s, and return them all.

    Raises SettingsFileError, leaving the file as it was, if anything is wrong.
    """
    field = name.removeprefix(NAME_PREFIX)
    if not name.startswith(NAME_PREFIX) or field not in MouseSettings.model_fields:
        valid = ", ".join(NAME_PREFIX + known for known in MouseSettings.model_fields)
        raise SettingsFileError(f"There is no setting called {name!r}. The settings are: {valid}")
    saved = load_settings().model_dump(exclude_unset=True)
    try:
        settings = MouseSettings.model_validate(saved | {field: value})
    except ValidationError as invalid:
        raise SettingsFileError(explain(invalid, NAME_PREFIX)) from invalid
    _write(settings)
    return settings


def reset_settings() -> None:
    """Forget every saved setting, even if the file is damaged."""
    try:
        settings_path().unlink(missing_ok=True)
    except NotADirectoryError:
        return
    except OSError as failure:
        raise SettingsFileError(f"Could not reset the settings: {failure}") from failure


def _write(settings: MouseSettings) -> None:
    # The values are only numbers and simple words, which JSON and TOML write the same way.
    saved = settings.model_dump(exclude_unset=True)
    lines = [f"{name} = {json.dumps(value)}" for name, value in saved.items()]
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written beside it and then swapped in, so that a failure cannot leave half a file.
        # The name is a new one each time, in case two copies of the program save at once.
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".new", delete=False
        ) as unfinished:
            unfinished.write("\n".join(["[mouse]", *lines, ""]))
        try:
            Path(unfinished.name).replace(path)
        except OSError:
            Path(unfinished.name).unlink(missing_ok=True)
            raise
    except OSError as failure:
        raise SettingsFileError(f"Could not save the settings: {failure}") from failure
