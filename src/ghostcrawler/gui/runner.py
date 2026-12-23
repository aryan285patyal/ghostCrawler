"""Running Actions with the GUI out of the way. Does nothing until #62 fills it in."""

from collections.abc import Sequence

from ghostcrawler.actions import Action
from ghostcrawler.backend import MouseBackend
from ghostcrawler.gui.countdown import Countdown
from ghostcrawler.gui.shared import Guard, Runner, WindowControl
from ghostcrawler.keyboard import KeyboardBackend


class ActionRunner(Runner):
    """The real `Runner`."""

    def __init__(
        self,
        mouse: MouseBackend,
        keyboard: KeyboardBackend,
        guard: Guard,
        window: WindowControl,
    ) -> None:
        super().__init__()
        self._mouse = mouse
        self._keyboard = keyboard
        self._guard = guard
        self._window = window
        self._countdown = Countdown()

    def run(self, actions: Sequence[Action], countdown_s: float) -> None:
        raise NotImplementedError
