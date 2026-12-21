"""Find suppression comments that do not name their rules and give a reason.

ruff and pyright check that a suppression names its rule, but not that it says
why. This reads comments with `tokenize`, so text inside strings is never
mistaken for a comment.
"""

import io
import re
import tokenize
from dataclasses import dataclass

# Any comment that mentions either tool is a suppression or a mode switch.
_MENTIONS_A_SUPPRESSION = re.compile(r"pyright:|noqa", re.IGNORECASE)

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
    """Return each comment in `source` that mentions pyright or noqa in any other form."""
    return [
        BadSuppression(line=token.start[0], comment=token.string)
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
        and _MENTIONS_A_SUPPRESSION.search(token.string)
        and not _NAMED_WITH_REASON.match(token.string)
    ]
