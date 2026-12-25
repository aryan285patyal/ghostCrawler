"""Carries out the Actions that Windows is asked to do: Open, Switch and Close."""

from ghostcrawler.actions import AppAction, CloseAction, OpenAction, SwitchAction
from ghostcrawler.closing import close
from ghostcrawler.opening import open_app
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.switching import switch
from ghostcrawler.working_window import WorkingWindow


def carry_out_app_action(
    action: AppAction, working: WorkingWindow, mouse: GuardedMouse
) -> str | None:
    """Returns a note for the user, if there is anything to say.

    Raises ActionError if it could not be done, and MouseStopped on a Stop.
    """
    match action:
        case OpenAction():
            return open_app(action, working, mouse)
        case SwitchAction():
            switch(action, working, mouse)
        case CloseAction():
            close(working, mouse)
        case _:
            raise NotImplementedError(type(action).__name__)
    return None
