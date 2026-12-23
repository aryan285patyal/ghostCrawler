"""The View for running the Bench, in a process of its own so that it can be cancelled."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.bench import BenchReport
from ghostcrawler.cli import STOPPED
from ghostcrawler.gui.shared import Busy, Shared
from ghostcrawler.settings import Button

ADVICE = (
    "The Bench opens a page in your browser and tries out the real mouse and keyboard on it. "
    "After you press Start on that page, keep your hands off the mouse and keyboard until it is "
    "done. First pause anything that shares the mouse with another computer, such as Deskflow."
)
BENCH = "import sys; from ghostcrawler.cli import main; sys.exit(main())"
"""What the process runs, as Python code: the same as the `ghostcrawler` command does."""
CANCELLABLE = """
import os, signal, threading
def end_when_cancelled():
    os.read(0, 1)
    os.kill(0, signal.CTRL_BREAK_EVENT)
threading.Thread(target=end_when_cancelled, daemon=True).start()
"""
"""Runs before it. Ending a process from outside would leave a pressed button pressed, even if
the user pressed Start on the page only a moment ago. So once its input is closed, which also
happens if the GUI dies, the process sends itself Ctrl+Break. `ghostcrawler.windows` then
releases every button and refuses to press another. 0 is every process in its console, which is
hidden and its own.
"""
CTRL_BREAK_EXIT = 0xC000013A
"""The exit code that Windows gives a process that Ctrl+Break ended."""
LOOK_EVERY_MS = 50
KILL_AFTER_MS = 5000
"""How long a cancelled process may take to end by itself. It normally takes a moment."""


class _Bench:
    """The process that runs the Bench, and the temporary folder for what it writes."""

    def __init__(self, code: str) -> None:
        """Start it. Raises OSError if that fails."""
        self.killed = False
        self._folder = tempfile.TemporaryDirectory(
            prefix="ghostcrawler-bench-", ignore_cleanup_errors=True
        )
        folder = Path(self._folder.name)
        self._report, self._output, self._errors = (
            folder / name for name in ("report.json", "output.txt", "errors.txt")
        )
        # The Python of a virtual environment only starts another one, which would be the one
        # that drives the mouse. This starts that directly, as `multiprocessing` does.
        python = getattr(sys, "_base_executable", sys.executable)
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        if python != sys.executable:
            environment["__PYVENV_LAUNCHER__"] = sys.executable
        command = [python, "-P", "-c", CANCELLABLE + code, "bench", "--output", str(self._report)]
        try:
            # Files, because a pipe that nobody reads would fill up and block the process.
            with self._output.open("wb") as output, self._errors.open("wb") as errors:
                self._process = subprocess.Popen(
                    command,
                    env=environment,
                    stdin=subprocess.PIPE,
                    stdout=output,
                    stderr=errors,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        except BaseException:
            self._folder.cleanup()
            raise

    @property
    def exit_code(self) -> int | None:
        """None while it is still going on."""
        return self._process.poll()

    def ask_to_end(self) -> None:
        if self._process.stdin:
            self._process.stdin.close()

    def kill(self) -> None:
        """End it at once, which can leave a button pressed."""
        self.killed = True
        self._process.kill()

    def first_line(self) -> str:
        """The first thing it said, which asks to press Start on the page. Empty until then."""
        with self._output.open(encoding="utf-8", errors="replace") as output:
            return output.readline().strip()

    def reason(self) -> str:
        """Why it says it failed or stopped. Empty if it ended without saying.

        The page's server also writes here, such as when the browser drops a connection.
        """
        lines = _read(self._errors).splitlines()
        for line in reversed(lines):
            for start in ("Error: ", "Stopped: "):
                if line.startswith(start):
                    return line.removeprefix(start)
        if self.exit_code == 1 and any(line.startswith("Traceback") for line in lines):
            # A bug, whose message comes last. After the server's own errors comes a ruler.
            return lines[-1].strip("-")
        return ""

    def report(self) -> BenchReport | None:
        """None if there is none, or only a part of one."""
        try:
            return BenchReport.model_validate_json(self._report.read_bytes())
        except (OSError, ValueError):
            return None

    def clean_up(self) -> None:
        """Once it has ended, delete everything it wrote."""
        self.ask_to_end()
        self._folder.cleanup()


class BenchView(QWidget):
    title = "Bench"

    def __init__(self, shared: Shared, code: str = BENCH) -> None:
        """code is what the process runs, so that a test can run something harmless."""
        super().__init__()
        self._guard = shared.guard
        self._mouse = shared.mouse
        self._code = code
        self._bench: _Bench | None = None
        self._cancelled = False
        self._looking = QTimer(self, interval=LOOK_EVERY_MS)
        self._looking.timeout.connect(self._look)
        self._patience = QTimer(self, interval=KILL_AFTER_MS, singleShot=True)
        self._patience.timeout.connect(self._kill)

        advice = QLabel(ADVICE, wordWrap=True)
        self._start_button = QPushButton("&Start the Bench")
        self._start_button.clicked.connect(self._start)
        self._cancel_button = QPushButton("&Cancel")
        self._cancel_button.clicked.connect(self._cancel)
        self._refusal = QLabel()
        self._status = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        # The page's address is shown here, in case the browser does not open by itself.
        self._status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._results = QTreeWidget()
        self._results.setAccessibleName("Checks")
        self._results.setHeaderLabels(["Check", "Result"])
        self._results.header().setStretchLastSection(False)
        self._results.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        buttons = QHBoxLayout()
        buttons.addWidget(self._start_button)
        buttons.addWidget(self._cancel_button)
        buttons.addWidget(self._refusal)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(advice)
        layout.addLayout(buttons)
        layout.addWidget(self._status)
        layout.addWidget(self._results)
        self._guard.changed.connect(self._show_what_is_possible)
        self._show_what_is_possible()

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return False

    def _show_what_is_possible(self) -> None:
        going_on = self._bench is not None
        self._start_button.setEnabled(self._guard.refusal is None)
        self._cancel_button.setEnabled(going_on and not self._cancelled)
        self._refusal.setText("" if going_on else self._guard.refusal or "")

    def _start(self) -> None:
        try:
            self._guard.begin("the Bench", self._cancel)
        except Busy as busy:
            self._status.setText(str(busy))
            return
        self._results.clear()
        self._cancelled = False
        try:
            self._bench = _Bench(self._code)
        except OSError as failure:
            self._status.setText(f"Could not run: {failure}")
            self._guard.end()
            return
        self._status.setText("Opening the page in the browser")
        self._show_what_is_possible()
        self._cancel_button.setFocus()
        self._looking.start()

    def _cancel(self) -> None:
        if self._bench and not self._cancelled:
            self._cancelled = True
            self._bench.ask_to_end()
            self._patience.start()
            self._status.setText("Cancelling")
            self._show_what_is_possible()

    def _kill(self) -> None:
        if self._bench:
            self._bench.kill()

    def _look(self) -> None:
        bench = self._bench
        if not bench:
            return
        if bench.exit_code is None:
            if not self._cancelled and (line := bench.first_line()):
                self._status.setText(line)
            return
        self._looking.stop()
        self._patience.stop()
        try:
            self._status.setText(self._show_end(bench, bench.exit_code))
        finally:
            bench.clean_up()
            self._bench = None
            self._guard.end()

    def _show_end(self, bench: _Bench, exit_code: int) -> str:
        """Show the checks if there is a report, and return how the Bench ended."""
        report, reason = bench.report(), bench.reason()
        if exit_code in (0, 1) and report and not bench.killed:
            self._show_checks(report)
            passed = sum(check.status == "pass" for check in report.checks)
            how = "Passed" if exit_code == 0 else "Failed"
            return f"{how}: {passed} of {len(report.checks)} checks passed"
        if exit_code == STOPPED and reason:
            return f"Stopped: {reason}"
        # Every other end that the program itself chose comes with a reason.
        crashed = exit_code not in (0, CTRL_BREAK_EXIT) and not reason
        still_pressed = self._release_buttons() if bench.killed or crashed else ""
        if self._cancelled:
            return "Cancelled" + still_pressed
        if exit_code == 0:
            reason = "It passed, but its report could not be read"
        reason = reason or f"It ended unexpectedly (code {exit_code})"
        return f"Could not run: {reason}{still_pressed}"

    def _release_buttons(self) -> str:
        """Windows keeps a button pressed after the program that pressed it has ended.

        Returns what to tell the user if that fails.
        """
        failures: list[str] = []
        buttons: tuple[Button, ...] = ("left", "right")
        for button in buttons:
            try:
                self._mouse.release(button)
            except OSError as failure:
                failures.append(f". The {button} mouse button may still be pressed ({failure})")
        return "".join(failures)

    def _show_checks(self, report: BenchReport) -> None:
        results = {"pass": "Passed", "fail": "Failed"}
        for check in report.checks:
            item = QTreeWidgetItem([check.name, results.get(check.status, "Not finished")])
            for finding in check.findings:
                item.addChild(
                    QTreeWidgetItem([finding.detail, "Passed" if finding.ok else "Failed"])
                )
            self._results.addTopLevelItem(item)
        self._results.expandAll()


def _read(file: Path) -> str:
    return file.read_text(encoding="utf-8", errors="replace").strip()
