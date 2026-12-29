"""Plan the gaps between characters, including pauses at word and sentence boundaries."""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from random import Random

from ghostcrawler.settings import CHARACTERS_PER_WORD, KeyboardSettings


@dataclass(frozen=True, repr=False)
class Key:
    character: str | None  # None is a corrective Backspace.
    typed: int  # Length of the correct prefix after this key.


_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
_POSITIONS = {
    letter: (column + offset, row)
    for row, (letters, offset) in enumerate(zip(_ROWS, (0, 0.25, 0.75), strict=True))
    for column, letter in enumerate(letters)
}
_NEIGHBOURS = {
    letter: tuple(
        other for other, (u, v) in _POSITIONS.items()
        if other != letter and abs(x - u) <= 1 and abs(y - v) <= 1
    )
    for letter, (x, y) in _POSITIONS.items()
}


def _keys(text: str, typos: float, rng: Random) -> Iterator[Key]:
    mistakes = {
        index for index, letter in enumerate(text)
        if letter.lower() in _NEIGHBOURS and letter.isascii() and rng.random() < typos / 100
    }
    index = 0
    while index < len(text):
        if index not in mistakes:
            yield Key(text[index], index + 1)
            index += 1
            continue
        letter = text[index]
        wrong = rng.choice(_NEIGHBOURS[letter.lower()])
        yield Key(wrong.upper() if letter.isupper() else wrong, index)
        # Notice the error after at most two more letters. Never cross a field boundary,
        # include a second error, or backspace over a multi-codepoint character.
        end = index + 1
        limit = min(len(text), end + rng.randrange(3))
        while end < limit and end not in mistakes and text[end].isascii() and text[end].isalpha():
            yield Key(text[end], index)
            end += 1
        for _ in range(end - index):
            yield Key(None, index)
        for corrected in range(index, end):
            yield Key(text[corrected], corrected + 1)
        index = end


def typing_plan(text: str, settings: KeyboardSettings, seed: int | None) -> Iterator[tuple[float, Key]]:
    """Yield the wait before each key and the resulting length of the correct prefix."""
    rng = Random(seed)
    keys = list(_keys(text, settings.typos, rng))
    gap = 60 / (settings.words_per_minute * CHARACTERS_PER_WORD)
    variation = settings.gap_variation
    yield 0, keys[0]
    if len(keys) == 1:
        return

    # Dhakal et al., Observations on Typing from 136 Million Keystrokes, Fig. 2.
    # A lognormal models the long right tail. The pause weights are tunable choices.
    weights = []
    for index, (previous, following) in enumerate(pairwise(keys)):
        character = previous.character or ""
        sentence = character in (".", "!", "?", "\n") or (
            character == " " and index > 0 and keys[index - 1].character in (".", "!", "?")
        )
        boundary = 3.5 if sentence else 1.5 if character.isspace() else 0
        weight = rng.lognormvariate(0, variation) * (1 + variation * boundary)
        if following.character is None and previous.character is not None:
            weight += 2  # A pause to notice the mistake before the first Backspace.
        weights.append(weight)
    scale = gap * max(1, len(text) - 1) / sum(weights)
    for weight, key in zip(weights, keys[1:], strict=True):
        yield weight * scale, key
