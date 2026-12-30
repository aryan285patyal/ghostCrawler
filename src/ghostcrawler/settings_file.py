"""Keeps the user's own settings between runs, in a TOML file in their config folder."""

import json
import os
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, ValidationError

from ghostcrawler.model import ModelSettings, SavedModelSettings
from ghostcrawler.settings import AppsSettings, KeyboardSettings, MouseSettings
from ghostcrawler.validation import explain, plain_message


class SettingsFileError(Exception):
    """The saved settings could not be read or changed. The message is shown to the user."""

    def __init__(self, message: str, problems: Mapping[str, str] | None = None) -> None:
        super().__init__(message)
        self.problems = problems or {}
        """What is wrong with each new value that was refused, by the name of its setting."""


class SettingsFile(BaseModel):
    """Every setting, in sections. The fields that are set are the ones that are saved."""

    model_config = ConfigDict(extra="forbid")

    mouse: MouseSettings = MouseSettings()
    keyboard: KeyboardSettings = KeyboardSettings()
    apps: AppsSettings = AppsSettings()
    model: SavedModelSettings = SavedModelSettings()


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
    return read_settings().mouse


def load_keyboard_settings() -> KeyboardSettings:
    """`load_settings` for the keyboard."""
    return read_settings().keyboard


def load_apps_settings() -> AppsSettings:
    """`load_settings` for Apps."""
    return read_settings().apps


def load_model_settings() -> ModelSettings:
    """`load_settings` for the vision model."""
    return ModelSettings(**read_settings().model.model_dump(exclude_unset=True))


def list_settings(settings: SettingsFile | None = None) -> list[ShownSetting]:
    """Every setting, as saved unless given others. Raises SettingsFileError if the file is damaged."""
    settings = settings or read_settings()
    return [
        ShownSetting(
            f"{section}.{field}",
            str(value).removesuffix(".0") if isinstance(value, float) else str(value),
            field in group.model_fields_set,
        )
        for section, group in settings
        for field, value in group
    ]


def read_settings() -> SettingsFile:
    """`load_settings` for every section at once."""
    path = settings_path()
    try:
        # Notepad can put a mark at the start, which utf-8-sig skips.
        found = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
        return SettingsFile.model_validate(found, strict=True)
    except (FileNotFoundError, NotADirectoryError):
        return SettingsFile()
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
    save_settings({name: value})


def save_settings(changes: Mapping[str, object]) -> None:
    """Save several settings at once, by names such as mouse.duration_s, or none of them.

    Raises SettingsFileError, leaving the file as it was, if anything is wrong. Its `problems`
    then has every value that is not valid.
    """
    _check_names(changes)  # Before the file is read, as a wrong name is wrong whatever it has.
    changed = with_changes(read_settings(), changes)
    if changes:
        _write(changed)


def with_changes(settings: SettingsFile, changes: Mapping[str, object]) -> SettingsFile:
    """What `save_settings` would save if settings were in the file. Raises the same."""
    _check_names(changes)
    sections: dict[str, BaseModel] = {}
    messages: list[str] = []
    problems: dict[str, str] = {}
    for section, group in settings:
        new = {
            field: changes[f"{section}.{field}"]
            for field, _ in group
            if f"{section}.{field}" in changes
        }
        if not new:
            continue
        try:
            sections[section] = type(group).model_validate(group.model_dump(exclude_unset=True) | new)
        except ValidationError as invalid:
            messages.append(explain(invalid, f"{section}."))
            for problem in invalid.errors():
                name = ".".join([section, *map(str, problem["loc"][:1])])
                problems[name] = plain_message(problem)
    if messages:
        raise SettingsFileError("; ".join(messages), problems)
    return settings.model_copy(update=sections)


def _check_names(changes: Mapping[str, object]) -> None:
    names = [f"{section}.{field}" for section, group in SettingsFile() for field, _ in group]
    for name in changes:
        if name not in names:
            valid = ", ".join(names)
            raise SettingsFileError(f"There is no setting called {name!r}. The settings are: {valid}")


def reset_settings() -> None:
    """Forget every saved setting, even if the file is damaged."""
    try:
        settings_path().unlink(missing_ok=True)
    except NotADirectoryError:
        return
    except OSError as failure:
        raise SettingsFileError(f"Could not reset the settings: {failure}") from failure


def _write(settings: SettingsFile) -> None:
    # JSON and TOML write numbers, true, false and text of ordinary characters the same way.
    lines = []
    for section, group in settings:
        saved = group.model_dump(exclude_unset=True)
        if saved:
            lines.append(f"[{section}]")
            lines += [f"{name} = {json.dumps(v, ensure_ascii=False)}" for name, v in saved.items()]
            lines.append("")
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
