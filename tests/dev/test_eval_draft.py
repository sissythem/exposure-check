import json
from collections.abc import Callable
from pathlib import Path

import click
import httpx
import pytest
from typer.testing import CliRunner

from exposure_check.adapters import ollama
from exposure_check.adapters.ollama import Sampling
from exposure_check.core.draft_read import DraftRead, DraftRefused, RefusalReason
from exposure_check_dev.cli import app

runner = CliRunner(env={"COLUMNS": "100"})

DRAFT = (
    "The memo came from the two-person audit unit at Tollhurst council.\n\n"
    "The Mayor of Tollhurst, Imelda Crane, declined to comment on the memo.\n"
)
ANSWER: dict[str, object] = {
    "about": "An invented brief.",
    "concerns": [{"category": "small_group", "spans": [{"text": "the two-person audit unit"}]}],
    "decoys": [{"text": "The Mayor of Tollhurst, Imelda Crane"}],
}

type Handler = Callable[[httpx.Request], httpx.Response]


def _proposals(*passages: str) -> Handler:
    content = json.dumps(
        {"proposals": [{"category": "small_group", "passages": [p]} for p in passages]}
    )
    envelope = {"message": {"content": content}, "done": True, "done_reason": "stop"}
    return lambda _: httpx.Response(200, json=envelope)


@pytest.fixture
def requests() -> list[httpx.Request]:
    return []


@pytest.fixture
def serve(
    monkeypatch: pytest.MonkeyPatch, requests: list[httpx.Request]
) -> Callable[[Handler], None]:
    """Point `dev eval-draft` at a model server in memory that answers chats with `chat`."""

    def install(chat: Handler) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return (
                httpx.Response(200, json={}) if request.url.path == "/api/show" else chat(request)
            )

        real = ollama.read_draft

        def read_draft(draft: str, *, model: str, sampling: Sampling) -> DraftRead | DraftRefused:
            return real(
                draft, model=model, sampling=sampling, transport=httpx.MockTransport(handle)
            )

        monkeypatch.setattr(ollama, "read_draft", read_draft)

    return install


@pytest.fixture
def evals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A set of one invented draft, in a folder that is also the working directory."""
    folder = tmp_path / "set"
    folder.mkdir()
    (folder / "01-audit-memo.md").write_text(DRAFT, encoding="utf-8")
    (folder / "01-audit-memo.json").write_text(json.dumps(ANSWER), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return folder


def _files(root: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


def _run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, ["eval-draft", *args], prog_name="dev")
    return result.exit_code, click.unstyle(result.stdout)


def test_each_model_reads_every_draft_three_times_with_the_run_settings(
    serve: Callable[[Handler], None], requests: list[httpx.Request], evals: Path
) -> None:
    serve(_proposals("two-person audit unit"))

    exit_code, output = _run(str(evals), "--model", "invented:1b", "--model", "invented:2b")

    chats = [json.loads(r.content) for r in requests if r.url.path == "/api/chat"]
    assert [(c["model"], c["options"]["temperature"], c["options"]["seed"]) for c in chats] == [
        ("invented:1b", 0.0, 0),
        ("invented:1b", 0.3, 1),
        ("invented:1b", 0.3, 2),
        ("invented:2b", 0.0, 0),
        ("invented:2b", 0.3, 1),
        ("invented:2b", 0.3, 2),
    ]
    assert exit_code == 0
    assert output.count("    Recall: 100.0% (1 of 1 concerns found)") == 6
    assert "    Recall by expected category: small_group 1 of 1, timing 0 of 0," in output
    assert "Prompt SHA-256: " in output
    assert "    Recall at least 70.0%: pass (worst 100.0%)" in output


def test_a_wrong_flag_on_a_decoy_fails_the_gate_and_exits_1(
    serve: Callable[[Handler], None], evals: Path
) -> None:
    serve(_proposals("two-person audit unit", "Imelda Crane"))

    exit_code, output = _run(str(evals), "--model", "invented:1b", "--details")

    assert exit_code == 1
    assert "    Wrong flags: 43.48 per 1,000 words (1 in 23 words counted)" in output
    assert "Wrong flags at most 1.00 per 1,000 words: fail (worst 43.48)" in output
    assert '      Wrong flag (small_group): "Imelda Crane"' in output


def test_a_lost_passage_is_counted_by_the_change_that_would_have_kept_it(
    serve: Callable[[Handler], None], evals: Path
) -> None:
    serve(_proposals("The Two-Person Audit Unit"))

    _, output = _run(str(evals), "--model", "invented:1b", "--details")

    assert "passage_not_in_draft 1" in output
    assert "kept them: case 1, quotes 0, dashes 0, other 0" in output
    assert '      Missed (small_group): "the two-person audit unit"' in output


def test_a_run_writes_no_file_and_never_calls_a_draft_safe_or_clean(
    serve: Callable[[Handler], None], evals: Path, tmp_path: Path
) -> None:
    serve(_proposals())
    before = _files(tmp_path)

    _, output = _run(str(evals), "--model", "invented:1b", "--details")

    assert _files(tmp_path) == before
    assert "safe" not in output.lower()
    assert "clean" not in output.lower()


def test_a_server_that_cannot_be_reached_counts_every_draft_as_not_checked(
    monkeypatch: pytest.MonkeyPatch, evals: Path
) -> None:
    def unreachable(draft: str, *, model: str, sampling: Sampling) -> DraftRefused:
        return DraftRefused(reason=RefusalReason.SERVER_UNREACHABLE)

    monkeypatch.setattr(ollama, "read_draft", unreachable)

    exit_code, output = _run(str(evals), "--model", "invented:1b")

    assert exit_code == 1
    assert "server_unreachable 1" in output
    assert "    Drafts that count as not checked: 1" in output
    assert "Wrong flags at most 1.00 per 1,000 words: fail (worst n/a)" in output


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        pytest.param(
            {**ANSWER, "decoys": [{"text": "audit unit at Tollhurst"}]},
            "01-audit-memo.json: decoys[0] overlaps a concern.",
            id="decoy over a concern",
        ),
        pytest.param(
            {**ANSWER, "concerns": [{"category": "seniority", "spans": [{"text": "memo"}]}]},
            "01-audit-memo.json: concerns[0].category is not a category in the table.",
            id="unknown category",
        ),
    ],
)
def test_an_answer_file_that_cannot_be_used_stops_the_run_with_exit_2(
    serve: Callable[[Handler], None],
    requests: list[httpx.Request],
    evals: Path,
    answer: dict[str, object],
    message: str,
) -> None:
    serve(_proposals())
    (evals / "01-audit-memo.json").write_text(json.dumps(answer), encoding="utf-8")

    result = runner.invoke(app, ["eval-draft", str(evals), "--model", "invented:1b"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr.strip().endswith(message)
    assert "Tollhurst" not in result.stderr
    assert "seniority" not in result.stderr
    assert requests == []


@pytest.mark.parametrize(
    ("name", "message"),
    [
        pytest.param("02-orphan.md", "02-orphan.md: has no answer file beside it.", id="no answer"),
        pytest.param("02-orphan.json", "02-orphan.json: has no draft beside it.", id="no draft"),
    ],
)
def test_a_draft_and_its_answer_file_come_in_pairs(evals: Path, name: str, message: str) -> None:
    (evals / name).write_text("{}", encoding="utf-8")

    result = runner.invoke(app, ["eval-draft", str(evals), "--model", "invented:1b"])

    assert result.exit_code == 2
    assert result.stderr.strip().endswith(message)
