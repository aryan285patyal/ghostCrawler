"""Keeps Python's garbage collection in the main thread while the GUI is open."""

import gc
from collections.abc import Iterator
from contextlib import contextmanager

from PySide6.QtCore import QTimer

LOOK_EVERY_MS = 100


@contextmanager
def collected_in_main_thread() -> Iterator[None]:
    """Use it in the main thread, around everything that has QObjects and other threads.

    Python collects garbage in whichever thread happens to be running, and many of the GUI's
    objects are garbage that only this destroys. Qt crashes or hangs at random if a QObject is
    destroyed outside its own thread. So Python's own collection is off meanwhile, for the whole
    program, and a timer does the same in the main thread. Nothing else in the GUI may turn it
    on or off.

    That leaves last references: a thread that holds a QObject must be waited for, by one that
    holds it too. At the end no thread may still be working, but for one that only asks Windows
    something, holds no QObject and is a daemon.
    """
    was_on = gc.isenabled()
    gc.disable()
    timer = QTimer(interval=LOOK_EVERY_MS)
    timer.timeout.connect(_collect_if_due)
    timer.start()
    try:
        yield
    finally:
        timer.stop()
        # Before other threads may do it again.
        gc.collect()
        if was_on:
            gc.enable()


def _collect_if_due() -> None:
    """What Python does by itself: older objects are looked at less often."""
    for generation in (2, 1, 0):
        if gc.get_count()[generation] > gc.get_threshold()[generation]:
            gc.collect(generation)
            return
