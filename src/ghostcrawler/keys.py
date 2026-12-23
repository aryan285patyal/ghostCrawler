"""The names of the keys that can be pressed, and how a shortcut is written."""

import string

MODIFIERS = ("ctrl", "shift", "alt", "win")
"""Keys that change what another one does while they are down."""

KEY_CODES = {
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "enter": 0x0D,
    "tab": 0x09,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "space": 0x20,
    "left": 0x25,
    "right": 0x27,
    "up": 0x26,
    "down": 0x28,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    **{f"f{number}": 0x6F + number for number in range(1, 13)},
    **{character: ord(character.upper()) for character in string.ascii_lowercase + string.digits},
}
"""Windows' number for each key. Punctuation has none, as its place depends on the layout."""


def split_keys(shortcut: str) -> tuple[str, ...]:
    """The keys of a shortcut such as "Ctrl + S", in order. Raises ValueError for a mistake."""
    written = shortcut.lower().replace(" ", "")
    if written == "+":
        names = ["+"]
    elif written.endswith("++"):  # The last one is the + key itself.
        names = [*written[:-2].split("+"), "+"]
    else:
        names = written.split("+")

    for name in names:
        if name in ("esc", "escape"):
            raise ValueError(
                "Esc only ever means that you want to stop, so GhostCrawler never presses it"
            )
        if name not in KEY_CODES and not (len(name) == 1 and name in string.punctuation):
            named = ", ".join(name for name in KEY_CODES if len(name) > 1)
            raise ValueError(
                f'there is no key called "{name}". The keys are: {named}, '
                "and any letter, digit or punctuation mark"
            )
    if any(name not in MODIFIERS for name in names[:-1]):
        raise ValueError("only ctrl, shift, alt and win can come before another key")
    if len(set(names)) < len(names):
        raise ValueError("the same key is given twice")
    return tuple(names)


def tidy_keys(shortcut: str) -> str:
    return "+".join(split_keys(shortcut))
