"""A model on another computer, reached through SSH. The ssh here is `fake_ssh.py`."""

import json
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from ghostcrawler import (
    ClickAction,
    FakeMouseBackend,
    FakeScreen,
    FindSettings,
    ModelSettings,
    MouseStopped,
    SettingsFileError,
    compare,
    load_model_settings,
    perform,
    target_finder,
)
from ghostcrawler.cli import main
from test_compare import ALL_RIGHT, Server, folder, server
from test_find import FakeModel, model, screen
from test_model import FakeModel as SlowModel
from test_model import model as slow_model

__all__ = ["folder", "model", "screen", "server", "slow_model"]  # Fixtures.


class Ssh:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.fail("ok")

    def fail(self, mode: str) -> None:
        (self.folder / "mode").write_text(mode)

    @property
    def starts(self) -> list[dict[str, Any]]:
        log = self.folder / "started"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def drop(self) -> None:
        os.kill(self.starts[-1]["pid"], signal.SIGTERM)


@pytest.fixture
def ssh(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Iterator[Ssh]:
    folder = tmp_path_factory.mktemp("ssh")
    monkeypatch.setenv("FAKE_SSH", str(folder))
    program = [sys.executable, str(Path(__file__).with_name("fake_ssh.py"))]
    monkeypatch.setattr("ghostcrawler.tunnel.ssh_program", lambda: program)
    fake = Ssh(folder)
    yield fake
    give_up_at = time.monotonic() + 5
    while any(map(_is_running, (start["pid"] for start in fake.starts))):
        assert time.monotonic() < give_up_at, "a tunnel was left open"
        time.sleep(0.02)


def _is_running(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    running: bool = kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 0
    kernel32.CloseHandle(ctypes.c_void_p(handle))
    return running


def save(**settings: object) -> None:
    for name, value in settings.items():
        assert main(["settings", "set", f"model.{name}", str(value)]) == 0


def use_lab(model: FakeModel) -> None:
    save(address=model.address, name="fake", ssh_host="ubuntu-pc")


# --- find, model ask and run


def test_find_uses_the_saved_computer_with_no_options(
    model: FakeModel, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    model.positions["the Help link"] = "[250, 250]"
    use_lab(model)

    assert main(["find", "the Search button", "the Help link", "--no-save"], screen=screen) == 0

    assert "the Search button: " in capsys.readouterr().out
    [start] = ssh.starts  # One connection for every question.
    assert "ubuntu-pc" in start["args"]


def test_ssh_never_asks_for_a_password_and_keeps_its_own_host_key_check(
    model: FakeModel, screen: FakeScreen, ssh: Ssh
) -> None:
    model.positions["x"] = "[500, 500]"
    use_lab(model)

    main(["model", "ask", "x"], screen=screen)

    [start] = ssh.starts
    assert "BatchMode=yes" in start["args"]
    assert not [each for each in start["args"] if "HostKey" in each or "KnownHosts" in each]
    forward = start["args"][start["args"].index("-L") + 1]
    assert forward.startswith("127.0.0.1:")  # Not open to the network on this PC either.


@pytest.mark.parametrize(
    ("mode", "problem"),
    [
        ("unreachable", "ubuntu-pc can't be reached over SSH"),
        ("no such host", "ubuntu-pc can't be reached over SSH"),
        ("refused", "ubuntu-pc refused the SSH login"),
        ("unknown key", "does not know the host key of ubuntu-pc"),
    ],
)
@pytest.mark.parametrize("command", [["find", "x", "--no-save"], ["model", "ask", "x"]])
def test_each_way_that_ssh_fails_is_explained(
    model: FakeModel,
    screen: FakeScreen,
    ssh: Ssh,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    problem: str,
    command: list[str],
) -> None:
    use_lab(model)
    ssh.fail(mode)

    assert main(command, screen=screen) == 1

    assert problem in capsys.readouterr().err
    assert model.asked == []


def test_a_model_server_that_is_not_running_is_explained(
    screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address="http://localhost:1/v1", ssh_host="ubuntu-pc")

    assert main(["model", "ask", "x"], screen=screen) == 1

    assert "No model server is running on ubuntu-pc at port 1" in capsys.readouterr().err


def test_a_computer_that_forbids_tunnels_is_explained(
    model: FakeModel, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    use_lab(model)
    ssh.fail("forbidden")

    assert main(["model", "ask", "x"], screen=screen) == 1

    said = capsys.readouterr().err
    assert "ubuntu-pc does not allow SSH tunnels" in said and "No model server" not in said


def test_a_server_that_is_still_loading_is_waited_for(
    slow_model: SlowModel, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address=slow_model.address, name="fake", ssh_host="ubuntu-pc")
    slow_model.status = 503
    slow_model.body = b'{"error":{"message":"Loading model","type":"unavailable_error","code":503}}'
    command = threading.Thread(target=main, args=(["model", "ask", "x"],), kwargs={"screen": screen})
    command.start()
    wait_until(lambda: len(slow_model.requests) >= 2)

    slow_model.status, slow_model.body = 200, None
    command.join(10)

    assert "512 300" in capsys.readouterr().out


def test_a_server_that_never_finishes_loading_is_given_up_on(
    slow_model: SlowModel, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address=slow_model.address, name="fake", ssh_host="ubuntu-pc", timeout_s=2)
    slow_model.status = 503
    slow_model.body = b'{"error":{"message":"Loading model"}}'

    assert main(["model", "ask", "x"], screen=screen) == 1

    assert "still loading" in capsys.readouterr().err


def test_a_model_that_is_not_there_is_explained(
    server: Server, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address=server.address, name="gone", ssh_host="ubuntu-pc")

    assert main(["model", "ask", "x"], screen=screen) == 1

    assert "ubuntu-pc does not have the model gone" in capsys.readouterr().err


def test_a_dropped_connection_is_made_again(
    slow_model: SlowModel, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address=slow_model.address, name="fake", ssh_host="ubuntu-pc")
    slow_model.delay.clear()
    command = threading.Thread(target=main, args=(["model", "ask", "x"],), kwargs={"screen": screen})
    command.start()
    wait_until(lambda: len(slow_model.requests) == 1)

    ssh.drop()
    slow_model.delay.set()
    command.join(10)

    assert "512 300" in capsys.readouterr().out
    assert len(ssh.starts) == 2


def test_run_finds_things_with_the_saved_model_over_one_connection(
    model: FakeModel, screen: FakeScreen, ssh: Ssh, tmp_path: Path
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    use_lab(model)
    actions = tmp_path / "actions.json"
    click = {"type": "click", "find": "the Search button", "duration_s": 0}
    actions.write_text(json.dumps({"actions": [click, click]}))
    mouse = FakeMouseBackend(monitors=screen.monitors())

    assert main(["run", str(actions)], mouse, screen) == 0

    assert [name for name, _ in mouse.calls].count("press") == 2
    assert len(ssh.starts) == 1


def test_esc_stops_at_once_while_ssh_is_connecting(ssh: Ssh, screen: FakeScreen) -> None:
    ssh.fail("silent")

    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return bool(ssh.starts)

    settings = ModelSettings(ssh_host="ubuntu-pc", timeout_s=5)
    mouse = Impatient(monitors=screen.monitors())
    began = time.monotonic()

    with pytest.raises(MouseStopped):
        perform(ClickAction(find="x"), mouse, finder=target_finder(settings, screen))

    assert time.monotonic() - began < 4
    ssh.drop()  # What was given up on would otherwise try for a while longer.


# --- the model on this PC instead


def test_this_pc_is_used_instead_only_if_that_is_turned_on(
    model: FakeModel,
    screen: FakeScreen,
    ssh: Ssh,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ghostcrawler.model.ADDRESS", model.address)
    model.positions["x"] = "[500, 500]"
    save(address="http://localhost:1/v1", name="fake", ssh_host="ubuntu-pc")
    ssh.fail("unreachable")

    assert main(["find", "x", "--no-save"], screen=screen) == 1
    capsys.readouterr()

    save(fall_back="true")
    for _ in range(2):  # It says so each time.
        assert main(["find", "x", "--no-save"], screen=screen) == 0
        said = capsys.readouterr().err
        assert said.count("used fake on this PC instead") == 1
        assert "ubuntu-pc can't be reached" in said


def test_an_action_says_that_this_pc_was_used_instead(
    model: FakeModel, screen: FakeScreen, ssh: Ssh, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ghostcrawler.model.ADDRESS", model.address)
    model.positions["x"] = "[500, 500]"
    ssh.fail("refused")
    settings = ModelSettings(name="fake", ssh_host="ubuntu-pc", fall_back=True)
    mouse = FakeMouseBackend(monitors=screen.monitors())

    result = perform(
        ClickAction(find="x", duration_s=0), mouse, finder=target_finder(settings, screen)
    )

    assert result.ok
    assert result.note and "on this PC instead" in result.note


def test_both_reasons_are_given_if_this_pc_cannot_be_used_either(
    screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ghostcrawler.model.ADDRESS", "http://127.0.0.1:1/v1")
    save(ssh_host="ubuntu-pc", fall_back="true")
    ssh.fail("unreachable")

    assert main(["model", "ask", "x"], screen=screen) == 1

    said = capsys.readouterr().err
    assert "ubuntu-pc can't be reached" in said
    assert "This PC can't be used instead" in said and "could not be reached" in said


def test_a_failed_action_still_says_that_this_pc_was_used(
    model: FakeModel,
    screen: FakeScreen,
    ssh: Ssh,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ghostcrawler.model.ADDRESS", model.address)
    model.positions["x"] = "not found"
    save(name="fake", ssh_host="ubuntu-pc", fall_back="true")
    ssh.fail("unreachable")
    actions = tmp_path / "actions.json"
    actions.write_text(json.dumps({"actions": [{"type": "click", "find": "x"}]}))

    assert main(["run", str(actions)], FakeMouseBackend(monitors=screen.monitors()), screen) == 1

    said = capsys.readouterr().err
    assert "Did not find x" in said and "on this PC instead" in said


# --- model compare


def test_a_short_loss_of_the_network_does_not_end_a_comparison(
    server: Server, folder: Path, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers["good"] = ALL_RIGHT
    save(address=server.address, name="good", ssh_host="ubuntu-pc")
    comparing = compare(folder, [FindSettings(model=load_model_settings())], tell=lose_network(ssh))

    [report] = comparing

    assert report.gave_up is None
    assert [each.verdict for each in report.answers].count("failed") == 1


def lose_network(ssh: Ssh) -> Callable[[str], None]:
    """For the second question only."""

    def tell(step: str) -> None:
        if ": 2 of" in step:
            ssh.fail("unreachable")
            ssh.drop()
            wait_until(lambda: not _is_running(ssh.starts[-1]["pid"]))
        elif ": 3 of" in step:
            ssh.fail("ok")

    return tell


def test_comparing_through_a_tunnel_unloads_nothing_there(
    server: Server, folder: Path, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers["good"] = ALL_RIGHT
    server.loaded = ["someone else's"]
    save(address=server.address, name="good", ssh_host="ubuntu-pc")

    assert main(["model", "compare", str(folder)]) == 0

    assert "someone else's" in server.loaded
    [memory] = [line for line in capsys.readouterr().out.splitlines() if "Video memory" in line]
    assert "not known" in memory
    assert len(ssh.starts) == 1


def test_comparing_never_uses_this_pc_instead(
    server: Server,
    folder: Path,
    ssh: Ssh,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ghostcrawler.model.ADDRESS", server.address)
    server.answers["good"] = ALL_RIGHT
    save(name="good", ssh_host="ubuntu-pc", fall_back="true")
    ssh.fail("unreachable")

    assert main(["model", "compare", str(folder)]) == 1

    assert server.asked == []
    assert "ubuntu-pc can't be reached" in capsys.readouterr().err


# --- settings


def test_options_beat_the_saved_settings(
    slow_model: SlowModel, screen: FakeScreen, ssh: Ssh, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address="http://localhost:1/v1", name="saved", ssh_host="ubuntu-pc", answer_scale="pixels")

    # An address on its own is one that this PC can reach, as it always was.
    options = ["--address", slow_model.address, "--model", "chosen", "--answer-scale", "0-1000"]
    assert main(["model", "ask", "x", *options], screen=screen) == 0

    assert "0 to 1000" in capsys.readouterr().out
    assert slow_model.requests[0]["model"] == "chosen"
    assert ssh.starts == []


def test_a_saved_answer_scale_is_only_for_the_saved_model(
    slow_model: SlowModel, screen: FakeScreen, capsys: pytest.CaptureFixture[str]
) -> None:
    save(address=slow_model.address, name="saved", answer_scale="pixels")
    capsys.readouterr()

    main(["model", "ask", "x"], screen=screen)
    main(["model", "ask", "x", "--model", "another"], screen=screen)

    first, second = capsys.readouterr().out.splitlines()
    assert "in pixels" in first and "0 to 1000" in second


def test_a_tunnel_can_be_chosen_or_turned_off_for_one_command(
    model: FakeModel, screen: FakeScreen, ssh: Ssh
) -> None:
    model.positions["x"] = "[500, 500]"
    save(address=model.address, name="fake")

    assert main(["model", "ask", "x", "--ssh-host", "ubuntu-pc"], screen=screen) == 0
    assert len(ssh.starts) == 1

    save(ssh_host="ubuntu-pc")
    assert main(["model", "ask", "x", "--ssh-host", "none"], screen=screen) == 0
    assert len(ssh.starts) == 1


def test_model_settings_can_be_loaded_from_python() -> None:
    assert load_model_settings() == ModelSettings()

    save(name='odd "name" \u00e9', ssh_host="ubuntu-pc", timeout_s=30, fall_back="true")

    assert load_model_settings() == ModelSettings(
        name='odd "name" \u00e9', ssh_host="ubuntu-pc", timeout_s=30, fall_back=True
    )


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("address", "http://192.0.2.1:11434/v1", "is not on this PC"),
        ("name", "big:cloud", "is not on this PC"),
        ("name", "a\nb", "ordinary characters"),
        ("ssh_host", "a b", "alias"),
        ("timeout_s", "0", "greater than 0"),
    ],
)
def test_a_wrong_model_setting_is_not_saved(
    capsys: pytest.CaptureFixture[str], name: str, value: str, problem: str
) -> None:
    assert main(["settings", "set", f"model.{name}", value]) == 1
    assert problem in capsys.readouterr().err
    assert load_model_settings() == ModelSettings()


def test_a_host_cannot_be_an_option_of_ssh() -> None:
    # One such as ProxyCommand runs any program.
    with pytest.raises(ValueError, match="alias"):
        ModelSettings(ssh_host="-oProxyCommand=calc")


def test_a_tunnel_goes_only_to_the_chosen_computer() -> None:
    # The computer at the other end would otherwise send the images on, without encryption.
    with pytest.raises(ValueError, match="on that computer itself"):
        ModelSettings(address="http://192.0.2.1:11434/v1", ssh_host="ubuntu-pc", allow_remote=True)


def test_settings_show_keeps_long_values_apart(capsys: pytest.CaptureFixture[str]) -> None:
    save(name="release:2.0")
    capsys.readouterr()

    assert main(["settings", "show"]) == 0

    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert ["model.address", "http://localhost:11434/v1", "default"] in lines
    assert ["model.name", "release:2.0", "saved"] in lines
    assert ["model.ssh_host", "none", "default"] in lines


def test_a_damaged_settings_file_is_explained_by_find(
    config_folder: Path, screen: FakeScreen, capsys: pytest.CaptureFixture[str]
) -> None:
    file = config_folder / "ghostcrawler" / "settings.toml"
    file.parent.mkdir()
    file.write_text("[model")

    assert main(["find", "x"], screen=screen) == 1
    assert "settings reset" in capsys.readouterr().err
    with pytest.raises(SettingsFileError):
        load_model_settings()


def wait_until(happened: Any) -> None:
    give_up_at = time.monotonic() + 10
    while not happened():
        assert time.monotonic() < give_up_at
        time.sleep(0.01)
