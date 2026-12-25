"""Carries out the Actions that Windows is asked to do: Switch, and later Open and Close."""

from ghostcrawler.actions import AppAction, SwitchAction
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.switching import switch
from ghostcrawler.working_window import WorkingWindow


def carry_out_in_windows(action: AppAction, working: WorkingWindow, mouse: GuardedMouse) -> None:
    """Raises ActionError if it could not be done, and MouseStopped on a Stop."""
    match action:
        case SwitchAction():
            switch(action, working, mouse)
        case _:
            raise NotImplementedError(type(action).__name__)
