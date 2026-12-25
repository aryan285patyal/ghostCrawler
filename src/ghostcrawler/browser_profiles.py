"""The profiles of Chrome and Edge."""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from ghostcrawler.action_error import ActionError
from ghostcrawler.apps import App, Profile

_BROWSERS = {
    r"\google\chrome\application\chrome.exe": r"Google\Chrome\User Data",
    r"\microsoft\edge\application\msedge.exe": r"Microsoft\Edge\User Data",
}
"""How the path of each browser's program ends, and where it keeps its profiles."""
_HARMLESS = re.compile(r'\s*(--source-shortcut-location(=("[^"]*"|\S*))?\s*)?')
"""The one option that Windows' own item for a browser has. With another, such as for a website
that was made into an App or a profile, it is not simply the browser."""


class KnowsProfiles(Protocol):
    """The part of an `AppsBackend` that finding a profile needs."""

    def profiles(self, app: App) -> Sequence[Profile]: ...


def find_profile(name: str, app: App, apps: KnowsProfiles) -> Profile:
    """The App's one profile with this name, though capitals do not matter.

    It can also be a profile's folder, as the message about several shows it.
    Raises ActionError if there is not exactly one.
    """
    known = sorted(apps.profiles(app), key=lambda each: (each.name.casefold(), each.id))
    if not known:
        raise ActionError(f"{app.name} has no profiles to choose from. Only Chrome and Edge do")
    found = [each for each in known if each.name.casefold() == name.casefold()] or [
        each for each in known if each.id.casefold() == name.casefold()
    ]
    if len(found) == 1:
        return found[0]
    if found:
        raise ActionError(
            "\n".join(
                [
                    f'{app.name} has several profiles called "{name}". '
                    "Give the folder of one instead of the name:",
                    *(f"{each.name}: {each.id}" for each in found),
                ]
            )
        )
    names = dict.fromkeys(each.name for each in known)
    raise ActionError("\n".join([f'{app.name} has no profile called "{name}". It has:', *names]))


def profiles_folder(program: str, arguments: str) -> str | None:
    """Where the browser that a Start menu item starts keeps its profiles, inside the folder for
    the data of this user's programs. None if it is not simply Chrome or Edge."""
    if not _HARMLESS.fullmatch(arguments):
        return None
    ends = (data for end, data in _BROWSERS.items() if program.casefold().endswith(end))
    return next(ends, None)


def read_profiles(folder: Path) -> Sequence[Profile]:
    """Those that a browser lists in its folder. None if it was never used.

    Raises OSError if they cannot be read.
    """
    try:
        text = (folder / "Local State").read_bytes()
    except FileNotFoundError:
        return []
    try:
        listed = json.loads(text)["profile"]["info_cache"]
        return [Profile(_shown_name(about), profile_id) for profile_id, about in listed.items()]
    except (ValueError, LookupError, TypeError, AttributeError):
        # Without the cause, which has what the browser wrote about this user in it.
        raise OSError("The browser's list of its profiles cannot be read") from None


def _shown_name(about: dict[str, object]) -> str:
    # For a name that the user did not choose, such as "Profile 1", the browser shows another.
    if about.get("is_using_default_name") and about.get("shortcut_name"):
        return str(about["shortcut_name"])
    return str(about["name"])
