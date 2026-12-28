import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, BinaryIO, Protocol

import click
import httpx
import pytest
from office_files import DOCUMENT, OPEN_XML, Entry, word, zip_file
from typer.testing import CliRunner
from word_files import paragraph, run

from exposure_check.adapters import ollama, supervisor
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
from exposure_check.core.file_read import (
    FileRead,
    Inspection,
    MetadataKind,
    Observation,
    ReadGap,
    text_value,
)
from exposure_check.core.file_type import FileType
from exposure_check.core.report import ReadFailure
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
FAKE_WORKER = str(Path(__file__).parent / "adapters" / "fake_worker.py")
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
    assert "the metadata of JPEG, PNG, TIFF and WebP" in output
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
            "sent": True,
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
    assert report["draft"] == {
        "path": DRAFT,
        "sent": False,
        "not_checked": [{"reason": reason, "message": refusal_text(reason)}],
    }


@pytest.mark.parametrize("reason", NotCheckedReason)
def test_a_part_that_was_not_checked_is_named_and_exits_2(
    reason: NotCheckedReason, outcome: Callable[[DraftRead | DraftRefused], None]
) -> None:
    part = ChunkNotChecked(chunk=1, reason=reason)
    outcome(DraftRead(chunk_count=3, findings=(), model_errors=(), not_checked=(part,)))

    exit_code, output = _run("--draft", DRAFT, *MODEL)
    _, report = _run_json("--draft", DRAFT, *MODEL)

    message = part_not_checked_text(reason)
    assert exit_code == 2
    assert f"part 2 of 3 of the draft: {message}\n" in output
    assert report["draft"]["not_checked"] == [{"part": 2, "reason": reason, "message": message}]
    # The other two parts were checked, so "nothing found" is a result here.
    assert report["draft"]["findings"] == []


def test_a_draft_with_no_part_checked_does_not_say_nothing_was_flagged(serve: Serve) -> None:
    serve(SENTINEL)

    exit_code, output = _run("--draft", DRAFT, *MODEL)
    _, report = _run_json("--draft", DRAFT, *MODEL)

    assert exit_code == 2
    assert "findings" not in report["draft"]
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


# Written out, not taken from the code, so a change of meaning is seen here.
READ_FAILURES = {
    ReadFailure.TIMED_OUT: "reading it took more than 60 seconds, so it was stopped.",
    ReadFailure.OUT_OF_MEMORY: "reading it ran out of memory, so it was stopped.",
    ReadFailure.DISK_FAILED: "the disk or drive it is on gave an error while it was being read.",
    ReadFailure.CRASHED: "the separate process reading it stopped unexpectedly.",
    ReadFailure.UNUSABLE_RESULT: "the separate process reading it gave a result"
    " that could not be used.",
    ReadFailure.NOT_STARTED: "the separate process that reads it could not be started.",
}


@pytest.mark.parametrize("failure", ReadFailure)
def test_a_file_that_was_not_read_says_why_and_a_scan_still_lists_its_dots(
    failure: ReadFailure, pdf: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: BinaryIO) -> ReadFailure:
        return failure

    monkeypatch.setattr(supervisor, "read_file", fail)

    exit_code, output = _run("--scan", pdf)
    _, report = _run_json("--scan", pdf)

    assert exit_code == 2
    # No type after the name: the worker that failed is what tells it.
    assert output.startswith(
        f"{pdf}\n"
        f"  Not checked: {READ_FAILURES[failure]}\n"
        "  Not checked: this version cannot look for printer tracking dots yet.\n"
    )
    (file,) = report["files"]
    assert file["type"] is None
    assert file["not_checked"][0] == {"reason": failure, "message": READ_FAILURES[failure]}


@pytest.mark.parametrize(
    ("example", "expected"),
    [("examples/photo.jpg", 1), ("examples/memo.xlsx", 3), ("examples/minutes.docx", 3)],
)
def test_an_example_file_gives_what_its_readme_shows(
    example: str, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(EXAMPLES.parent)
    readme = (EXAMPLES / "README.md").read_text(encoding="utf-8")

    exit_code, output = _run(example)

    assert exit_code == expected
    assert f"```text\n{output}```\n" in readme


# An image of one pixel, with no more than a PNG must have.
PLAIN_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108000000003a7e9b55"
    "0000000a49444154789c636000000002000148afa4710000000049454e44ae426082"
)


@pytest.mark.parametrize(
    ("name", "raw", "file_type"),
    [
        ("plain.png", PLAIN_PNG, "PNG image"),
        ("memo.docx", word(paragraph(run("The bridge is old."))).build(), "Word file"),
    ],
)
def test_a_file_with_nothing_to_report_exits_0_and_is_no_clearance(
    name: str, raw: bytes, file_type: str, tmp_path: Path
) -> None:
    path = tmp_path / name
    path.write_bytes(raw)

    exit_code, output = _run(str(path))

    assert exit_code == 0
    assert output == (
        f"{path} ({file_type})\n  Nothing was found in what was checked.\n\n{NOT_A_CLEARANCE}\n"
    )


def _word_file_with_a_workbook_in_it() -> bytes:
    package = word(paragraph(run("The bridge is old.")))
    package.defaults["xlsx"] = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return package.add(
        "word/embeddings/Microsoft_Excel_Worksheet.xlsx",
        b"An invented workbook",
        by=f"{OPEN_XML}package",
        source=DOCUMENT,
    ).build()


@pytest.mark.parametrize(
    ("name", "raw", "expected"),
    [
        pytest.param(
            "notes.zip",
            zip_file(Entry("notes.txt", b"Ask Mabel")),
            "(ZIP-based file)\n  Not checked: this version cannot check files of this type yet.\n",
            id="any other ZIP",
        ),
        pytest.param(
            "memo.docx",
            b"PK\3\4" + b"\0" * 40,
            "(ZIP-based file)\n"
            "  Not checked: it is damaged or ends early,"
            " so some of its metadata could not be read.\n",
            id="a damaged ZIP",
        ),
        pytest.param(
            "memo.docx",
            bytes.fromhex("d0cf11e0a1b11ae1"),
            "(Office file with a password, or in the older format (.doc, .xls, .ppt))\n"
            "  Not checked: this version cannot check files of this type yet.\n",
            id="a password",
        ),
        pytest.param(
            "memo.docx",
            _word_file_with_a_workbook_in_it(),
            "(Word file)\n"
            "  Nothing was found in what was checked.\n"
            "  Not checked: it holds other files, such as documents or fonts, which were not"
            " opened.\n",
            id="a Word file with a workbook in it",
        ),
    ],
)
def test_an_office_file_that_was_not_fully_read_exits_2(
    name: str, raw: bytes, expected: str, tmp_path: Path
) -> None:
    path = tmp_path / name
    path.write_bytes(raw)

    exit_code, output = _run(str(path))

    assert exit_code == 2
    assert output == f"{path} {expected}\n{NOT_A_CLEARANCE}\n"


@pytest.fixture
def inspected(monkeypatch: pytest.MonkeyPatch) -> Callable[[Inspection], None]:
    """Make the worker return a given inspection of a JPEG."""

    def install(inspection: Inspection) -> None:
        def read_file(_: BinaryIO) -> FileRead:
            return FileRead(FileType.JPEG, inspection)

        monkeypatch.setattr(supervisor, "read_file", read_file)

    return install


# Written out, not taken from the code, so a change of meaning is seen here.
READ_GAPS = {
    ReadGap.DAMAGED: "it is damaged or ends early, so some of its metadata could not be read.",
    ReadGap.MAKER_NOTES: "it has notes in the camera maker's own format,"
    " which this version cannot read.",
    ReadGap.PHOTOSHOP_DATA: "it has IPTC or other Photoshop data, which this version cannot read.",
    ReadGap.COLOUR_PROFILE: "it has a colour profile, which can name a device."
    " This version cannot read it.",
    ReadGap.SPLIT_XMP: "it has XMP metadata split over several parts,"
    " which this version cannot read.",
    ReadGap.REFUSED_XMP: "its XMP metadata has a document type, which can hide text,"
    " so it was not read.",
    ReadGap.CONTENT_CREDENTIALS: "it has C2PA content credentials, or a link to them,"
    " which this version cannot read yet.",
    ReadGap.TOO_LARGE_PART: "a part of it is larger than this version reads.",
    ReadGap.TOO_MANY_PICTURES: "it holds more pictures than this version reads,"
    " so the rest were not read.",
    ReadGap.TOO_MUCH_METADATA: "it has more metadata than this version reads,"
    " so some of it is missing here.",
    ReadGap.UNUSED_DATA: "its EXIF holds data that no field points to,"
    " which this version cannot read.",
    ReadGap.DATA_AFTER_END: "it has data after the end of the image,"
    " which this version cannot read.",
    ReadGap.UNLISTED_DATA: "it has data that belongs to none of its parts, which this version"
    " cannot read.",
    ReadGap.PARTS_DISAGREE: "its list of parts does not agree with the parts themselves, so"
    " another program may show something else.",
    ReadGap.REPEATED_PART: "two of its parts have one name, and programs differ in which one"
    " they show.",
    ReadGap.ENCRYPTED_PART: "a part of it is encrypted, so it could not be read.",
    ReadGap.UNKNOWN_COMPRESSION: "a part of it is compressed in a way that Office does not use,"
    " so it was not read.",
    ReadGap.TOO_MANY_PARTS: "it has more parts than this version reads, so the rest were not read.",
    ReadGap.REFUSED_XML: "a part of it has a document type, which can hide text, so it was not"
    " read.",
    ReadGap.MISSING_PART: "it refers to a part that is not in the file.",
    ReadGap.UNREACHED_PART: "it has a part that nothing in the document leads to, such as a page"
    " left over from an earlier version.",
    ReadGap.BINARY_WORKBOOK: "its sheets are in Excel's binary form, which this version cannot"
    " read.",
    ReadGap.HIDDEN_PAGES: "it has hidden sheets or slides. Unhide them to see what they show.",
    ReadGap.SPEAKER_NOTES: "it has pages for speaker notes, which this version does not read.",
    ReadGap.MEDIA: "it holds pictures, sound or video, whose own metadata this version does not"
    " read inside Office files.",
    ReadGap.EMBEDDED_FILES: "it holds other files, such as documents or fonts, which were not"
    " opened.",
    ReadGap.MACROS: "it has macros or controls, which this version cannot read.",
    ReadGap.CUSTOM_XML: "it has custom XML, which programs add and no page shows. It was not read.",
    ReadGap.ADD_IN_DATA: "it has data from add-ins or changes to the menus, which this version"
    " cannot read.",
    ReadGap.COPIED_DATA: "it keeps a copy of the data behind a pivot table or a filter, which"
    " can hold rows that no sheet shows. It was not read.",
    ReadGap.DATA_CONNECTIONS: "it has a connection to data in another place, or a copy of that"
    " data, which this version cannot read.",
    ReadGap.SHARED_HISTORY: "it has a history of who edited it, or tasks given to people, which"
    " this version cannot read.",
    ReadGap.PRINTER_SETTINGS: "it has printer settings, which can name a printer. This version"
    " cannot read them.",
    ReadGap.SIGNATURES: "it has a digital signature, which can name who signed. It was not read.",
    ReadGap.SENSITIVITY_LABELS: "it has sensitivity labels, which can point to an organisation."
    " They were not read.",
}


@pytest.mark.parametrize("gap", ReadGap)
def test_a_part_of_a_file_that_was_not_read_is_named_and_keeps_the_findings(
    gap: ReadGap, inspected: Callable[[Inspection], None], pdf: str
) -> None:
    owner = Observation(MetadataKind.EXIF, "CameraOwnerName", text_value(SENTINEL))

    inspected(Inspection((), (gap,)))
    exit_code, output = _run(pdf)
    _, report = _run_json(pdf)
    inspected(Inspection((owner,), (gap,)))
    with_a_finding, found = _run(pdf)

    # Damage can hide the one thing there was to find.
    is_damaged = gap is ReadGap.DAMAGED
    assert exit_code == 2
    assert f"  Not checked: {READ_GAPS[gap]}\n" in output
    assert ("Nothing was found" in output) is not is_damaged
    assert ("findings" in report["files"][0]) is not is_damaged
    assert report["files"][0]["not_checked"] == [{"reason": gap, "message": READ_GAPS[gap]}]
    assert with_a_finding == 3
    assert SENTINEL in found
    assert "Nothing was found" not in found


def test_a_field_we_do_not_know_is_named_without_its_value_and_exits_2(
    inspected: Callable[[Inspection], None], pdf: str
) -> None:
    fields = [
        Observation(MetadataKind.EXIF, "0xc4a5", text_value(SENTINEL)),
        Observation(MetadataKind.XMP, "{http://example.org/q/}Tag", text_value(SENTINEL)),
    ]
    inspected(Inspection(tuple(fields), ()))

    exit_code, output = _run(pdf)
    _, report = _run_json(pdf)

    assert exit_code == 2
    assert (
        "  Nothing was found in what was checked.\n"
        "  Not checked: 2 metadata fields this version does not know,"
        " or whose value it did not expect:"
        " EXIF 0xc4a5, XMP {http://example.org/q/}Tag.\n"
    ) in output
    assert SENTINEL not in output
    assert report["files"][0]["not_checked"] == [
        {
            "reason": "unknown_fields",
            "message": "2 metadata fields this version does not know,"
            " or whose value it did not expect.",
            "total_fields": 2,
            "fields": [
                {"kind": "exif", "field": "0xc4a5"},
                {"kind": "xmp", "field": "{http://example.org/q/}Tag"},
            ],
        }
    ]


@pytest.mark.usefixtures("time_limit")
def test_hostile_files_are_each_not_checked_and_the_next_file_is_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    cases = {
        "raise": "crashed",
        "abort": "crashed",
        "exit with no result": "unusable_result",
        "hang": "timed_out",
        "print": "type_not_supported",
    }
    paths = [tmp_path / f"{number}.pdf" for number in range(len(cases))]
    for path, behaviour in zip(paths, cases, strict=True):
        path.write_text(behaviour, encoding="utf-8")
    # Only the one that hangs gets a short time, in the order the files are given.
    timeouts = iter([0.5 if behaviour == "hang" else 25 for behaviour in cases])
    real = supervisor.read_file

    def read_file(file: BinaryIO) -> FileRead | ReadFailure:
        command = (sys.executable, "-I", "-B", FAKE_WORKER)
        return real(file, command=command, timeout=next(timeouts))

    monkeypatch.setattr(supervisor, "read_file", read_file)

    result = runner.invoke(app, [*map(str, paths), "--json"], prog_name="exposure-check")

    files = json.loads(result.stdout)["files"]
    assert result.exit_code == 2
    assert [file["not_checked"][0]["reason"] for file in files] == list(cases.values())
    assert result.stderr == ""
    assert SENTINEL not in result.output
    # What a worker itself prints would go past the runner, to the real streams.
    assert capfd.readouterr() == ("", "")


def test_a_module_in_the_current_folder_is_not_run(
    pdf: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "json.py").write_text("raise SystemExit", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    _, output = _run(pdf)

    assert output.startswith(f"{pdf} (PDF)\n")


# The command with the fake worker, whose own arguments come last, after a "|".
WITH_FAKE_WORKER = """
import functools, signal, sys
from exposure_check.adapters import supervisor
from exposure_check.cli import app
# A test run in the background can inherit an ignored Ctrl-C.
signal.signal(signal.SIGINT, signal.default_int_handler)
command = (sys.executable, "-I", "-B", *sys.argv.pop().split("|"))
supervisor.read_file = functools.partial(supervisor.read_file, command=command)
app()
"""


@pytest.mark.usefixtures("time_limit")
def test_ctrl_c_while_a_worker_hangs_exits_130_and_leaves_no_process(tmp_path: Path) -> None:
    file = tmp_path / "memo.pdf"
    file.write_text("hang, with a child, and say so", encoding="utf-8")
    alive = tmp_path / "alive"
    os.mkfifo(alive)

    with subprocess.Popen(  # noqa: S603 # our own script, with arguments written in this file
        [sys.executable, "-c", WITH_FAKE_WORKER, str(file), f"{FAKE_WORKER}|{alive}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as command:
        try:
            # Opens once the worker has it open too, and ends once every process that
            # holds it, the worker and its child, is gone.
            with alive.open("rb") as pipe:
                started = pipe.read(1)
                command.send_signal(signal.SIGINT)
                rest = pipe.read()
            output, errors = command.communicate()
        finally:
            command.kill()

    assert started + rest == b"started"
    assert command.returncode == 130
    assert output == ""
    assert "Traceback" not in errors


def test_a_path_given_twice_is_reported_once_with_its_scan(pdf: str, tmp_path: Path) -> None:
    other = tmp_path / "page.doc"
    other.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1"))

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
    (tmp_path / "scan.jpg").write_bytes((EXAMPLES / "photo.jpg").read_bytes())
    (tmp_path / "memo.xlsx").write_bytes((EXAMPLES / "memo.xlsx").read_bytes())
    monkeypatch.chdir(tmp_path)
    serve(FOUND_TEAM)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*")}

    exit_code, output = _run(
        "memo.pdf", "memo.xlsx", "--scan", "scan.jpg", "--draft", "draft.md", *MODEL
    )

    assert exit_code == 3
    # Once in the photo, and in the workbook too.
    assert output.count(SENTINEL) > 1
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


# The command with a draft read that finds nothing, so that a run that goes well
# exits 0 and only a broken output can make it 2.
STUBBED = """
from exposure_check.adapters import ollama
from exposure_check.cli import app
from exposure_check.core.draft_read import DraftRead
ollama.read_draft = lambda *_, **__: DraftRead(1, (), (), ())
app()
"""
REPORT = ("--draft", DRAFT, *MODEL)
FULL = pytest.mark.skipif(not Path("/dev/full").exists(), reason="there is no /dev/full")


def _run_with_output(redirect: str, args: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    """Run the command in a real process, with its output redirected by a shell.

    A real process, because the exit code also depends on what Python does with
    its output streams as it shuts down. Its input, descriptor 0, is the writing
    end of a pipe nobody reads: `>&0` sends output there. Descriptor 0 because
    some shells, such as dash, take only one digit in a redirect.
    """
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        return subprocess.run(  # noqa: S603 # our own script, with arguments written in this file
            [
                "/bin/sh",
                "-c",
                f'exec "$@" {redirect}',
                "sh",
                sys.executable,
                "-c",
                STUBBED,
                *args,
            ],
            stdin=write_end,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    finally:
        os.close(write_end)


def test_a_report_that_is_written_exits_0() -> None:
    # Without this, the cases below could exit 2 for a reason of their own.
    assert _run_with_output("", REPORT).returncode == 0


NOT_WRITTEN = "The report could not be written. Count everything as not checked.\n"


@pytest.mark.parametrize(
    ("args", "redirect", "message"),
    [
        pytest.param(REPORT, ">&0", NOT_WRITTEN, id="report, closed pipe"),
        pytest.param(REPORT, ">&-", NOT_WRITTEN, id="report, stdout closed"),
        pytest.param(REPORT, ">/dev/full", NOT_WRITTEN, id="report, stdout full", marks=FULL),
        pytest.param(REPORT, ">&0 2>&0", "", id="report, both on a closed pipe"),
        pytest.param(("--help",), ">&0", "", id="help, closed pipe"),
        pytest.param(
            ("--help",),
            ">/dev/full",
            "exposure-check stopped on an unexpected error (OSError)."
            " Count everything as not checked.\n",
            id="help, stdout full",
            marks=FULL,
        ),
        pytest.param(("--bad",), "2>&0", "", id="usage error, closed pipe"),
        pytest.param(("--bad",), "2>&-", "", id="usage error, stderr closed"),
        pytest.param(("--bad",), "2>/dev/full", "", id="usage error, stderr full", marks=FULL),
    ],
)
def test_output_that_cannot_be_written_exits_2(
    args: tuple[str, ...], redirect: str, message: str
) -> None:
    result = _run_with_output(redirect, args)

    assert result.returncode == 2
    # The whole of it: no traceback, and no "Exception ignored" as Python exits.
    assert result.stderr == message


@pytest.mark.parametrize(
    ("option", "values"),
    [
        pytest.param("--draft", (DRAFT, "other.md"), id="two drafts"),
        pytest.param("--draft", (DRAFT, DRAFT), id="the same draft twice"),
        pytest.param("--model", ("invented:1b", "invented:2b"), id="two models"),
    ],
)
def test_a_repeated_draft_or_model_is_a_usage_error_and_nothing_is_sent(
    option: str, values: tuple[str, str], serve: Serve, sent: list[str]
) -> None:
    serve(NOTHING)
    once = MODEL if option == "--draft" else ("--draft", DRAFT)
    twice = [part for value in values for part in (option, value)]

    result = runner.invoke(app, [*once, *twice], prog_name="exposure-check")

    assert result.exit_code == 2
    assert result.stdout == ""
    assert f"{option} was given more than once" in result.stderr
    assert sent == []


@pytest.mark.parametrize("args", [("",), ("--scan", ""), ("--draft", "", *MODEL)], ids=repr)
def test_an_empty_path_is_a_usage_error(args: tuple[str, ...]) -> None:
    result = runner.invoke(app, args, prog_name="exposure-check")

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "the path is empty" in result.stderr


def test_a_folder_given_as_the_draft_asks_for_the_file(tmp_path: Path) -> None:
    exit_code, output = _run("--draft", str(tmp_path), *MODEL)

    assert exit_code == 2
    assert "it is a folder. Give the file that holds the draft." in output


@pytest.mark.parametrize("args", [(), (*MODEL, "--no-draft-read")], ids=["no model", "turned off"])
def test_a_draft_that_no_model_will_read_is_not_opened(
    args: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[object] = []

    def record(path: object, *_: object) -> int:
        opened.append(path)
        raise PermissionError

    monkeypatch.setattr(os, "open", record)

    exit_code, _ = _run("--draft", DRAFT, *args)

    assert exit_code == 2
    assert opened == []


def test_the_report_ends_with_both_standing_sentences_word_for_word() -> None:
    _, output = _run("--draft", DRAFT, "--no-draft-read")

    # Written out, not taken from the code, so a change of meaning is seen here.
    assert output.endswith(
        "\nThe draft read is advisory: the model misses some details and flags others wrongly.\n"
        "A run with no findings is not a clearance:"
        " these files and this text may still expose a source.\n"
    )


def test_characters_the_terminal_cannot_show_do_not_stop_the_report() -> None:
    ascii_runner = CliRunner(charset="ascii")

    result = ascii_runner.invoke(app, ["Café.pdf"], prog_name="exposure-check")

    assert result.exit_code == 2
    assert result.stdout.startswith("Caf\\xe9.pdf\n")
