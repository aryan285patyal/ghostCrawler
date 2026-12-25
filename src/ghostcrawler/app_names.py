"""Which Apps a name, a part of one or a location means."""

from collections.abc import Sequence
from difflib import get_close_matches

from ghostcrawler.apps import App, AppsBackend, real_apps

SUGGESTIONS = 5
"""The most similar names to give for one that is unknown."""


class AppNameError(Exception):
    """A name means no App, or several. The message is shown to the user."""


def list_apps(search: str = "", apps: AppsBackend | None = None) -> Sequence[App]:
    """The Apps on this PC, unless given another, in alphabetical order.

    With a text to search for, only those with it in their name. Capitals do not matter.
    Raises OSError if Windows refuses.
    """
    found = [app for app in (apps or real_apps()).apps() if _contains(app.name, search)]
    return sorted(found, key=lambda app: app.name.casefold())


def find_app(name: str, known: Sequence[App]) -> App:
    """The one of the known Apps with exactly this name, though capitals do not matter.

    It can also be an App's location, as the message about several Apps shows it.
    Raises AppNameError if none has it, or several do.
    """
    found = [app for app in known if app.name.casefold() == name.casefold()] or [
        app for app in known if app.location.casefold() == name.casefold()
    ]
    if len(found) == 1:
        return found[0]
    if found:
        places = sorted((f"{app.name}: {app.location}" for app in found), key=str.casefold)
        problem = f'Several Apps are called "{name}"'
        locations = [app.location.casefold() for app in found]
        if any(locations.count(each) == 1 for each in locations):
            problem += ". Give the location of one instead of the name"
        raise AppNameError("\n".join([f"{problem}:", *places]))
    unknown = f'There is no App called "{name}".'
    if similar := _similar_names(name, known):
        raise AppNameError("\n".join([f"{unknown} Similar names:", *similar]))
    raise AppNameError(f"{unknown} To see them all, run: ghostcrawler app list")


def _similar_names(name: str, known: Sequence[App]) -> Sequence[str]:
    names = {app.name.casefold(): app.name for app in known}
    containing = sorted(each for each in names if _contains(each, name))
    close = get_close_matches(name.casefold(), names, SUGGESTIONS)
    # A dictionary keeps the order, and each name once.
    return [names[each] for each in dict.fromkeys([*containing, *close])][:SUGGESTIONS]


def _contains(name: str, text: str) -> bool:
    return text.casefold() in name.casefold()
