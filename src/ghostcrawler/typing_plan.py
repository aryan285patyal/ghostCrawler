"""Plan the gaps between characters, including pauses at word and sentence boundaries."""

from random import Random

from ghostcrawler.settings import CHARACTERS_PER_WORD, KeyboardSettings


def typing_gaps(text: str, settings: KeyboardSettings, seed: int | None) -> list[float]:
    """Keep the requested speed over the whole text, including the longer pauses."""
    gap = 60 / (settings.words_per_minute * CHARACTERS_PER_WORD)
    variation = settings.gap_variation
    if not variation or len(text) < 2:
        return [gap] * (len(text) - 1)

    # Dhakal et al., Observations on Typing from 136 Million Keystrokes, Fig. 2.
    # A lognormal models the long right tail. The pause weights are tunable choices.
    rng = Random(seed)
    weights = []
    for index, character in enumerate(text[:-1]):
        sentence = character in ".!?\n" or (
            character == " " and index > 0 and text[index - 1] in ".!?"
        )
        boundary = 3.5 if sentence else 1.5 if character.isspace() else 0
        weights.append(rng.lognormvariate(0, variation) * (1 + variation * boundary))
    scale = gap * len(weights) / sum(weights)
    return [weight * scale for weight in weights]
