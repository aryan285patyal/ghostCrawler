from pathlib import Path

import pytest
from PIL import Image

from ghostcrawler import FakeMouseBackend, FakeScreen
from ghostcrawler.cli import main


def test_chrome_mode_fails_closed_without_a_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    script = tmp_path / "click.yaml"
    script.write_text("actions:\n- type: click\n  find: the Search button\n")
    mouse = FakeMouseBackend()
    screen = FakeScreen(Image.new("RGB", (800, 600)))
    assert main(["run", str(script), "--chrome", "--check"], mouse, screen) == 0
    assert main(["run", str(script), "--chrome"], mouse, screen) == 1
    assert "browser open" in capsys.readouterr().err
    assert not mouse.calls


@pytest.mark.parametrize("address", [
    "https://user:secret@example.invalid/", "file://example.invalid/share", "https:",
])
def test_browser_open_rejects_unsafe_addresses_without_repeating_them(
    capsys: pytest.CaptureFixture[str], address: str,
) -> None:
    assert main(["browser", "open", address]) == 1
    assert "secret" not in capsys.readouterr().err
