"""Why an Action, or a list of them, was not carried out."""


class ActionError(Exception):
    """An Action could not be carried out. The message is shown to the user."""


class RefusedAction(ActionError):
    """A list was refused before anything started, because of a mistake in one Action."""

    def __init__(self, number: int, reason: str) -> None:
        super().__init__(f"Action {number}: {reason}")
        self.number = number
        """Which Action, counting from 1."""
        self.reason = reason
        """What is wrong, for where the number is shown already."""
