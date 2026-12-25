"""Carries out the Actions that Windows is asked to do: Switch and Close, and later Open."""

from ghostcrawler.actions import AppAction, CloseAction, SwitchAction
from ghostcrawler.closing import close
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.switching import switch
from ghostcrawler.working_window import WorkingWindow


def carry_out_app_action(action: AppAction, working: WorkingWindow, mouse: GuardedMouse) -> None:
    """Raises ActionError if it could not be done, and MouseStopped on a Stop."""
    match action:
        case SwitchAction():
            switch(action, working, mouse)
        case CloseAction():
            close(working, mouse)
        case _:
            raise NotImplementedError(type(action).__name__)
