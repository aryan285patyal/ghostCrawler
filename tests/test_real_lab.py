"""Asks the real model on another computer, through the real ssh, about an image made here.

Nothing on the screen is captured or clicked. Give the computer as ssh knows it:
$env:GHOSTCRAWLER_TEST_SSH_HOST = "alias"; uv run pytest -m real_lab
GHOSTCRAWLER_TEST_MODEL chooses another model.
"""

import os
import subprocess

import pytest
from PIL import Image, ImageDraw

from ghostcrawler import Area, FindSettings, ModelError, ModelSettings, find
from ghostcrawler.tunnel import ssh_program

HOST = os.environ.get("GHOSTCRAWLER_TEST_SSH_HOST", "")
MODEL = os.environ.get("GHOSTCRAWLER_TEST_MODEL", "qwen3.5:9b")

pytestmark = [
    pytest.mark.real_lab,
    pytest.mark.skipif(not HOST, reason="GHOSTCRAWLER_TEST_SSH_HOST is not set"),
]


def on_lab(command: str) -> str:
    ssh = [*ssh_program(), "-o", "BatchMode=yes", HOST, command]
    return subprocess.run(ssh, capture_output=True, text=True, timeout=30, check=True).stdout


def test_a_button_is_found_on_the_graphics_card() -> None:
    # Large and unchecked, because this is about the connection and not how well the model sees.
    image = Image.new("RGB", (1280, 800), "white")
    button = Area(700, 200, 1100, 400)
    draw = ImageDraw.Draw(image)
    draw.rectangle((button.left, button.top, button.right, button.bottom), fill="#1565c0")
    draw.text((900, 300), "Search", fill="white", font_size=64, anchor="mm")

    settings = FindSettings(model=ModelSettings(name=MODEL, ssh_host=HOST, timeout_s=600), check=False)
    result = find(["the Search button"], image=image, settings=settings)

    [sighting] = result.sightings
    assert sighting.image_position in button
    # Every layer, and not some of them on the processor.
    running = on_lab('PATH="$HOME/.local/opt/ollama/bin:$PATH" ollama ps').splitlines()
    [loaded] = [line for line in running if MODEL in line]
    assert "100% GPU" in loaded


def test_the_model_server_is_not_open_to_the_network() -> None:
    listening = [line.split()[3] for line in on_lab("ss -ltn").splitlines() if ":11434 " in line]
    assert listening and all(each.startswith(("127.0.0.1:", "[::1]:")) for each in listening)


def test_a_model_that_is_not_there_is_explained() -> None:
    settings = FindSettings(model=ModelSettings(name="no-such-model", ssh_host=HOST))
    with pytest.raises(ModelError, match="does not have the model no-such-model"):
        find(["x"], image=Image.new("RGB", (64, 64)), settings=settings)
