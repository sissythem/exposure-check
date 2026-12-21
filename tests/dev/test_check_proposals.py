from pathlib import Path

import click
import pytest
from typer.testing import CliRunner

from exposure_check_dev.cli import app

runner = CliRunner(env={"COLUMNS": "100"})

EXAMPLES = Path(__file__).parents[2] / "examples"


def _run(draft: Path, proposals: Path) -> tuple[int, str, str]:
    result = runner.invoke(app, ["check-proposals", str(draft), str(proposals)], prog_name="dev")
    return result.exit_code, click.unstyle(result.stdout), click.unstyle(result.stderr)


def test_the_example_shows_kept_findings_and_model_errors() -> None:
    exit_code, output, _ = _run(EXAMPLES / "draft.md", EXAMPLES / "draft-proposals.json")

    assert exit_code == 0
    # Our description, not the model's words, and both places of a passage
    # that appears twice.
    assert "Proposal 2: Shows who could have seen a document" in output
    assert '"board meeting": line 9 (offset 476), line 10 (offset 571)' in output
    assert "Proposal 4: a passage does not appear in the draft exactly." in output
    assert "Proposal 5: its category is not in the table." in output
    # The unknown category and the invented passage are never shown.
    assert "seniority" not in output
    assert "the only woman" not in output


def test_a_draft_with_no_kept_findings_is_not_called_clear(tmp_path: Path) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("Nothing to see.", encoding="utf-8")
    proposals = tmp_path / "proposals.json"
    proposals.write_text('{"proposals": []}', encoding="utf-8")

    exit_code, output, _ = _run(draft, proposals)

    assert exit_code == 0
    assert "This does not mean the draft cannot expose a source." in output
    assert "safe" not in output.lower()


def test_proposals_past_the_cap_are_reported_as_not_checked(tmp_path: Path) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("the night shift", encoding="utf-8")
    one = '{"category": "timing", "passages": ["the night shift"]}'
    proposals = tmp_path / "proposals.json"
    proposals.write_text('{"proposals": [' + ", ".join([one] * 23) + "]}", encoding="utf-8")

    _, output, _ = _run(draft, proposals)

    assert "Not checked: 3 proposals past the cap of 20." in output


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param("{not json Wilhelmina", "The file is not valid JSON.", id="not JSON"),
        pytest.param('["Wilhelmina"]', "The file must be a JSON object.", id="not an object"),
        pytest.param(
            '{"Wilhelmina": 1}',
            "The file has a key the format does not allow.",
            id="unknown top key",
        ),
        pytest.param("{}", "The file `proposals` is missing.", id="missing proposals"),
        pytest.param(
            '{"proposals": "Wilhelmina"}',
            "The file `proposals` must be a list.",
            id="proposals not a list",
        ),
        pytest.param(
            '{"proposals": [{"category": "timing", "passages": [], "Wilhelmina": 1}]}',
            "Proposal 0 has a key the format does not allow.",
            id="unknown proposal key",
        ),
        pytest.param(
            '{"proposals": [{"passages": ["Wilhelmina"]}]}',
            "Proposal 0 `category` is missing.",
            id="missing category",
        ),
        pytest.param(
            '{"proposals": [{"category": "timing", "passages": ["Wilhelmina", 3]}]}',
            "Proposal 0 `passages` must be a list of strings.",
            id="passage not a string",
        ),
    ],
)
def test_a_malformed_proposals_file_fails_without_quoting_it(
    tmp_path: Path, content: str, message: str
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("A draft.", encoding="utf-8")
    proposals = tmp_path / "proposals.json"
    proposals.write_text(content, encoding="utf-8")

    exit_code, output, errors = _run(draft, proposals)

    assert exit_code == 2
    assert message in errors
    assert "Wilhelmina" not in output + errors
