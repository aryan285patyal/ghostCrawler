"""Things to tell the user about something that worked, from deep inside it."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_log = logging.getLogger("ghostcrawler")
_heard: ContextVar[list[str] | None] = ContextVar("heard", default=None)


def say(note: str) -> None:
    """Give a note to the `hear_notes` around this, or else to Python's log, which prints it."""
    heard = _heard.get()
    if heard is None:
        _log.warning(note)
    else:
        heard.append(note)


@contextmanager
def hear_notes() -> Iterator[list[str]]:
    """Collect what is said in here, on this thread."""
    notes: list[str] = []
    token = _heard.set(notes)
    try:
        yield notes
    finally:
        _heard.reset(token)


@contextmanager
def say_once() -> Iterator[None]:
    """Pass on what is said in here when it is over, without repeating anything."""
    notes: list[str] = []
    try:
        with hear_notes() as notes:
            yield
    finally:
        for note in dict.fromkeys(notes):
            say(note)
