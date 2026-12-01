"""One request to a chat model, written for whichever wire its provider speaks.

Every model call goes through `complete`: OpenAI's chat completions (OpenAI, Gemini's
compatible layer, any server speaking it) or Anthropic's Messages API. Callers write their
content in the chat-completions shape (text parts, `image_url` parts carrying a data URL);
the messages wire translates it here, and nowhere else.
"""
from __future__ import annotations

import base64
import functools
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from io import BytesIO
from typing import Any

import httpx
from PIL import Image

from graphme.adapters.strict_schema import portable
from graphme.providers import Wire

MALFORMED = "the model endpoint returned a malformed response"
ANTHROPIC_VERSION = "2023-06-01"
MAX_TOKENS = 16_000
# ponytail: fixed at 16000; stream with a setting if one page's output overflows it
_CUT_SHORT = frozenset({"max_tokens", "refusal"})
MAX_IMAGE_SIDE = 8000
MAX_IMAGE_BASE64 = 5 * 1024 * 1024
"""What the Messages API takes for one image: pixels on a side, and base64 characters."""
MANY_IMAGES = 20
MANY_IMAGES_SIDE = 2000
USE_SAID_EVERY = 60.0
"""How often, in seconds, the tokens spent so far are said in the log."""

_log = logging.getLogger(__name__)


class Use:
    """The calls and tokens the answers reported since the server started -- input counting
    cache reads and writes -- said in the log every `USE_SAID_EVERY` seconds: what a build
    costs, on any provider."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.calls = self.input_tokens = self.output_tokens = 0
        self.steps: dict[str, list[int]] = {}
        """Each asking step's [calls, input tokens, output tokens], by the answer's schema name."""
        self.said = 0.0

    def add(self, model: str, usage: Any, step: str = "answer") -> None:
        if not isinstance(usage, dict):
            usage = {}
        took_in = sum(int(usage.get(k) or 0) for k in (
            "prompt_tokens", "input_tokens", "cache_read_input_tokens",
            "cache_creation_input_tokens"))
        took_out = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        with self.lock:
            self.calls += 1
            self.input_tokens += took_in
            self.output_tokens += took_out
            tally = self.steps.setdefault(step, [0, 0, 0])
            tally[0] += 1
            tally[1] += took_in
            tally[2] += took_out
            due = time.monotonic() - self.said >= USE_SAID_EVERY
            if due:
                self.said = time.monotonic()
                said = (self.calls, self.input_tokens, self.output_tokens)
                steps = ", ".join(f"{name} {calls} ({took // 1000}k in)" for name, (calls, took, _)
                                  in sorted(self.steps.items(), key=lambda kv: -kv[1][0]))
        if due:
            _log.info("model use since start: %d calls, %d input tokens, %d output tokens "
                      "(%s); by step: %s", *said, model, steps)


USE = Use()
"""Past `MANY_IMAGES` in one request, the Messages API takes each at most this on a side."""
MAX_IMAGES = 100
MAX_REQUEST_BASE64 = 32 * 1024 * 1024
"""The most images, and base64 characters of them, one Messages request may carry."""

Content = str | list[dict[str, Any]]

TRANSIENT_STATUS = frozenset({408, 429, 502, 503, 504, 529})
"""Endpoint answers that say nothing about the request (529 is Anthropic's "overloaded").
A caller retries them on its own schedule, counted apart from the attempts a malformed
answer gets."""


def is_transient(error: httpx.HTTPError) -> bool:
    """A timeout or a dropped connection always; a status only when it says "not now"."""
    if not isinstance(error, httpx.HTTPStatusError):
        return True
    return error.response.status_code in TRANSIENT_STATUS


REFUSED_STATUS = frozenset({400, 413, 422})
"""Endpoint answers turning this one request down -- its content, its size. Another page is
not turned down for it, so the page goes unanswered and the rest are read. A refused key or
a missing model (401, 403, 404) would turn every page down, and stops the reading."""


class Refused(RuntimeError):
    """The provider answered and would not say: a content filter, a refusal. Asked again,
    the same request is turned down again."""


def refused(error: httpx.HTTPError) -> bool:
    return (isinstance(error, httpx.HTTPStatusError)
            and error.response.status_code in REFUSED_STATUS)


MODEL_IMAGE_LONG_EDGE = 1568
MODEL_IMAGE_PIXELS = 1_150_000
"""The largest picture a model reads whole, whoever is asked. Anthropic counts a picture as
width x height / 750 tokens and scales anything past 1568 pixels on its long edge or about
1.15 megapixels down to that before it reads it (~1,530 tokens); OpenAI scales a page to 768
pixels on its short side (~1,100 tokens); Gemini counts 258 tokens for every 768-pixel tile, so
a larger picture only costs more. Held here, a page reads as it did and is never billed past
this, and a picture is uploaded no larger than it is read."""


def image_part(png: bytes) -> dict[str, Any]:
    """A picture as one part of a chat message, under its own type, held to
    `MODEL_IMAGE_LONG_EDGE` and `MODEL_IMAGE_PIXELS`. The model answers in normalised
    coordinates and by unit ids, so a smaller picture of the same page changes no answer's
    meaning."""
    held = _held(png)
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{picture_type(held)};base64,"
                      + base64.b64encode(held).decode("ascii")},
    }


def picture_type(image: bytes) -> str:
    """A picture's media type: crops are kept as WebP (as JPEG or PNG before), pages as PNG."""
    if image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg" if image.startswith(b"\xff\xd8") else "image/png"


# Every question about a page sends the same page: shrunk once, not once a call. A few pages
# are in flight at a time, each held with its shrunk copy (~1.5 MB a page).
@functools.lru_cache(maxsize=32)
def _held(png: bytes) -> bytes:
    try:
        image = Image.open(BytesIO(png))
        width, height = image.size
    except (OSError, ValueError):
        return png  # not a picture this side reads; the provider judges it
    scale = min(1.0, MODEL_IMAGE_LONG_EDGE / max(width, height),
                (MODEL_IMAGE_PIXELS / (width * height)) ** 0.5)
    if scale >= 1.0:
        return png
    # Rounded down, so neither limit is passed; the long edge exactly at its limit when it binds.
    size = (max(1, int(width * scale + 1e-9)), max(1, int(height * scale + 1e-9)))
    out = BytesIO()
    image.resize(size, Image.Resampling.LANCZOS).save(out, format="PNG")
    return out.getvalue()


@dataclass(frozen=True, slots=True)
class Endpoint:
    wire: Wire
    base_url: str
    model: str
    key: str | None = field(default=None, repr=False)


def auth_headers(wire: Wire, key: str | None) -> dict[str, str]:
    """How the provider is told who is asking: a bearer token, or Anthropic's own headers."""
    if wire == "messages":
        headers = {"anthropic-version": ANTHROPIC_VERSION}
        if key is not None:
            headers["x-api-key"] = key
        return headers
    return {} if key is None else {"Authorization": f"Bearer {key}"}


RESTARTS: dict[str, Callable[[], tuple[str, str]]] = {}
"""By a stand-in address: the server's current `(address, key)`, started if it is not running.
A request to a stand-in goes to that current address, never to one remembered."""


def complete(
    client: httpx.Client,
    endpoint: Endpoint,
    *,
    system: str,
    content: Content,
    schema: dict[str, Any] | None = None,
    name: str = "answer",
) -> str:
    """The model's answer as text. With a schema the answer is held to it (JSON); `name` is
    the schema's name on the chat-completions wire. A stand-in address (`RESTARTS`) is asked
    for the server's current address and key at every call, and once more when it refuses."""
    current = RESTARTS.get(endpoint.base_url.rstrip("/"))
    if current is None:
        return _complete(client, endpoint, system=system, content=content, schema=schema,
                         name=name)
    for attempt in (0, 1):
        base_url, key = current()
        try:
            return _complete(client, replace(endpoint, base_url=base_url, key=key),
                             system=system, content=content, schema=schema, name=name)
        except httpx.ConnectError:
            if attempt:
                raise
    raise AssertionError("unreachable")


def _complete(
    client: httpx.Client,
    endpoint: Endpoint,
    *,
    system: str,
    content: Content,
    schema: dict[str, Any] | None,
    name: str,
) -> str:
    base = endpoint.base_url.rstrip("/")
    headers = auth_headers(endpoint.wire, endpoint.key)
    if endpoint.wire == "messages":
        response = client.post(f"{base}/messages", headers=headers,
                               json=_messages_body(endpoint.model, system, content, schema))
        response.raise_for_status()
        text = _messages_text(response)
        USE.add(endpoint.model, response.json().get("usage"), name)
        return text
    body: dict[str, Any] = {
        "model": endpoint.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
    }
    if schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": name, "strict": True, "schema": schema},
        }
    response = client.post(f"{base}/chat/completions", headers=headers, json=body)
    response.raise_for_status()
    try:
        choice = response.json()["choices"][0]
        text = choice["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise RuntimeError(MALFORMED) from error
    if choice.get("finish_reason") == "content_filter":
        raise Refused(f"{MALFORMED} (finish_reason=content_filter)")
    if not isinstance(text, str):
        raise RuntimeError(MALFORMED)
    USE.add(endpoint.model, response.json().get("usage"), name)
    return text


def _messages_body(
    model: str, system: str, content: Content, schema: dict[str, Any] | None
) -> dict[str, Any]:
    parts = content if isinstance(content, str) else _anthropic_parts(content)
    body: dict[str, Any] = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "messages": [{"role": "user", "content": parts}],
    }
    if schema is not None:
        body["output_config"] = {"format": {"type": "json_schema", "schema": portable(schema)}}
    return body


def _anthropic_parts(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The parts as Messages parts, within the API's many-image limits: refused here, with the
    limit named, rather than by a 400 that says nothing about which page."""
    images = sum(part.get("type") == "image_url" for part in content)
    if images > MAX_IMAGES:
        raise ValueError(f"a Messages request takes at most {MAX_IMAGES} images; "
                         f"this one has {images}")
    side = MANY_IMAGES_SIDE if images > MANY_IMAGES else MAX_IMAGE_SIDE
    parts = [_anthropic_part(part, side) for part in content]
    total = sum(len(part["source"]["data"]) for part in parts if part.get("type") == "image")
    if total > MAX_REQUEST_BASE64:
        raise ValueError(f"a Messages request takes at most {MAX_REQUEST_BASE64} base64 "
                         f"characters of images; this one has {total}")
    return parts


def _anthropic_part(part: dict[str, Any], side: int = MAX_IMAGE_SIDE) -> dict[str, Any]:
    """A chat-completions part as a Messages part: text is the same, an image is base64."""
    if part.get("type") != "image_url":
        return part
    header, _, data = part["image_url"]["url"].partition(",")
    if not header.startswith("data:") or not header.endswith(";base64"):
        raise ValueError("only data-URL images can be sent on the messages wire")
    media_type, data = _fitted(header.removeprefix("data:").removesuffix(";base64"), data, side)
    return {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                        "data": data}}


def _fitted(media_type: str, data: str, side: int = MAX_IMAGE_SIDE) -> tuple[str, str]:
    """The image scaled down to what the Messages API takes; within its limits, untouched.
    The other wires scale on their side. The model answers in normalised coordinates, so a
    smaller picture of the same page changes no answer's meaning."""
    try:
        image = Image.open(BytesIO(base64.b64decode(data)))
        width, height = image.size
    except (OSError, ValueError):
        return media_type, data  # not an image this side can read; the provider judges it
    if max(width, height) <= side and len(data) <= MAX_IMAGE_BASE64:
        return media_type, data
    scale = min(1.0, side / max(width, height))
    while True:
        size = (max(1, int(width * scale)), max(1, int(height * scale)))
        resized = image.resize(size, Image.Resampling.LANCZOS)
        for kind, format_, page in (("image/png", "PNG", resized),
                                    ("image/jpeg", "JPEG", resized.convert("RGB"))):
            buffer = BytesIO()
            page.save(buffer, format=format_, **({"quality": 85} if format_ == "JPEG" else {}))
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
            if len(encoded) <= MAX_IMAGE_BASE64:
                return kind, encoded
        scale *= 0.75


def _messages_text(response: httpx.Response) -> str:
    """The text blocks joined; any other block (a thinking block) is not the answer."""
    try:
        answer = response.json()
        stop = answer.get("stop_reason")
        text = "".join(block["text"] for block in answer["content"]
                       if block.get("type") == "text")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise RuntimeError(MALFORMED) from error
    if stop == "refusal":
        raise Refused(f"{MALFORMED} (stop_reason={stop})")
    if stop in _CUT_SHORT:
        raise RuntimeError(f"{MALFORMED} (stop_reason={stop})")
    if not text:
        raise RuntimeError(MALFORMED)
    return text
