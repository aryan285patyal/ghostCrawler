"""Reaches a model server on another computer through SSH, with the PC's own OpenSSH and keys."""

import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

CONNECT_WITHIN_S = 20
"""For everything until the tunnel is open. ssh itself gives up on a silent computer sooner."""
LOOK_EVERY_S = 0.05
"""Python on Windows cannot be interrupted during one long wait, only between short ones."""
FAILURE_KEPT_S = 60
"""How long the next questions do not wait again for a computer that is off."""
LAST_WORDS_WITHIN_S = 0.5
"""How long ssh may take to say why a connection through it has just failed."""

_READY = "ghostcrawler-ready"


class TunnelError(Exception):
    """There is no connection to the other computer. The message is shown to the user."""


def ssh_program() -> list[str]:
    """Windows' own if it is there, because another one, such as Git's, may not know its agent."""
    if sys.platform == "win32":
        own = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh.exe"
        if own.exists():
            return [str(own)]
    found = shutil.which("ssh")
    if not found:
        raise TunnelError("The OpenSSH client is not installed on this PC")
    return [found]


class Tunnel:
    """A port on this PC that leads to a server on another computer."""

    def __init__(self, host: str, address: str) -> None:
        """Raises TunnelError if there is no connection. The address is as host itself sees it."""
        self.host = host
        parts = urlsplit(address)
        self.server_port = parts.port or 80
        port = _free_port()
        self.address = parts._replace(netloc=f"127.0.0.1:{port}").geturl()
        """Where the server can be reached from this PC."""
        server = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
        self._said: list[str] = []
        self._lines: queue.Queue[str | None] = queue.Queue()
        try:
            self._process = subprocess.Popen(
                [
                    *ssh_program(),
                    "-T",
                    *_options(
                        BatchMode="yes",  # Never asks for a password. It fails instead.
                        ConnectTimeout="10",
                        ExitOnForwardFailure="yes",
                        ServerAliveInterval="5",  # Notices a lost connection in 15 seconds.
                        ServerAliveCountMax="3",
                        ControlMaster="no",  # One of the user's own would outlive this.
                        ControlPath="none",
                    ),
                    "-L",
                    f"127.0.0.1:{port}:{server}:{self.server_port}",
                    "--",
                    host,
                    # The first word means that the tunnel is open. `cat` then ends when this
                    # program does, however that happens, and ssh ends with it.
                    f"echo {_READY}; cat",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as failure:
            raise TunnelError(f"Could not start ssh: {failure}") from failure
        for work in (self._read_output, self._read_errors):
            threading.Thread(target=work, name="ssh", daemon=True).start()
        try:
            self._wait_until_ready()
        except BaseException:
            self.close()
            raise

    @property
    def is_open(self) -> bool:
        return self._process.poll() is None

    def close(self) -> None:
        self._process.kill()  # Nothing is lost, and the other computer notices.
        self._process.wait()

    def forget_refusals(self) -> None:
        """Before a new connection, so that `why_refused` is about that one."""
        self._said.clear()

    def why_refused(self) -> str | None:
        """Why the other computer did not pass on the connection that has just failed.

        None if that was not the reason.
        """
        give_up_at = time.monotonic() + LAST_WORDS_WITHIN_S
        while True:
            over = time.monotonic() >= give_up_at or not self.is_open
            for line in list(self._said):
                if "open failed: connect failed" in line:
                    return f"No model server is running on {self.host} at port {self.server_port}"
                if "open failed" in line:
                    return f"{self.host} does not allow SSH tunnels ({line})"
            if over:
                return None
            time.sleep(LOOK_EVERY_S)

    def _read_output(self) -> None:
        assert self._process.stdout
        for line in self._process.stdout:
            self._lines.put(line.strip())
        self._lines.put(None)

    def _read_errors(self) -> None:
        assert self._process.stderr
        for line in self._process.stderr:
            self._said.append(line.strip())

    def _wait_until_ready(self) -> None:
        give_up_at = time.monotonic() + CONNECT_WITHIN_S
        while time.monotonic() < give_up_at:
            try:
                line = self._lines.get(timeout=LOOK_EVERY_S)
            except queue.Empty:
                continue
            if line == _READY:
                return
            if line is None:
                self._process.wait()
                time.sleep(LOOK_EVERY_S)  # For the last of what it said.
                raise TunnelError(self._why())
        raise TunnelError(
            f"{self.host} can't be reached over SSH. It did not answer within {CONNECT_WITHIN_S} seconds"
        )

    def _why(self) -> str:
        said = " ".join(filter(None, self._said))
        reason = next((line for line in reversed(self._said) if line), "it gave no reason")
        if "Host key verification failed" in said or "HOST IDENTIFICATION HAS CHANGED" in said:
            return (
                f"This PC does not know the host key of {self.host}, or it has changed. "
                f"Run `ssh {self.host}` yourself and check it"
            )
        if "Permission denied" in said or "Too many authentication failures" in said:
            return (
                f"{self.host} refused the SSH login. `ssh {self.host}` has to work with a key, "
                f"without asking for a password ({reason})"
            )
        unreachable = ("connect to host", "Could not resolve", "timed out", "Connection closed")
        if any(words in said for words in unreachable):
            return f"{self.host} can't be reached over SSH. Is it on? ({reason})"
        return f"SSH to {self.host} failed: {reason}"


def _options(**options: str) -> list[str]:
    return [part for name, value in options.items() for part in ("-o", f"{name}={value}")]


def _free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as finder:
        port: int = finder.getsockname()[1]
        return port


_open: dict[tuple[str, str], Tunnel] = {}
_failed: dict[tuple[str, str], tuple[float, TunnelError]] = {}
"""When there was no connection last, and why."""
_holds = 0
_state_lock = threading.Lock()
"""For the three above. Never held for long, so that a Stop does not have to wait."""
_connecting = threading.Lock()
"""So that two questions at once share one tunnel."""


@contextmanager
def keep_tunnels_open() -> Iterator[None]:
    """Tunnels that are opened in here, on any thread, stay open for the next question.

    They are closed once nothing is in here any more.
    """
    global _holds
    with _state_lock:
        _holds += 1
    try:
        yield
    finally:
        with _state_lock:
            _holds -= 1
            finished = [] if _holds else list(_open.values())
            if not _holds:
                _open.clear()
                _failed.clear()
        for tunnel in finished:
            tunnel.close()


def tunnel_to(host: str, address: str, *, remember_failure: bool = False) -> Tunnel:
    """The open tunnel, or a new one if there is none or it has dropped. Raises TunnelError.

    With remember_failure, one that has just failed is not tried again for a while. That is for
    when something else can answer meanwhile.

    Only for use inside `keep_tunnels_open`, which closes it.
    """
    with _connecting:
        with _state_lock:
            tunnel = _open.get((host, address))
            failed_at, failure = _failed.get((host, address), (0.0, None))
        if tunnel and tunnel.is_open:
            return tunnel
        if remember_failure and failure and time.monotonic() - failed_at < FAILURE_KEPT_S:
            raise failure
        try:
            tunnel = Tunnel(host, address)
        except TunnelError as failure:
            with _state_lock:
                _failed[host, address] = time.monotonic(), failure
            raise
        with _state_lock:
            _open[host, address] = tunnel
        return tunnel
