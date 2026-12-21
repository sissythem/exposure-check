import gzip
import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import cast

import httpx
import pytest

from exposure_check.adapters import ollama
from exposure_check.adapters.ollama import (
    CHAT_DEADLINE_SECONDS,
    CHAT_TIMEOUT,
    MAX_REPLY_BYTES,
    SHOW_TIMEOUT,
    Sampling,
    Server,
    read_draft,
)
from exposure_check.core.chunks import MAX_CHUNK_CHARS, NUM_CTX
from exposure_check.core.draft import MAX_PROPOSALS, ModelErrorReason
from exposure_check.core.draft_read import (
    ChunkModelError,
    ChunkNotChecked,
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    RefusalReason,
)
from exposure_check.core.reply import reply_schema

# Planted in the draft, the replies and httpx's own errors. No outcome of a
# failure may carry it.
SENTINEL = "Zebedee Quorn"

DRAFT = (
    "The emails were shared by a member of the four-person compliance team.\n\n"
    f"The source, {SENTINEL}, joined that spring."
)

type Handler = Callable[[httpx.Request], httpx.Response]


def _chat(content: str, **envelope: object) -> httpx.Response:
    body: dict[str, object] = {
        "model": "invented-model",
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": "stop",
    }
    body.update(envelope)
    return httpx.Response(200, json=body)


def _proposals(*proposals: dict[str, object]) -> str:
    return json.dumps({"proposals": list(proposals)})


# JSON that json.loads cannot turn into a value without an error other than
# JSONDecodeError: nesting past the recursion limit, and an integer past
# Python's limit on digits.
DEEP_NESTING = "[" * 200_000
HUGE_NUMBER = "1" * 5000


def _raw(text: str) -> Handler:
    return lambda _: httpx.Response(200, content=text.encode())


TEAM: dict[str, object] = {"category": "small_group", "passages": ["four-person compliance team"]}


@dataclass
class FakeOllama:
    """A model server in memory: answers `/api/show` and `/api/chat`, and records each request."""

    show: Handler = field(default=lambda _: httpx.Response(200, json={"license": "invented"}))
    chat: Handler = field(default=lambda _: _chat(_proposals(TEAM)))
    requests: list[httpx.Request] = field(default_factory=list[httpx.Request])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/api/show":
            return self.show(request)
        if request.url.path == "/api/chat":
            return self.chat(request)
        return httpx.Response(404)

    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]

    def chat_bodies(self) -> list[dict[str, object]]:
        return [json.loads(r.content) for r in self.requests if r.url.path == "/api/chat"]

    def chat_messages(self) -> list[list[dict[str, str]]]:
        return [cast(list[dict[str, str]], body["messages"]) for body in self.chat_bodies()]


def _read(
    fake: FakeOllama,
    draft: str = DRAFT,
    *,
    server: Server | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> DraftRead | DraftRefused:
    return read_draft(
        draft,
        model="invented-model",
        server=server or Server(),
        transport=httpx.MockTransport(fake.handle),
        clock=clock,
    )


def _handler(handler: Handler) -> Handler:
    """Gives a lambda in a table of cases its type."""
    return handler


def _raises(error: type[httpx.TransportError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        message = f"{SENTINEL} at {request.url}"
        raise error(message, request=request)

    return handler


@pytest.mark.parametrize(
    ("host", "port"),
    [
        pytest.param("localhost", 11434, id="localhost"),
        pytest.param("ollama.invented", 11434, id="a name"),
        pytest.param("192.168.10.20", 11434, id="a private address"),
        pytest.param("0.0.0.0", 11434, id="every address"),  # noqa: S104 # refused, never bound
        pytest.param("::ffff:127.0.0.1", 11434, id="IPv4 written as IPv6"),
        pytest.param("::1%lo", 11434, id="IPv6 loopback with a zone"),
        pytest.param("127.1", 11434, id="a short form of 127.0.0.1"),
        pytest.param("127.0.0.1", 0, id="port 0"),
        pytest.param("127.0.0.1", 70000, id="a port past the highest"),
    ],
)
def test_a_server_that_is_not_a_loopback_literal_is_refused_before_any_request(
    host: str, port: int
) -> None:
    fake = FakeOllama()

    outcome = _read(fake, server=Server(host=host, port=port))

    assert outcome == DraftRefused(reason=RefusalReason.HOST_NOT_LOOPBACK)
    assert fake.requests == []


@pytest.mark.parametrize(
    ("host", "url_host"),
    [
        pytest.param("127.0.0.1", "127.0.0.1", id="the default"),
        pytest.param("127.0.0.2", "127.0.0.2", id="elsewhere in 127.0.0.0/8"),
        pytest.param("::1", "[::1]", id="IPv6"),
    ],
)
def test_a_loopback_literal_is_used_as_given(host: str, url_host: str) -> None:
    fake = FakeOllama()

    _read(fake, server=Server(host=host, port=11500))

    assert {str(r.url.copy_with(path="/")) for r in fake.requests} == {f"http://{url_host}:11500/"}


@pytest.mark.parametrize(
    "show",
    [
        pytest.param(
            {"remote_host": "https://ollama.invented:443", "remote_model": "big"}, id="both"
        ),
        pytest.param({"remote_host": "https://ollama.invented:443"}, id="host only"),
        pytest.param({"remote_model": "big"}, id="model only"),
        pytest.param({"remote_host": True}, id="a value of another type"),
    ],
)
def test_a_remote_model_is_refused_and_no_draft_is_sent(show: dict[str, object]) -> None:
    fake = FakeOllama(show=lambda _: httpx.Response(200, json=show))

    outcome = _read(fake)

    assert outcome == DraftRefused(reason=RefusalReason.MODEL_IS_REMOTE)
    assert fake.paths() == ["/api/show"]


@pytest.mark.parametrize(
    ("show", "reason"),
    [
        pytest.param(
            _handler(
                lambda _: httpx.Response(404, json={"error": f"model '{SENTINEL}' not found"})
            ),
            RefusalReason.MODEL_NOT_FOUND,
            id="model not pulled",
        ),
        pytest.param(_raises(httpx.ConnectError), RefusalReason.SERVER_UNREACHABLE, id="no server"),
        pytest.param(
            _handler(
                lambda _: httpx.Response(
                    307, headers={"Location": "http://ollama.invented/api/show"}
                )
            ),
            RefusalReason.SERVER_REPLY_UNUSABLE,
            id="redirect",
        ),
        pytest.param(
            _handler(lambda _: httpx.Response(200, content=b"[]")),
            RefusalReason.SERVER_REPLY_UNUSABLE,
            id="not an object",
        ),
        pytest.param(_raises(httpx.ReadTimeout), RefusalReason.SERVER_REPLY_UNUSABLE, id="timeout"),
        pytest.param(_raw(DEEP_NESTING), RefusalReason.SERVER_REPLY_UNUSABLE, id="deep nesting"),
        pytest.param(_raw(HUGE_NUMBER), RefusalReason.SERVER_REPLY_UNUSABLE, id="huge number"),
        pytest.param(
            _raw('{"remote_host": "https://ollama.invented", "remote_host": ""}'),
            RefusalReason.SERVER_REPLY_UNUSABLE,
            id="a key given twice",
        ),
    ],
)
def test_a_failed_question_about_the_model_refuses_the_draft(
    show: Handler, reason: RefusalReason
) -> None:
    fake = FakeOllama(show=show)

    outcome = _read(fake)

    assert outcome == DraftRefused(reason=reason)
    assert fake.paths() == ["/api/show"]
    assert SENTINEL not in repr(outcome)


def test_the_model_is_asked_about_before_the_draft_is_sent() -> None:
    fake = FakeOllama()

    outcome = _read(fake)

    assert fake.paths() == ["/api/show", "/api/chat"]
    assert json.loads(fake.requests[0].content) == {"model": "invented-model"}
    assert isinstance(outcome, DraftRead)
    assert [f.category.key for f in outcome.findings] == ["small_group"]


def test_the_chat_request_asks_for_one_reply_in_the_schema_with_the_draft_in_tags() -> None:
    fake = FakeOllama()

    _read(fake)

    (body,) = fake.chat_bodies()
    ((system, user),) = fake.chat_messages()
    assert body["stream"] is False
    assert body["think"] is False
    assert body["truncate"] is False
    assert body["shift"] is False
    assert body["format"] == reply_schema()
    assert body["options"] == {"num_ctx": NUM_CTX, "num_predict": 2048, "temperature": 0, "seed": 0}
    assert system["role"] == "system"
    assert "`small_group`" in system["content"]
    assert user == {"role": "user", "content": f"<draft>\n{DRAFT}\n</draft>"}


def test_sampling_settings_other_than_the_shipped_ones_reach_the_request() -> None:
    fake = FakeOllama()

    read_draft(
        DRAFT,
        model="invented-model",
        sampling=Sampling(temperature=0.3, seed=2),
        transport=httpx.MockTransport(fake.handle),
    )

    (body,) = fake.chat_bodies()
    assert body["options"] == {
        "num_ctx": NUM_CTX,
        "num_predict": 2048,
        "temperature": 0.3,
        "seed": 2,
    }


def test_each_request_carries_its_own_time_limits() -> None:
    fake = FakeOllama()

    _read(fake)

    show, chat = fake.requests
    assert show.extensions["timeout"] == SHOW_TIMEOUT.as_dict()
    assert chat.extensions["timeout"] == CHAT_TIMEOUT.as_dict()
    assert show.extensions["timeout"] != chat.extensions["timeout"]


@pytest.mark.parametrize(
    "model",
    [
        pytest.param("gpt-oss:cloud", id="the cloud tag"),
        pytest.param("invented/model: Cloud ", id="any case, with spaces"),
        pytest.param("gpt-oss:120b-cloud", id="a size tag ending in -cloud"),
    ],
)
def test_a_cloud_model_is_refused_before_any_request(model: str) -> None:
    fake = FakeOllama()

    outcome = read_draft(DRAFT, model=model, transport=httpx.MockTransport(fake.handle))

    assert outcome == DraftRefused(reason=RefusalReason.MODEL_IS_CLOUD)
    assert fake.requests == []


@pytest.mark.parametrize("model", ["cloud", "cloudy:4b", "invented:cloudless"])
def test_a_model_merely_named_like_cloud_is_asked_about(model: str) -> None:
    fake = FakeOllama()

    read_draft(DRAFT, model=model, transport=httpx.MockTransport(fake.handle))

    assert fake.paths() == ["/api/show", "/api/chat"]


@pytest.mark.parametrize("draft", ["", "  \n\n\t\n"])
def test_an_empty_draft_is_refused_before_any_request(draft: str) -> None:
    fake = FakeOllama()

    outcome = _read(fake, draft)

    assert outcome == DraftRefused(reason=RefusalReason.DRAFT_EMPTY)
    assert fake.requests == []


def test_a_long_draft_is_sent_in_chunks_that_each_fit() -> None:
    paragraph = "The compliance team met again. " * 30
    draft = "\n\n".join([paragraph.strip()] * 40)
    fake = FakeOllama(chat=_handler(lambda _: _chat(_proposals())))

    outcome = _read(fake, draft)

    users = [user["content"] for _, user in fake.chat_messages()]
    assert len(users) > 1
    assert isinstance(outcome, DraftRead)
    assert outcome.chunk_count == len(users)
    assert all(len(user) <= MAX_CHUNK_CHARS + len("<draft>\n\n</draft>") for user in users)


def test_the_real_transport_ignores_the_environment_and_goes_to_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://proxy.invented:3128")
    monkeypatch.setenv("OLLAMA_HOST", "ollama.invented:11434")
    fake = FakeOllama()
    built: list[dict[str, object]] = []

    def transport(**kwargs: object) -> httpx.BaseTransport:
        built.append(kwargs)
        return httpx.MockTransport(fake.handle)

    # The name the adapter calls, so read_draft builds its own transport.
    monkeypatch.setattr(ollama.httpx, "HTTPTransport", transport)

    outcome = read_draft(DRAFT, model="invented-model")

    assert built == [{"trust_env": False, "retries": 0}]
    assert isinstance(outcome, DraftRead)
    assert {str(r.url.copy_with(path="/")) for r in fake.requests} == {"http://127.0.0.1:11434/"}
    assert all("proxy-authorization" not in r.headers for r in fake.requests)


def _redirect(_: httpx.Request) -> httpx.Response:
    return httpx.Response(307, headers={"Location": "http://ollama.invented/api/chat"})


def _gzip(request: httpx.Request) -> httpx.Response:
    # A valid reply holding a real proposal, so only the compression is wrong.
    assert request.headers["accept-encoding"] == "identity"
    envelope = _chat(_proposals(TEAM)).content
    return httpx.Response(
        200, content=gzip.compress(envelope), headers={"Content-Encoding": "gzip"}
    )


def _declared_too_large(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=b"{}", headers={"Content-Length": str(MAX_REPLY_BYTES + 1)})


def _streamed_too_large(_: httpx.Request) -> httpx.Response:
    piece = SENTINEL.encode() * 1000
    return httpx.Response(200, content=iter([piece] * (MAX_REPLY_BYTES // len(piece) + 2)))


@pytest.mark.parametrize(
    ("chat", "reason"),
    [
        pytest.param(_redirect, NotCheckedReason.REDIRECTED, id="redirect"),
        pytest.param(
            _handler(lambda _: httpx.Response(500, text=SENTINEL)),
            NotCheckedReason.REQUEST_FAILED,
            id="500",
        ),
        pytest.param(_raises(httpx.ReadTimeout), NotCheckedReason.TIMED_OUT, id="timeout"),
        pytest.param(
            _raises(httpx.ConnectError), NotCheckedReason.REQUEST_FAILED, id="server gone"
        ),
        pytest.param(
            _raises(httpx.RemoteProtocolError), NotCheckedReason.REQUEST_FAILED, id="protocol"
        ),
        pytest.param(
            _declared_too_large, NotCheckedReason.REPLY_TOO_LARGE, id="Content-Length too large"
        ),
        pytest.param(
            _streamed_too_large, NotCheckedReason.REPLY_TOO_LARGE, id="body too large, no length"
        ),
        pytest.param(_gzip, NotCheckedReason.MALFORMED_REPLY, id="compressed"),
        pytest.param(
            _handler(lambda _: httpx.Response(200, content=f"{{{SENTINEL}".encode())),
            NotCheckedReason.MALFORMED_REPLY,
            id="envelope not JSON",
        ),
        pytest.param(
            _raw(DEEP_NESTING), NotCheckedReason.MALFORMED_REPLY, id="envelope nested deep"
        ),
        pytest.param(
            _raw(HUGE_NUMBER), NotCheckedReason.MALFORMED_REPLY, id="envelope huge number"
        ),
        pytest.param(
            _handler(lambda _: _chat(DEEP_NESTING)),
            NotCheckedReason.MALFORMED_REPLY,
            id="content nested deep",
        ),
        pytest.param(
            _handler(lambda _: _chat(HUGE_NUMBER)),
            NotCheckedReason.MALFORMED_REPLY,
            id="content huge number",
        ),
        pytest.param(
            # The last `done_reason` wins in json.loads, which would hide "length".
            _raw(
                '{"done": true, "done_reason": "length", "done_reason": "stop",'
                f' "message": {{"content": {json.dumps(_proposals(TEAM))}}}}}'
            ),
            NotCheckedReason.MALFORMED_REPLY,
            id="envelope key given twice",
        ),
        pytest.param(
            _handler(lambda _: httpx.Response(200, json={"done": True, "done_reason": "stop"})),
            NotCheckedReason.MALFORMED_REPLY,
            id="no message",
        ),
        pytest.param(
            _handler(lambda _: _chat(_proposals(TEAM), done=False)),
            NotCheckedReason.MALFORMED_REPLY,
            id="not done",
        ),
        pytest.param(
            _handler(lambda _: _chat(_proposals(TEAM), done_reason="length")),
            NotCheckedReason.CUT_SHORT,
            id="cut short at the length limit",
        ),
        pytest.param(
            _handler(lambda _: _chat(_proposals(TEAM), done_reason="unload")),
            NotCheckedReason.MALFORMED_REPLY,
            id="another done_reason",
        ),
        pytest.param(
            _handler(
                lambda _: httpx.Response(
                    200, json={"done": True, "done_reason": "stop", "message": {"content": 3}}
                )
            ),
            NotCheckedReason.MALFORMED_REPLY,
            id="content not a string",
        ),
        pytest.param(
            _handler(lambda _: _chat(f"not JSON {SENTINEL}")),
            NotCheckedReason.MALFORMED_REPLY,
            id="content not JSON",
        ),
        pytest.param(
            _handler(lambda _: _chat(json.dumps({"proposals": [], SENTINEL: 1}))),
            NotCheckedReason.MALFORMED_REPLY,
            id="unknown key",
        ),
        pytest.param(
            _handler(lambda _: _chat(json.dumps({"proposals": [{"passages": [SENTINEL]}]}))),
            NotCheckedReason.MALFORMED_REPLY,
            id="missing key",
        ),
        pytest.param(
            _handler(
                lambda _: _chat(
                    json.dumps({"proposals": [{"category": 1, "passages": [SENTINEL]}]})
                )
            ),
            NotCheckedReason.MALFORMED_REPLY,
            id="wrong type",
        ),
    ],
)
def test_a_chunk_whose_reply_fails_is_not_checked_and_carries_no_text(
    chat: Handler, reason: NotCheckedReason
) -> None:
    fake = FakeOllama(chat=chat)

    outcome = _read(fake)

    assert outcome == DraftRead(
        chunk_count=1,
        findings=(),
        model_errors=(),
        not_checked=(ChunkNotChecked(chunk=0, reason=reason),),
    )
    # One request each: a redirect is not followed and nothing is retried.
    assert fake.paths() == ["/api/show", "/api/chat"]
    assert SENTINEL not in repr(outcome)


def test_a_reply_that_trickles_in_past_the_deadline_is_not_checked() -> None:
    now = [0.0]

    def clock() -> float:
        return now[0]

    def trickle() -> Iterator[bytes]:
        for byte in b'{"done": true}':
            now[0] += CHAT_DEADLINE_SECONDS / 10
            yield bytes([byte])

    fake = FakeOllama(chat=lambda _: httpx.Response(200, content=trickle()))

    outcome = _read(fake, clock=clock)

    assert isinstance(outcome, DraftRead)
    assert outcome.not_checked == (ChunkNotChecked(chunk=0, reason=NotCheckedReason.TIMED_OUT),)


def test_unknown_keys_in_ollamas_envelope_are_ignored() -> None:
    fake = FakeOllama(
        chat=lambda _: _chat(_proposals(TEAM), thinking="", total_duration=5, logprobs=[])
    )

    outcome = _read(fake)

    assert isinstance(outcome, DraftRead)
    assert len(outcome.findings) == 1
    assert outcome.not_checked == ()


def test_an_unknown_category_is_a_model_error_naming_the_chunk_and_the_proposal() -> None:
    unknown: dict[str, object] = {"category": SENTINEL, "passages": ["four-person compliance team"]}
    fake = FakeOllama(chat=lambda _: _chat(_proposals(TEAM, unknown)))

    outcome = _read(fake)

    assert isinstance(outcome, DraftRead)
    assert outcome.model_errors == (
        ChunkModelError(chunk=0, proposal=1, reason=ModelErrorReason.UNKNOWN_CATEGORY),
    )
    assert outcome.not_checked == ()
    assert SENTINEL not in repr(outcome.model_errors)


def test_a_reply_over_the_proposal_cap_is_not_checked_but_keeps_its_findings() -> None:
    fake = FakeOllama(chat=lambda _: _chat(_proposals(*[TEAM] * (MAX_PROPOSALS + 3))))

    outcome = _read(fake)

    assert isinstance(outcome, DraftRead)
    assert [f.category.key for f in outcome.findings] == ["small_group"]
    assert outcome.not_checked == (
        ChunkNotChecked(chunk=0, reason=NotCheckedReason.OVER_PROPOSAL_CAP),
    )
