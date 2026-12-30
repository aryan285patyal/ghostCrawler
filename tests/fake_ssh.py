"""Stands in for OpenSSH: forwards a port as `ssh -L` does, or fails in one of its ways.

FAKE_SSH names a folder. Its file `mode` says how to behave, and `started` gets a line of JSON
for each start.
"""

import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

FAILURES = {
    "refused": "someone@ubuntu-pc: Permission denied (publickey).",
    "unknown key": "Host key verification failed.",
    "unreachable": "ssh: connect to host ubuntu-pc port 22: Connection timed out",
    "no such host": "ssh: Could not resolve hostname ubuntu-pc: No such host is known.",
}


def pump(source: socket.socket, sink: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            sink.sendall(data)
        sink.shutdown(socket.SHUT_WR)
    except OSError:
        pass


def serve(mode: str, listener: socket.socket, host: str, port: int) -> None:
    while True:
        near, _ = listener.accept()
        if mode == "forbidden":
            refusal = "channel 3: open failed: administratively prohibited: open failed"
            print(refusal, file=sys.stderr, flush=True)
            near.close()
            continue
        try:
            far = socket.create_connection((host, port), 2)
        except OSError:
            print("channel 3: open failed: connect failed: Connection refused", file=sys.stderr, flush=True)
            near.close()
            continue
        for pair in ((near, far), (far, near)):
            threading.Thread(target=pump, args=pair, daemon=True).start()


def main() -> None:
    folder = Path(os.environ["FAKE_SSH"])
    with (folder / "started").open("a") as log:
        log.write(json.dumps({"pid": os.getpid(), "args": sys.argv[1:]}) + "\n")
    mode = (folder / "mode").read_text()
    if mode in FAILURES:
        print(FAILURES[mode], file=sys.stderr)
        sys.exit(255)
    if mode == "silent":
        time.sleep(60)
    forward = sys.argv[sys.argv.index("-L") + 1]
    matched = re.fullmatch(r"127\.0\.0\.1:(\d+):(.+):(\d+)", forward)
    assert matched
    listener = socket.create_server(("127.0.0.1", int(matched[1])))
    threading.Thread(target=serve, args=(mode, listener, matched[2], int(matched[3])), daemon=True).start()
    print("Welcome to Ubuntu")
    [said] = re.findall(r"echo ([\w-]+)", sys.argv[-1])
    print(said, flush=True)
    sys.stdin.read()  # Until the other end goes, as `cat` does.


main()
