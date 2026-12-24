"""Read a draft with a model served by Ollama on this machine.

This is the only code that talks to the network, and it talks only to a
literal loopback address. It never reads `OLLAMA_HOST` or any other setting
from the environment, ignores proxy settings, follows no redirects, and limits
the time and size of every reply. Before any of the draft is sent, it asks the
server about the model (`/api/show`) and refuses one that is served from
somewhere else (`remote_host` or `remote_model` in the reply).

Every failure becomes a fixed reason. No message from httpx, the server or the
model is kept, because each can quote a URL, the draft or the reply.
"""

import ipaddress
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum, auto
from importlib import resources
from typing import Final, assert_never, cast

import httpx

from exposure_check.core.chunks import NUM_CTX, REPLY_TOKENS, Chunk, split_draft
from exposure_check.core.draft_read import (
    ChunkReply,
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    RefusalReason,
    combine,
)
from exposure_check.core.json_text import JsonTextError, parse_json
from exposure_check.core.prompt import build_messages
from exposure_check.core.reply import reply_schema

DEFAULT_HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = 11434

# One cap for both replies. `/api/show` carries the model's template, licence
# and parameters, a few tens of kilobytes for common models. A chat reply at
# every cap is about 30,000 characters of passages, under 130 KB even if each
# were four bytes and escaped twice. 1 MiB is several times both, and small
# enough to hold in memory without a second thought.
MAX_REPLY_BYTES: Final = 1024 * 1024

# The server is on this machine, so connecting either works at once or is
# refused at once. Sending a chunk of 10,000 characters takes no time at all.
_CONNECT_SECONDS: Final = 2.0
_WRITE_SECONDS: Final = 30.0
# `/api/show` reads files the server already has, and answers in well under a
# second; 10 seconds a read and 30 in all leave room for a busy laptop.
SHOW_TIMEOUT: Final = httpx.Timeout(
    connect=_CONNECT_SECONDS, read=10.0, write=_WRITE_SECONDS, pool=_CONNECT_SECONDS
)
SHOW_DEADLINE_SECONDS: Final = 30.0
# With `stream: false`, Ollama sends nothing until the whole reply is written,
# so the read timeout must cover loading the model, reading up to 7,000
# tokens of prompt and writing up to 2,048 tokens. A 4-billion-parameter model
# on a laptop processor can manage a few tokens a second, which is several
# minutes. 10 minutes a read and 15 in all, per chunk.
CHAT_TIMEOUT: Final = httpx.Timeout(
    connect=_CONNECT_SECONDS, read=600.0, write=_WRITE_SECONDS, pool=_CONNECT_SECONDS
)
CHAT_DEADLINE_SECONDS: Final = 900.0


@dataclass(frozen=True, slots=True)
class Sampling:
    """How the model picks each token: `options.temperature` and `options.seed`.

    The defaults are what the tool ships: at temperature 0 the same chunk gives
    the same reply while the model stays loaded, so runs can be compared. The
    first reply after it loads can differ. `dev eval-draft` also runs at other
    settings; see design/decisions.md.
    """

    temperature: float = 0.0
    seed: int = 0


SHIPPED_SAMPLING: Final = Sampling()
# A thinking model such as qwen3 would otherwise spend its reply budget on
# reasoning. Ollama accepts `false` for a model that does not think, and
# refuses only `true`.
THINK: Final = False


_MAX_PORT: Final = 65535
_OK: Final = 200
_NOT_FOUND: Final = 404
# Every 3xx is a redirect we do not follow, whatever its code.
_REDIRECTS: Final = range(300, 400)


class NotLoopbackError(ValueError):
    """The server address is not a literal loopback address. The message does not repeat it."""

    def __init__(self) -> None:
        super().__init__(
            "The model server must be at a literal loopback address, such as 127.0.0.1 or ::1."
        )


@dataclass(frozen=True, slots=True)
class Server:
    """Where the model server listens. Checked by `server_url` before any request."""

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT


DEFAULT_SERVER: Final = Server()


def server_url(server: Server) -> str:
    """The base URL for `server`. Raises `NotLoopbackError` unless it is a loopback address.

    Only a literal address is accepted, never a name: `localhost` is looked up
    in the system's resolver and the hosts file, which can point anywhere.
    IPv4 addresses in 127.0.0.0/8 and the IPv6 address `::1` are accepted.
    An IPv4 address written as IPv6 (`::ffff:127.0.0.1`) and an address with a
    zone (`::1%lo`) are refused: neither is needed, and each is one more way
    for an address to mean something other than it looks.
    """
    try:
        address = ipaddress.ip_address(server.host)
    except ValueError:
        raise NotLoopbackError from None
    if isinstance(address, ipaddress.IPv4Address):
        url_host = str(address)
        is_loopback = address.is_loopback
    else:
        url_host = f"[{address}]"
        is_loopback = address == ipaddress.IPv6Address("::1") and address.scope_id is None
    if not is_loopback or isinstance(server.port, bool) or not 1 <= server.port <= _MAX_PORT:
        raise NotLoopbackError
    return f"http://{url_host}:{server.port}"


def is_cloud_model(model: str) -> bool:
    """Whether Ollama would run `model` on ollama.com, judged from its name alone.

    Ollama sends a chat for a model whose tag is `cloud` (`gpt-oss:cloud`) to
    ollama.com, and its `/api/show` reply need not say so. Tags such as
    `120b-cloud` name cloud models too. Both are refused before any request.
    """
    _, colon, tag = model.rpartition(":")
    tag = tag.strip().lower()
    return bool(colon) and (tag == "cloud" or tag.endswith("-cloud"))


def read_draft(  # noqa: PLR0913 # all but the draft are keyword-only, with defaults
    draft: str,
    *,
    model: str,
    server: Server = DEFAULT_SERVER,
    sampling: Sampling = SHIPPED_SAMPLING,
    transport: httpx.BaseTransport | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> DraftRead | DraftRefused:
    """Send each chunk of `draft` to `model`, and combine what comes back.

    `draft` must already have its line endings as `\n`, as Python's text
    reading gives them; a `\r` would hide paragraph breaks from the chunker.
    `sampling` is for the evals; the tool sends the shipped settings.
    `transport` replaces the network in tests, and `clock` the time.
    """
    try:
        base_url = server_url(server)
    except NotLoopbackError:
        return DraftRefused(reason=RefusalReason.HOST_NOT_LOOPBACK)
    if is_cloud_model(model):
        return DraftRefused(reason=RefusalReason.MODEL_IS_CLOUD)
    chunks = split_draft(draft)
    if not chunks:
        return DraftRefused(reason=RefusalReason.DRAFT_EMPTY)
    template = _prompt_template()
    with _client(base_url, transport) as client:
        session = _Session(client, clock)
        refusal = _check_model(session, model)
        if refusal is not None:
            return DraftRefused(reason=refusal)
        replies = [_read_chunk(session, model, sampling, template, chunk) for chunk in chunks]
    return combine(draft, chunks, replies)


def _prompt_template() -> str:
    # Shipped inside the package, so it is in the wheel; see design/decisions.md.
    return (resources.files("exposure_check") / "prompts" / "draft_read.md").read_text(
        encoding="utf-8"
    )


def _client(base_url: str, transport: httpx.BaseTransport | None) -> httpx.Client:
    # A transport is always given, built here with `trust_env=False` so it
    # reads no SSL settings from the environment, and httpx builds no proxy
    # from HTTP_PROXY or ALL_PROXY when it has a transport. The client's own
    # `trust_env=False` is belt and braces: in httpx 0.29 it acts only when no
    # transport is given.
    return httpx.Client(
        base_url=base_url,
        transport=transport or httpx.HTTPTransport(trust_env=False, retries=0),
        trust_env=False,
        follow_redirects=False,
        # Asked for plainly, so the size cap counts the bytes that are parsed
        # and a small compressed reply cannot unpack into a large one.
        headers={"Accept-Encoding": "identity"},
    )


def _check_model(session: _Session, model: str) -> RefusalReason | None:
    """Why the draft may not be sent to `model`, or None if it may."""
    try:
        reply = session.post("/api/show", {"model": model}, SHOW_TIMEOUT, SHOW_DEADLINE_SECONDS)
    except _RequestFailedError as error:
        return _refusal_for(error.failure)
    if not isinstance(reply, dict):
        return RefusalReason.SERVER_REPLY_UNUSABLE
    fields = cast(dict[str, object], reply)
    # Absent for a local model: Ollama leaves both keys out when they are
    # empty. Any other value, of any type, refuses the model.
    if any(fields.get(key) not in (None, "") for key in ("remote_host", "remote_model")):
        return RefusalReason.MODEL_IS_REMOTE
    return None


def _read_chunk(
    session: _Session, model: str, sampling: Sampling, template: str, chunk: Chunk
) -> ChunkReply:
    """The text of the model's reply for one chunk, or why the chunk is not checked."""
    messages = build_messages(template, chunk.text)
    body: dict[str, object] = {
        "model": model,
        "messages": [
            {"role": "system", "content": messages.system},
            {"role": "user", "content": messages.user},
        ],
        "stream": False,
        "format": reply_schema(),
        "think": THINK,
        # Without these, Ollama drops the start of a prompt that is too long
        # for the context, or of the reply, and says nothing. With them it
        # refuses the prompt, or stops the reply as cut short.
        "truncate": False,
        "shift": False,
        "options": {
            "num_ctx": NUM_CTX,
            "num_predict": REPLY_TOKENS,
            "temperature": sampling.temperature,
            "seed": sampling.seed,
        },
    }
    try:
        reply = session.post("/api/chat", body, CHAT_TIMEOUT, CHAT_DEADLINE_SECONDS)
    except _RequestFailedError as error:
        return _not_checked_for(error.failure)
    return _content(reply)


def _content(reply: object) -> ChunkReply:
    """The model's text from Ollama's reply, read only as far as needed.

    Other keys are ignored: Ollama adds fields between versions (timings,
    `thinking`, log probabilities), and none of them changes what we use.
    """
    if not isinstance(reply, dict):
        return NotCheckedReason.MALFORMED_REPLY
    fields = cast(dict[str, object], reply)
    message = fields.get("message")
    content = cast(dict[str, object], message).get("content") if isinstance(message, dict) else None
    if fields.get("done") is not True or not isinstance(content, str):
        return NotCheckedReason.MALFORMED_REPLY
    done_reason = fields.get("done_reason")
    if done_reason == "length":
        return NotCheckedReason.CUT_SHORT
    if done_reason != "stop":
        return NotCheckedReason.MALFORMED_REPLY
    return content


class _Failure(StrEnum):
    UNREACHABLE = auto()
    TIMED_OUT = auto()
    REQUEST_FAILED = auto()
    REDIRECTED = auto()
    NOT_FOUND = auto()
    BAD_STATUS = auto()
    TOO_LARGE = auto()
    MALFORMED = auto()


class _RequestFailedError(Exception):
    """A request that gave no usable reply. Carries the kind of failure, never a message."""

    def __init__(self, failure: _Failure) -> None:
        super().__init__(f"The request failed: {failure}.")
        self.failure = failure


class _Session:
    """Posts JSON and reads the reply within the time and size limits."""

    def __init__(self, client: httpx.Client, clock: Callable[[], float]) -> None:
        self._client = client
        self._clock = clock

    def post(
        self, path: str, body: dict[str, object], timeout: httpx.Timeout, deadline: float
    ) -> object:
        """The reply's JSON. Raises `_RequestFailedError` for any other outcome."""
        started = self._clock()
        # httpx's messages can quote the URL or the reply, so none is kept:
        # each error becomes one fixed kind, raised from None.
        try:
            with self._client.stream("POST", path, json=body, timeout=timeout) as response:
                _check_status(response)
                raw = self._read_capped(response, started, deadline)
        except httpx.ConnectError, httpx.ConnectTimeout:
            raise _RequestFailedError(_Failure.UNREACHABLE) from None
        except httpx.TimeoutException:
            raise _RequestFailedError(_Failure.TIMED_OUT) from None
        except httpx.HTTPError:
            raise _RequestFailedError(_Failure.REQUEST_FAILED) from None
        return _json(raw)

    def _read_capped(self, response: httpx.Response, started: float, deadline: float) -> bytes:
        # httpx's read timeout restarts with every piece that arrives, so a
        # server sending a byte at a time could go on for ever. The deadline is
        # checked after each piece, so a reply ends at most one read timeout
        # past it.
        body = bytearray()
        # A compressed reply was refused before this, so these are the bytes
        # as sent.
        for piece in response.iter_bytes():
            body.extend(piece)
            if len(body) > MAX_REPLY_BYTES:
                raise _RequestFailedError(_Failure.TOO_LARGE)
            if self._clock() - started > deadline:
                raise _RequestFailedError(_Failure.TIMED_OUT)
        return bytes(body)


def _check_status(response: httpx.Response) -> None:
    """Raise unless the reply is a plain 200 whose declared size is within the cap."""
    status = response.status_code
    if status in _REDIRECTS:
        raise _RequestFailedError(_Failure.REDIRECTED)
    if status == _NOT_FOUND:
        raise _RequestFailedError(_Failure.NOT_FOUND)
    if status != _OK:
        raise _RequestFailedError(_Failure.BAD_STATUS)
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise _RequestFailedError(_Failure.MALFORMED)
    # Checked so an oversized reply is refused before it is read, but not
    # trusted: the body is counted as it arrives too.
    length = response.headers.get("content-length")
    if length is None:
        return
    if not (length.isascii() and length.isdigit()):
        raise _RequestFailedError(_Failure.MALFORMED)
    if int(length) > MAX_REPLY_BYTES:
        raise _RequestFailedError(_Failure.TOO_LARGE)


def _json(raw: bytes) -> object:
    try:
        return parse_json(raw.decode("utf-8"))
    # The decoder's message quotes the bytes it could not read. A key given
    # twice is malformed too: `{"remote_host": "...", "remote_host": ""}`
    # must not read as a local model.
    except UnicodeDecodeError, JsonTextError:
        raise _RequestFailedError(_Failure.MALFORMED) from None


def _refusal_for(failure: _Failure) -> RefusalReason:
    match failure:
        case _Failure.UNREACHABLE:
            return RefusalReason.SERVER_UNREACHABLE
        case _Failure.NOT_FOUND:
            return RefusalReason.MODEL_NOT_FOUND
        case (
            _Failure.TIMED_OUT
            | _Failure.REQUEST_FAILED
            | _Failure.REDIRECTED
            | _Failure.BAD_STATUS
            | _Failure.TOO_LARGE
            | _Failure.MALFORMED
        ):
            return RefusalReason.SERVER_REPLY_UNUSABLE
        case _:
            assert_never(failure)


def _not_checked_for(failure: _Failure) -> NotCheckedReason:
    match failure:
        case _Failure.TIMED_OUT:
            return NotCheckedReason.TIMED_OUT
        case _Failure.REDIRECTED:
            return NotCheckedReason.REDIRECTED
        case _Failure.TOO_LARGE:
            return NotCheckedReason.REPLY_TOO_LARGE
        case _Failure.MALFORMED:
            return NotCheckedReason.MALFORMED_REPLY
        case (
            _Failure.UNREACHABLE
            | _Failure.REQUEST_FAILED
            | _Failure.NOT_FOUND
            | _Failure.BAD_STATUS
        ):
            return NotCheckedReason.REQUEST_FAILED
        case _:
            assert_never(failure)
