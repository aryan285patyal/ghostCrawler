"""Asks a vision model where something is in an image."""

import base64
import http.client
import io
import json
import re
import socket
import time
import urllib.error
import urllib.request
from ipaddress import ip_address
from typing import TYPE_CHECKING, Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from ghostcrawler.notes import say
from ghostcrawler.reply import positions_in
from ghostcrawler.tunnel import Tunnel, TunnelError, keep_tunnels_open, tunnel_to

if TYPE_CHECKING:
    # Not imported when running: loading Pillow would slow down every other command.
    from PIL import Image

ADDRESS = "http://localhost:11434/v1"
"""Ollama's, on the computer it runs on."""

NO_SSH = "none"

LOADING_CHECKED_EVERY_S = 1

AnswerScale = Literal["0-1000", "pixels"]
"""What a model's numbers mean: 0 to 1000 across the image, or pixels of the image it was sent."""

# Qwen models were trained to answer like this. Asked for JSON, qwen3.5:9b missed more.
PROMPT = """Output the center point of {description} as [x, y], where {scale}. \
If it is not in the image, reply only: not found"""


class ModelError(Exception):
    """The model gave no usable answer. The message is shown to the user."""


class ModelUnavailableError(ModelError):
    """The model on the other computer cannot be used at all now, so one on this PC may do."""


class NoPositionError(ModelError):
    """The model replied, but not with one position. It may not have found the thing."""

    def __init__(self, message: str, reply: str) -> None:
        super().__init__(f"{message}. It replied: {reply or '(nothing)'}")
        self.reason = message
        self.reply = reply


def is_this_pc(address: str) -> bool:
    """Also for a tunnel made by hand, which begins on this one. See `uses_this_pc`."""
    host = urlsplit(address).hostname or ""
    try:
        return host == "localhost" or ip_address(host).is_loopback
    except ValueError:
        return False


class SavedModelSettings(BaseModel):
    """The model settings that can be kept between runs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    address: str = ADDRESS
    """Where an OpenAI-compatible server is listening. With ssh_host, as that computer sees it."""

    name: Annotated[str, Field(min_length=1)] = "qwen3.5:9b"
    """The model to use, as the server calls it. Ollama's cloud models count as remote."""

    answer_scale: AnswerScale = "0-1000"

    timeout_s: Annotated[float, Field(gt=0, le=86_400, allow_inf_nan=False)] = 120
    """How long the server may stay silent. The first answer is slow, while the model loads."""

    ssh_host: str = NO_SSH
    """The computer that the model runs on, as `ssh` knows it, such as an alias in ~/.ssh/config.
    It is reached through a tunnel. `none` means that there is no tunnel."""

    fall_back: bool = False
    """Whether to use the same model in Ollama on this PC when ssh_host cannot be used."""

    @field_validator("address")
    @classmethod
    def _is_a_web_address(cls, address: str) -> str:
        parts = urlsplit(address)
        try:
            (parts.hostname or "").encode("idna")  # As it is when connecting to it.
            valid = parts.scheme in ("http", "https") and parts.hostname and parts.port != 0
        except ValueError:
            valid = False
        if not (valid and address.isascii()):
            raise ValueError("must look like http://localhost:11434/v1")
        return address

    @field_validator("name")
    @classmethod
    def _can_be_saved(cls, name: str) -> str:
        if not name.isprintable():
            raise ValueError("must have only ordinary characters")
        return name

    @field_validator("ssh_host")
    @classmethod
    def _is_one_computer(cls, host: str, others: ValidationInfo) -> str:
        # ssh would take one that starts with - as an option, which can run any program.
        if not re.fullmatch(r"\w[\w.@-]*", host, re.ASCII):
            raise ValueError("must be an alias from ~/.ssh/config, or user@computer, or none")
        address = others.data.get("address")
        if host != NO_SSH and address is not None:
            if not (is_this_pc(address) and urlsplit(address).scheme == "http"):
                raise ValueError(
                    f"needs an address on that computer itself, such as {ADDRESS}, not {address}"
                )
        return host

    @property
    def uses_this_pc(self) -> bool:
        return self.ssh_host == NO_SSH and is_this_pc(self.address)

    def _may_be_remote(self) -> bool:
        return False

    @model_validator(mode="after")
    def _stays_on_this_pc(self) -> Self:
        if self._may_be_remote():
            return self
        where = None
        if not is_this_pc(self.address):
            where = self.address
        elif self.name.lower().endswith(("-cloud", ":cloud")):
            # Ollama takes these at its local address, then passes them on to its own servers.
            where = f"The model {self.name}"
        if where:
            raise ValueError(
                f"{where} is not on this PC, and images can show private things. "
                "Allow remote models to use it anyway"
            )
        return self


class ModelSettings(SavedModelSettings):
    prompt: str = PROMPT
    """What the model is asked. {description} becomes the thing to find, and {scale} what the
    answer scale means."""

    allow_remote: bool = False
    """Whether images may be sent to another computer. They can show private things. ssh_host
    does not need it, because it names the one computer that they go to."""

    @field_validator("prompt")
    @classmethod
    def _asks_for_something(cls, prompt: str) -> str:
        if "{description}" not in prompt:
            raise ValueError("must contain {description}")
        return prompt

    def _may_be_remote(self) -> bool:
        return self.allow_remote


class ModelAnswer(BaseModel):
    """What a model answered, unconverted. It is not a Sighting until it is in pixels."""

    model_config = ConfigDict(frozen=True)

    x: int | float
    y: int | float
    scale: AnswerScale
    reply: str
    """Everything the model said."""
    model: str
    image_width: int
    image_height: int


def ask(
    image: "Image.Image", description: str, settings: ModelSettings = ModelSettings()
) -> ModelAnswer:
    """Ask the model where the described thing is in image, and give back its own numbers.

    Raises NoPositionError if its reply does not hold exactly one position, and ModelError if
    it did not reply at all.
    """
    if not description.strip():
        raise ModelError("Describe what to find")
    scale = {
        "0-1000": "both numbers go from 0 to 1000 across the image",
        "pixels": f"both numbers are pixels of the image, which is {image.width} by "
        f"{image.height} pixels",
    }[settings.answer_scale]
    # The description goes in last, so that nothing in it is replaced.
    prompt = settings.prompt.replace("{scale}", scale).replace("{description}", description)
    reply = reply_to(image, prompt, settings)
    positions = positions_in(reply)
    if not positions:
        raise NoPositionError(f"The model gave no position for {description}", reply)
    if len(positions) > 1:
        raise NoPositionError(
            f"The model gave {len(positions)} different positions for {description}", reply
        )
    [(x, y)] = positions
    return ModelAnswer(
        x=x,
        y=y,
        scale=settings.answer_scale,
        reply=reply,
        model=settings.name,
        image_width=image.width,
        image_height=image.height,
    )


def reply_to(image: "Image.Image", question: str, settings: ModelSettings) -> str:
    """Everything the model says to a question about image. Raises ModelError if it says nothing."""
    # Checked again, because model_copy does not, and it decides where the image may go.
    settings = ModelSettings.model_validate(settings.model_dump())
    try:
        return _ask_server(image, question, settings)
    except ModelUnavailableError as failure:
        if not settings.fall_back:
            raise
        here = settings.model_copy(update={"address": ADDRESS, "ssh_host": NO_SSH})
        try:
            reply = _send(image, question, here)
        except ModelError as also:
            raise ModelError(f"{failure}. This PC can't be used instead: {also}") from also
        say(f"{failure}. GhostCrawler used {settings.name} on this PC instead")
        return reply


def _ask_server(image: "Image.Image", question: str, settings: ModelSettings) -> str:
    if settings.ssh_host == NO_SSH:
        return _send(image, question, settings)
    give_up_at = time.monotonic() + settings.timeout_s
    with keep_tunnels_open():
        dropped_before = False
        while True:
            try:
                tunnel = tunnel_to(
                    settings.ssh_host, settings.address, remember_failure=settings.fall_back
                )
            except TunnelError as failure:
                raise ModelUnavailableError(str(failure)) from failure
            try:
                return _send(image, question, settings, tunnel)
            except _DroppedError as dropped:
                if dropped_before:
                    raise ModelUnavailableError(str(dropped)) from dropped
                dropped_before = True
            except _LoadingError as loading:
                if time.monotonic() >= give_up_at:
                    raise ModelError(
                        f"The model on {settings.ssh_host} is still loading after "
                        f"{settings.timeout_s:g} seconds"
                    ) from loading
                time.sleep(LOADING_CHECKED_EVERY_S)


class _DroppedError(Exception):
    """The tunnel closed during a question."""


class _LoadingError(Exception):
    """The server is there, but its model is not in memory yet. Only llama-server says so."""


def _send(
    image: "Image.Image", prompt: str, settings: ModelSettings, tunnel: Tunnel | None = None
) -> str:
    png = io.BytesIO()
    image.convert("RGB").save(png, "PNG")
    picture = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
    content = [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": picture}},
    ]
    body = {
        "model": settings.name,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,  # The likeliest answer, and the same one each time.
        "reasoning_effort": "none",  # Thinking first is much slower.
    }
    address = tunnel.address if tunnel else settings.address
    request = urllib.request.Request(
        address.rstrip("/") + "/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    if tunnel:
        tunnel.forget_refusals()
    server = f"The model server {f'on {tunnel.host}' if tunnel else f'at {address}'}"
    try:
        try:
            with opener_for(address).open(request, timeout=settings.timeout_s) as response:
                answer = response.read()
        except urllib.error.HTTPError as refusal:
            with refusal:
                said = refusal.read(2000).decode(errors="replace")
            if tunnel and refusal.code == 503 and "loading model" in said.lower():
                raise _LoadingError from refusal
            if tunnel and refusal.code == 404 and "not found" in said and "model" in said:
                raise ModelUnavailableError(
                    f"{tunnel.host} does not have the model {settings.name}. If it uses Ollama, "
                    f"run this there: ollama pull {settings.name}"
                ) from refusal
            raise ModelError(f"{server} refused with error {refusal.code}: {said}") from refusal
    except (OSError, http.client.HTTPException) as failure:
        reason = failure.reason if isinstance(failure, urllib.error.URLError) else failure
        if tunnel and not isinstance(reason, TimeoutError):
            if refused := tunnel.why_refused():
                raise ModelUnavailableError(refused) from failure
            if not tunnel.is_open:
                raise _DroppedError(f"The SSH connection to {tunnel.host} dropped") from failure
            raise ModelError(f"{server} broke off its answer ({reason})") from failure
        if isinstance(reason, TimeoutError):
            raise ModelError(
                f"{server} did not answer within {settings.timeout_s:g} seconds"
            ) from failure
        raise ModelError(f"{server} could not be reached. Is it running? ({reason})") from failure
    try:
        return _Completion.model_validate_json(answer).choices[0].message.content or ""
    except ValidationError as invalid:
        raise ModelError(
            f"{server} gave something that is not an OpenAI-compatible answer"
        ) from invalid


class _Message(BaseModel):
    content: str | None


class _Choice(BaseModel):
    message: _Message


class _Completion(BaseModel):
    """The parts used of an OpenAI-compatible answer."""

    choices: Annotated[list[_Choice], Field(min_length=1)]


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could lead to another computer."""

    def redirect_request(self, *_: object) -> None:
        return None


class _LocalConnection(http.client.HTTPConnection):
    """Tries IPv4 first. Windows would try IPv6, where Ollama does not listen, for 2 seconds."""

    def connect(self) -> None:
        try:
            self.sock = socket.create_connection(("127.0.0.1", self.port), self.timeout)
        except ConnectionRefusedError:
            self.sock = socket.create_connection(("::1", self.port), self.timeout)


class _LocalHandler(urllib.request.HTTPHandler):
    def http_open(self, request: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_LocalConnection, request)


def opener_for(address: str) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = [_NoRedirects()]
    if is_this_pc(address):
        handlers.append(urllib.request.ProxyHandler({}))  # A proxy can be another computer.
    if urlsplit(address).hostname == "localhost":
        handlers.append(_LocalHandler())
    return urllib.request.build_opener(*handlers)
