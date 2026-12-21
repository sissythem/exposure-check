from pathlib import Path

import pytest

from exposure_check_dev.suppressions import (
    BadSuppression,
    find_bad_suppressions,
    suppression_problems,
)


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("# pyright: basic\n", id="file-level pyright mode"),
        pytest.param("# pyright: strict\n", id="file-level pyright strict"),
        pytest.param("# pyright: reportUnknownVariableType=false\n", id="rule off by comment"),
        pytest.param("# ruff: noqa\n", id="file-level ruff noqa"),
        pytest.param("import os  # noqa\n", id="bare noqa"),
        pytest.param("x: int = f()  # pyright: ignore\n", id="bare pyright ignore"),
        pytest.param("import os  # noqa: F401\n", id="noqa with no reason"),
        pytest.param(
            "x: int = f()  # pyright: ignore[reportUnknownVariableType]\n",
            id="pyright ignore with no reason",
        ),
        pytest.param("import os  # NOQA: F401 because\n", id="reason without its own comment"),
        pytest.param("# ruff: disable[T201]\n", id="ruff range directive"),
        pytest.param("# ruff: enable[T201]\n", id="ruff range directive end"),
        pytest.param("# fmt: off\n", id="formatter off"),
        pytest.param("x = [1,2]  # fmt: skip\n", id="formatter skip"),
        pytest.param("# isort: skip_file\n", id="import sorter skip"),
    ],
)
def test_a_suppression_without_named_rules_and_a_reason_is_found(source: str) -> None:
    assert [bad.line for bad in find_bad_suppressions(source)] == [1]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            "x: int = f()  # pyright: ignore[reportUnknownVariableType]  # untyped library\n",
            id="pyright ignore with rule and reason",
        ),
        pytest.param(
            "import os  # noqa: F401, E501  # re-exported for callers\n",
            id="noqa with codes and reason",
        ),
        pytest.param('text = "# pyright: basic"\n', id="inside a string"),
        pytest.param("# an ordinary comment\n", id="ordinary comment"),
    ],
)
def test_a_named_suppression_with_a_reason_or_no_suppression_passes(source: str) -> None:
    assert find_bad_suppressions(source) == []


def test_a_finding_names_its_line_and_comment() -> None:
    source = "import os\n\nimport sys  # noqa: F401\n"

    assert find_bad_suppressions(source) == [BadSuppression(line=3, comment="# noqa: F401")]


@pytest.mark.parametrize(
    ("content", "error"),
    [
        pytest.param(b'text = """never closed\n', "TokenError", id="unterminated string"),
        pytest.param(b"if True:\n    x = 1\n  y = 2\n", "IndentationError", id="bad indentation"),
        pytest.param(b"x = '\xff'\n", "SyntaxError", id="not UTF-8 and no coding cookie"),
    ],
)
def test_a_file_that_cannot_be_read_is_a_problem_named_by_error_type(
    tmp_path: Path, content: bytes, error: str
) -> None:
    path = tmp_path / "broken.py"
    path.write_bytes(content)

    assert suppression_problems(tmp_path, [path]) == [f"broken.py: could not be read ({error})"]


def test_a_file_is_read_in_the_encoding_its_coding_cookie_names(tmp_path: Path) -> None:
    path = tmp_path / "latin.py"
    path.write_bytes("# -*- coding: latin-1 -*-\nname = 'Zoë'  # noqa: E501\n".encode("latin-1"))

    assert suppression_problems(tmp_path, [path]) == ["latin.py:2: # noqa: E501"]
