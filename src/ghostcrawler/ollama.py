"""What only Ollama can do, beyond the OpenAI-compatible questions."""

import http.client
import json
import time
import urllib.request
from typing import Any

from ghostcrawler.model import ModelSettings, opener_for

UNLOADED_WITHIN_S = 10


def unload_others(settings: ModelSettings) -> None:
    """Take every other model out of memory, so that they do not slow down this one.

    Ollama loads them again when they are next used. Does nothing if the server is not Ollama, or
    is not on this PC, including through a tunnel, because others may be using it.
    """
    if not settings.uses_this_pc:
        return
    wanted = {settings.name, f"{settings.name}:latest"}
    try:
        others = _loaded(settings) - wanted
        for name in others:
            _ask(settings, "/api/generate", {"model": name, "keep_alive": 0})
        give_up_at = time.monotonic() + UNLOADED_WITHIN_S
        while others & _loaded(settings) and time.monotonic() < give_up_at:
            time.sleep(0.1)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return  # Not Ollama, or not running, which the first question reports better.


def _loaded(settings: ModelSettings) -> set[str]:
    return {model["name"] for model in _ask(settings, "/api/ps")["models"]}


def _ask(settings: ModelSettings, path: str, body: dict[str, Any] | None = None) -> Any:
    address = settings.address.rstrip("/").removesuffix("/v1") + path
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(address, data, {"Content-Type": "application/json"})
    with opener_for(address).open(request, timeout=UNLOADED_WITHIN_S) as response:
        return json.loads(response.read())
