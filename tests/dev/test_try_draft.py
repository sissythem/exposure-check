import json
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import click
import httpx
import pytest
from typer.testing import CliRunner

from exposure_check.adapters import ollama
from exposure_check.core.draft import MAX_PROPOSALS
from exposure_check_dev.cli import app

runner = CliRunner(env={"COLUMNS": "100"})

EXAMPLES = Path(__file__).parents[2] / "examples"
SENTINEL = "Zebedee Quorn"

type Handler = Callable[[httpx.Request], httpx.Response]


class Serve(Protocol):
    def __call__(self, chat: Handler, show: Handler = ..., /) -> None: ...


def _model_found(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={})


@pytest.fixture
def requests() -> list[httpx.Request]:
    """The requests the fake model server received during the test."""
    return []


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch, requests: list[httpx.Request]) -> Serve:
    """Point `dev try-draft` at a model server in memory, given its two handlers."""

    def install(chat: Handler, show: Handler = _model_found) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return show(request) if request.url.path == "/api/show" else chat(request)

        real = ollama.read_draft

        def read_draft(draft: str, *, model: str) -> object:
            return real(draft, model=model, transport=httpx.MockTransport(handle))

        monkeypatch.setattr(ollama, "read_draft", read_draft)

    return install


def _reply(content: str) -> Handler:
    envelope = {"message": {"content": content}, "done": True, "done_reason": "stop"}
    return lambda _: httpx.Response(200, json=envelope)


def _run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, ["try-draft", *args], prog_name="dev")
    return result.exit_code, click.unstyle(result.output)


def test_findings_are_shown_with_our_descriptions_and_exit_1(
    serve: Serve,
) -> None:
    serve(_reply((EXAMPLES / "draft-proposals.json").read_text(encoding="utf-8")))

    exit_code, output = _run(str(EXAMPLES / "draft.md"))

    assert exit_code == 1
    assert output.startswith("The draft was sent in 1 chunk.\n")
    assert '"board meeting": line 9 (offset 476), line 10 (offset 571)' in output
    assert "  Chunk 0 proposal 5: its category is not in the table." in output
    assert "Chunks not checked:\n  None." in output
    assert "seniority" not in output


def test_the_default_model_is_asked_for_unless_another_is_named(
    serve: Serve, requests: list[httpx.Request]
) -> None:
    serve(_reply('{"proposals": []}'))

    _run(str(EXAMPLES / "draft.md"))
    _run(str(EXAMPLES / "draft.md"), "--model", "invented:1b")

    shown = [json.loads(r.content)["model"] for r in requests if r.url.path == "/api/show"]
    assert shown == ["qwen3:4b", "invented:1b"]


def test_a_chunk_that_fails_is_listed_as_not_checked_and_exits_2(
    serve: Serve,
) -> None:
    serve(lambda _: httpx.Response(500, text=SENTINEL))

    exit_code, output = _run(str(EXAMPLES / "draft.md"))

    assert exit_code == 2
    assert "None kept. This does not mean the draft cannot expose a source." in output
    assert "Chunks not checked:\n  Chunk 0: the request to the model server failed." in output
    assert SENTINEL not in output


def test_findings_and_a_chunk_not_checked_exit_3(serve: Serve) -> None:
    team = {"category": "small_group", "passages": ["four-person compliance team"]}
    serve(_reply(json.dumps({"proposals": [team] * (MAX_PROPOSALS + 1)})))

    exit_code, output = _run(str(EXAMPLES / "draft.md"))

    assert exit_code == 3
    assert f"Chunk 0: the reply had more than {MAX_PROPOSALS} proposals" in output


def test_a_draft_that_was_never_sent_says_so_and_exits_2(serve: Serve) -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(SENTINEL, request=request)

    serve(unreachable, unreachable)

    exit_code, output = _run(str(EXAMPLES / "draft.md"))

    assert exit_code == 2
    assert output == (
        "The draft was not checked: could not reach the model server. Is Ollama running?\n"
    )


def test_an_empty_draft_says_nothing_was_sent_and_exits_2(
    serve: Serve, requests: list[httpx.Request], tmp_path: Path
) -> None:
    serve(_reply('{"proposals": []}'))
    draft = tmp_path / "draft.md"
    draft.write_text("  \n\n", encoding="utf-8")

    exit_code, output = _run(str(draft))

    assert exit_code == 2
    assert output == "The draft is empty: nothing was sent.\n"
    assert requests == []
