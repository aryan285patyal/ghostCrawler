"""Which orders of Actions are impossible."""

from collections.abc import Sequence

from ghostcrawler.actions import Action


def check_order(actions: Sequence[Action]) -> None:
    """Raise RefusedAction if an Action needs a Working window and there cannot be one.

    A place for #84. Nothing is refused yet.
    """
