"""Find suppression comments that do not name their rules and give a reason.

ruff and pyright check that a suppression names its rule, but not that it says
why. This reads comments with `tokenize`, so text inside strings is never
mistaken for a comment.
"""

import io
import re
import tokenize
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

# A comment that mentions any of these switches a check off or changes how it
# runs: pyright modes and ignores, ruff's suppressions and its file and range
# directives, and the formatter's and import sorter's skips.
_MENTIONS_A_SUPPRESSION = re.compile(r"pyright:|noqa|ruff:|fmt:|isort:", re.IGNORECASE)

# The two forms allowed: rules named in full, then a second comment with the reason.
_NAMED_WITH_REASON = re.compile(
    r"#\s*(?:pyright: ignore\[[A-Za-z]+(?:, *[A-Za-z]+)*\]|noqa: [A-Z]+[0-9]+(?:, *[A-Z]+[0-9]+)*)"
    r"\s+#\s*\S"
)


@dataclass(frozen=True)
class BadSuppression:
    line: int
    comment: str


def find_bad_suppressions(source: str) -> list[BadSuppression]:
    """Return each comment in `source` that mentions a suppression in any other form.

    Raises `tokenize.TokenError` or `SyntaxError` if `source` cannot be tokenised.
    """
    return [
        BadSuppression(line=token.start[0], comment=token.string)
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
        and _MENTIONS_A_SUPPRESSION.search(token.string)
        and not _NAMED_WITH_REASON.match(token.string)
    ]


def suppression_problems(root: Path, paths: Iterable[Path]) -> list[str]:
    """Return one line per bad suppression, or per file that could not be read."""
    problems: list[str] = []
    for path in paths:
        name = path.relative_to(root)
        try:
            # tokenize.open honours a file's coding cookie, as Python does.
            with tokenize.open(path) as file:
                found = find_bad_suppressions(file.read())
        except (SyntaxError, tokenize.TokenError, UnicodeDecodeError) as error:
            # A file that cannot be read cannot pass. The error's own message
            # may quote the file, so only its type is shown.
            problems.append(f"{name}: could not be read ({type(error).__name__})")
            continue
        problems.extend(f"{name}:{bad.line}: {bad.comment}" for bad in found)
    return problems
