import json
import os
import subprocess
import sys
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, Protocol

import click
import httpx
import pytest
from typer.testing import CliRunner

from exposure_check.adapters import ollama
from exposure_check.cli import app
from exposure_check.core.draft import MAX_PROPOSALS, ModelErrorReason
from exposure_check.core.draft_read import (
    ChunkModelError,
    ChunkNotChecked,
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    RefusalReason,
)
from exposure_check.core.wording import (
    DRAFT_READ_IS_ADVISORY,
    NOT_A_CLEARANCE,
    model_error_text,
    part_not_checked_text,
    refusal_text,
)

# A fixed width keeps the help's line breaks the same on every terminal.
runner = CliRunner(env={"COLUMNS": "100"})

EXAMPLES = Path(__file__).parents[1] / "examples"
DRAFT = str(EXAMPLES / "draft.md")
MODEL = ("--model", "invented:1b")
SENTINEL = "Zebedee Quorn"
NOTHING = '{"proposals": []}'
TEAM = {"category": "small_group", "passages": ["four-person compliance team"]}
FOUND_TEAM = json.dumps({"proposals": [TEAM]})

type Handler = Callable[[httpx.Request], httpx.Response]


class Serve(Protocol):
    def __call__(self, reply: str, *, show_status: int = 200) -> None: ...


@pytest.fixture
def sent() -> list[str]:
    """The text of each part of a draft that the fake model server was sent."""
    return []


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch, sent: list[str]) -> Serve:
    """Point the command at a model server in memory that gives every part the same reply."""

    def install(reply: str, *, show_status: int = 200) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/show":
                return httpx.Response(show_status, json={})
            sent.append(json.loads(request.content)["messages"][1]["content"])
            envelope = {"message": {"content": reply}, "done": True, "done_reason": "stop"}
            return httpx.Response(200, json=envelope)

        real = ollama.read_draft

        def read_draft(draft: str, *, model: str) -> object:
            return real(draft, model=model, transport=httpx.MockTransport(handle))

        monkeypatch.setattr(ollama, "read_draft", read_draft)

    return install


@pytest.fixture
def outcome(monkeypatch: pytest.MonkeyPatch) -> Callable[[DraftRead | DraftRefused], None]:
    """Make the draft read return a given outcome."""

    def install(value: DraftRead | DraftRefused) -> None:
        def read_draft(_: str, *, model: str) -> DraftRead | DraftRefused:
            del model
            return value

        monkeypatch.setattr(ollama, "read_draft", read_draft)

    return install


@pytest.fixture
def pdf(tmp_path: Path) -> str:
    path = tmp_path / "memo.pdf"
    path.write_bytes(b"%PDF-1.7\n")
    return str(path)


def _run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, args, prog_name="exposure-check")
    return result.exit_code, _plain(result.output)


def _run_json(*args: str) -> tuple[int, dict[str, Any]]:
    result = runner.invoke(app, [*args, "--json"], prog_name="exposure-check")
    return result.exit_code, json.loads(result.stdout)


def _plain(output: str) -> str:
    # typer colours its help when GITHUB_ACTIONS is set, as it is in CI.
    return click.unstyle(output)


def test_help_describes_the_command_and_its_exit_codes() -> None:
    exit_code, output = _run("--help")

    assert exit_code == 0
    assert "Usage: exposure-check [OPTIONS] [FILE]..." in output
    assert "it cannot" in output
    assert "2: something was not checked." in output


def test_help_offers_no_shell_completion() -> None:
    # Installing completion writes to the shell profile, and this tool writes
    # no files.
    _, output = _run("--help")

    assert "--install-completion" not in output


@pytest.mark.parametrize(
    "args", [(), ("--no-draft-read",), ("--json",), ("--model", " ")], ids=" ".join
)
def test_a_run_given_nothing_to_check_shows_help_and_does_not_exit_zero(
    args: tuple[str, ...],
) -> None:
    exit_code, output = _run(*args)

    assert exit_code == 2
    assert "Usage: exposure-check" in output


def test_the_installed_command_is_named_exposure_check() -> None:
    (script,) = entry_points(group="console_scripts", name="exposure-check")

    assert script.value == "exposure_check.cli:app"


def test_a_read_draft_is_reported_with_our_descriptions_and_exits_1(serve: Serve) -> None:
    serve((EXAMPLES / "draft-proposals.json").read_text(encoding="utf-8"))

    exit_code, output = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 1
    assert output == (
        f"Draft: {DRAFT}\n"
        "  Sent to the model in 1 part.\n"
        "  Found: Names a team, role or group small enough that readers could list its members.\n"
        '    "four-person compliance team": line 6\n'
        '    "the only\\nengineer on the team who had joined that spring": line 9\n'
        "  Found: Gives a date, time or order of events that only a few people would know.\n"
        '    "on the evening of 14 March, during the night shift": line 7\n'
        "  Found: Shows who could have seen a document, attended a meeting or used a system.\n"
        '    "board meeting": line 9, line 10\n'
        "  Found: Points to a specific place, such as an office, a floor or a room,"
        " that only some people use.\n"
        '    "third floor of\\nthe company\'s Pellingham office": line 10\n'
        "  Suggestions from the model that failed our checks and are not shown:\n"
        "    1: its category is not one of ours.\n"
        "    2: a passage does not appear in the draft, even allowing for spacing.\n"
        "\n"
        f"{DRAFT_READ_IS_ADVISORY}\n"
        f"{NOT_A_CLEARANCE}\n"
    )


def test_json_carries_the_same_facts_as_the_text(serve: Serve, pdf: str) -> None:
    lost = {"category": "seniority", "passages": ["the leak"]}
    serve(json.dumps({"proposals": [TEAM, lost]}))

    exit_code, report = _run_json(pdf, "--draft", DRAFT, *MODEL)

    assert exit_code == 3
    assert report == {
        "schema_version": 1,
        "files": [
            {
                "path": pdf,
                "type": "pdf",
                "not_checked": [
                    {
                        "reason": "type_not_supported",
                        "message": "this version cannot check files of this type yet.",
                    }
                ],
            }
        ],
        "draft": {
            "path": DRAFT,
            "read": True,
            "part_count": 1,
            "findings": [
                {
                    "category": "small_group",
                    "description": "Names a team, role or group small enough that readers could"
                    " list its members.",
                    "passages": [
                        {
                            "text": "four-person compliance team",
                            "total_places": 1,
                            "places": [{"line": 6}],
                        }
                    ],
                }
            ],
            "not_checked": [],
            "suggestions_not_kept": [
                {
                    "reason": "unknown_category",
                    "message": "its category is not one of ours.",
                    "count": 1,
                }
            ],
        },
        "notes": [DRAFT_READ_IS_ADVISORY, NOT_A_CLEARANCE],
    }


def test_a_draft_read_with_nothing_found_exits_0_and_is_no_clearance(serve: Serve) -> None:
    serve(NOTHING)

    exit_code, output = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 0
    assert "Nothing was flagged in what was checked." in output
    assert output.endswith(f"{DRAFT_READ_IS_ADVISORY}\n{NOT_A_CLEARANCE}\n")


@pytest.mark.parametrize("reason", ModelErrorReason)
def test_lost_suggestions_alone_are_counted_and_exit_0(
    reason: ModelErrorReason, outcome: Callable[[DraftRead | DraftRefused], None]
) -> None:
    lost = tuple(ChunkModelError(chunk=0, proposal=index, reason=reason) for index in range(2))
    outcome(DraftRead(chunk_count=1, findings=(), model_errors=lost, not_checked=()))

    exit_code, output = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 0
    assert f"    2: {model_error_text(reason)}\n" in output
    assert NOT_A_CLEARANCE in output


@pytest.mark.parametrize("reason", RefusalReason)
def test_a_draft_that_was_refused_exits_2_and_never_reads_as_nothing_found(
    reason: RefusalReason, outcome: Callable[[DraftRead | DraftRefused], None]
) -> None:
    outcome(DraftRefused(reason=reason))

    exit_code, output = _run("--draft", DRAFT, *MODEL)
    _, report = _run_json("--draft", DRAFT, *MODEL)

    assert exit_code == 2
    assert f"  Not checked: {refusal_text(reason)}\n" in output
    assert "Nothing was flagged" not in output
    assert "findings" not in report["draft"]


@pytest.mark.parametrize("reason", NotCheckedReason)
def test_a_part_that_was_not_checked_is_named_and_exits_2(
    reason: NotCheckedReason, outcome: Callable[[DraftRead | DraftRefused], None]
) -> None:
    part = ChunkNotChecked(chunk=1, reason=reason)
    outcome(DraftRead(chunk_count=3, findings=(), model_errors=(), not_checked=(part,)))

    exit_code, output = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 2
    assert f"part 2 of 3 of the draft: {part_not_checked_text(reason)}\n" in output


def test_a_draft_with_no_part_checked_does_not_say_nothing_was_flagged(serve: Serve) -> None:
    serve(SENTINEL)

    exit_code, output = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 2
    assert "Nothing was flagged" not in output
    assert SENTINEL not in output


def test_findings_in_a_reply_over_the_cap_exit_3(serve: Serve) -> None:
    serve(json.dumps({"proposals": [TEAM] * (MAX_PROPOSALS + 1)}))

    exit_code, _ = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 3


def test_a_model_the_server_does_not_have_exits_2(serve: Serve, sent: list[str]) -> None:
    serve(FOUND_TEAM, show_status=404)

    exit_code, output = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 2
    assert refusal_text(RefusalReason.MODEL_NOT_FOUND) in output
    assert sent == []


@pytest.mark.parametrize("model", [(), ("--model", ""), ("--model", "  ")], ids=repr)
def test_a_draft_with_no_model_named_is_not_checked_and_the_files_still_are_reported(
    model: tuple[str, ...], pdf: str
) -> None:
    exit_code, output = _run(pdf, "--draft", DRAFT, *model)

    assert exit_code == 2
    assert "Not checked: no model was named to read it." in output
    assert f"{pdf} (PDF)" in output


def test_no_draft_read_wins_over_model(serve: Serve, sent: list[str]) -> None:
    serve(FOUND_TEAM)

    exit_code, output = _run("--draft", DRAFT, *MODEL, "--no-draft-read")

    assert exit_code == 2
    assert "turned off with --no-draft-read" in output
    assert sent == []


def test_no_draft_read_needs_no_draft(pdf: str) -> None:
    exit_code, output = _run(pdf, *MODEL, "--no-draft-read")

    assert exit_code == 2
    assert "this version cannot check files of this type yet" in output


def test_a_model_without_a_draft_is_a_usage_error_and_nothing_is_reported(pdf: str) -> None:
    result = runner.invoke(app, [pdf, *MODEL], prog_name="exposure-check")

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "--model needs --draft" in result.stderr


def test_a_usage_error_escapes_a_file_name_taken_for_an_option() -> None:
    exit_code, output = _run("--\x1b[2J\u202ememo")

    assert exit_code == 2
    assert r"--\x1b[2J\u202ememo" in output


def test_an_unknown_file_is_not_checked_and_a_finding_beside_it_exits_3(
    serve: Serve, tmp_path: Path
) -> None:
    unknown = tmp_path / "memo.pdf"
    unknown.write_text("Not a PDF, whatever its name says.", encoding="utf-8")
    serve(FOUND_TEAM)

    alone, output = _run(str(unknown))
    with_a_finding, _ = _run(str(unknown), "--draft", DRAFT, *MODEL)

    assert alone == 2
    assert "does not match any type this tool knows" in output
    assert with_a_finding == 3


def test_a_missing_file_does_not_stop_the_others(pdf: str) -> None:
    exit_code, report = _run_json("absent.png", pdf)

    assert exit_code == 2
    reasons = [[gap["reason"] for gap in file["not_checked"]] for file in report["files"]]
    assert reasons == [["missing"], ["type_not_supported"]]
    # No draft was given, so the report does not speak of a draft read.
    assert report["draft"] is None
    assert report["notes"] == [NOT_A_CLEARANCE]


def test_a_path_given_twice_is_reported_once_with_its_scan(pdf: str, tmp_path: Path) -> None:
    other = tmp_path / "page.png"
    other.write_bytes(b"\x89PNG\r\n\x1a\n")

    exit_code, report = _run_json(pdf, pdf, "--scan", str(other), "--scan", pdf)

    assert exit_code == 2
    assert [file["path"] for file in report["files"]] == [pdf, str(other)]
    for file in report["files"]:
        assert [gap["reason"] for gap in file["not_checked"]] == [
            "type_not_supported",
            "printer_dots",
        ]


@pytest.mark.parametrize(
    ("copies", "ending"),
    [
        pytest.param(10, "line 10\n", id="all ten shown"),
        pytest.param(11, "line 10, and 1 more place not shown (11 in all)\n", id="one left out"),
    ],
)
def test_ten_places_are_shown_and_the_rest_counted(
    copies: int, ending: str, serve: Serve, tmp_path: Path
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("the night shift\n" * copies, encoding="utf-8")
    serve(json.dumps({"proposals": [{"category": "timing", "passages": ["night shift"]}]}))

    _, output = _run("--draft", str(draft), *MODEL)
    _, report = _run_json("--draft", str(draft), *MODEL)

    ten = ", ".join(f"line {line}" for line in range(1, 10))
    assert f'"night shift": {ten}, {ending}' in output
    passage = report["draft"]["findings"][0]["passages"][0]
    assert passage["total_places"] == copies
    assert passage["places"] == [{"line": line} for line in range(1, 11)]


def test_places_on_one_line_are_counted_and_passages_are_escaped(
    serve: Serve, tmp_path: Path
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text('A "\x1b[2J" and a "\x1b[2J" again.', encoding="utf-8")
    serve(json.dumps({"proposals": [{"category": "timing", "passages": ['"\x1b[2J"']}]}))

    _, output = _run("--draft", str(draft), *MODEL)

    assert r'"\"\x1b[2J\"": line 1 (2 places)' in output
    assert "\x1b" not in output


def test_a_draft_from_windows_reaches_the_model_with_plain_line_ends(
    serve: Serve, sent: list[str], tmp_path: Path
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_bytes(b"\xef\xbb\xbfOne leak.\r\n\r\nTwo leaks.\r\n")
    serve(NOTHING)

    exit_code, _ = _run("--draft", str(draft), *MODEL)

    (part,) = sent
    assert exit_code == 0
    assert "One leak.\n\nTwo leaks." in part
    assert "\ufeff" not in part


def test_a_draft_that_is_not_utf8_is_not_sent_and_its_bytes_are_not_quoted(
    serve: Serve, sent: list[str], tmp_path: Path
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_bytes(SENTINEL.encode() + b"\xe9")
    serve(FOUND_TEAM)

    exit_code, output = _run("--draft", str(draft), *MODEL)

    assert exit_code == 2
    assert "it is not UTF-8 text" in output
    assert SENTINEL not in output
    assert "0xe9" not in output
    assert sent == []


def test_a_run_creates_no_file_and_changes_no_input(
    serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "draft.md").write_bytes(b"The four-person compliance team.\r\n")
    (tmp_path / "memo.pdf").write_bytes(b"%PDF-1.7\n")
    (tmp_path / "scan.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.chdir(tmp_path)
    serve(FOUND_TEAM)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*")}

    exit_code, _ = _run("memo.pdf", "--scan", "scan.png", "--draft", "draft.md", *MODEL)

    assert exit_code == 3
    assert {path: path.read_bytes() for path in tmp_path.rglob("*")} == before


@pytest.mark.parametrize("error", [RuntimeError, OSError, SystemError])
def test_an_unexpected_error_exits_2_and_prints_only_its_type(
    error: type[Exception], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise error(SENTINEL)

    monkeypatch.setattr(ollama, "read_draft", fail)

    result = runner.invoke(app, ["--draft", DRAFT, *MODEL], prog_name="exposure-check")

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == (
        f"exposure-check stopped on an unexpected error ({error.__name__})."
        " Count everything as not checked.\n"
    )


def test_ctrl_c_exits_130(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(*_: object, **__: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(ollama, "read_draft", interrupt)

    exit_code, _ = _run("--draft", DRAFT, *MODEL)

    assert exit_code == 130


@pytest.mark.parametrize(
    ("args", "message"),
    [
        pytest.param(("absent.pdf",), "The report could not be written.", id="a report"),
        pytest.param(("--help",), "", id="the help"),
    ],
)
def test_a_closed_pipe_exits_2(args: tuple[str, ...], message: str) -> None:
    # A real process, because the exit code also depends on what Python does
    # with its output streams as it shuts down.
    read_end, write_end = os.pipe()
    os.close(read_end)
    command = Path(sys.executable).with_name("exposure-check")
    try:
        result = subprocess.run(  # noqa: S603 # our own command, with arguments written above
            [command, *args],
            stdout=write_end,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=False,
        )
    finally:
        os.close(write_end)

    assert result.returncode == 2
    assert result.stderr.startswith(message)
    assert "Traceback" not in result.stderr
    assert "Exception ignored" not in result.stderr


def test_characters_the_terminal_cannot_show_do_not_stop_the_report() -> None:
    ascii_runner = CliRunner(charset="ascii")

    result = ascii_runner.invoke(app, ["Café.pdf"], prog_name="exposure-check")

    assert result.exit_code == 2
    assert result.stdout.startswith("Caf\\xe9.pdf\n")
