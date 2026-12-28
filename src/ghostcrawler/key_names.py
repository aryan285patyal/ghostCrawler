"""Names shared by Press Actions and the Windows keyboard."""

from string import ascii_lowercase, digits, punctuation

MODIFIERS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B}
NAMED_KEYS = {
    **MODIFIERS,
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "insert": 0x2D,
    "delete": 0x2E,
    **{f"f{number}": 0x6F + number for number in range(1, 13)},
}
ALIASES = {
    "control": "ctrl",
    "page up": "pageup",
    "page down": "pagedown",
    "arrowleft": "left",
    "arrowright": "right",
    "arrowup": "up",
    "arrowdown": "down",
}
KEYS = frozenset(NAMED_KEYS) | frozenset(ascii_lowercase + digits + punctuation) | {"plus"}
KEY_HELP = (
    "Valid keys are a-z, 0-9, punctuation (use plus for +), "
    + ", ".join(NAMED_KEYS)
)


def check_keys(text: str) -> str:
    """Validate the shortcut and give its names in the order they are pressed."""
    text = text.strip().lower()
    if text == "+":
        text = "plus"
    elif text.endswith("++"):
        text = text[:-1] + "plus"
    parts = [key.strip() for key in text.split("+")]
    parts = [ALIASES.get(key, key) for key in parts]
    if "esc" in parts or "escape" in parts:
        raise ValueError("Esc is reserved for stopping GhostCrawler and cannot be pressed")
    for key in parts:
        if key not in KEYS:
            raise ValueError(f"Unknown key {key!r}. {KEY_HELP}")
    if len(set(parts)) != len(parts):
        raise ValueError("Each key can appear only once in a shortcut; use times to repeat it")
    if any(key not in MODIFIERS for key in parts[:-1]):
        raise ValueError("Only Ctrl, Shift, Alt and Win can come before another key")
    return "+".join(parts)
