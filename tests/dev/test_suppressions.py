import pytest

from exposure_check_dev.suppressions import BadSuppression, find_bad_suppressions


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
