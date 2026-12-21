"""Build the messages for one chunk from the prompt template.

The template is `prompts/draft_read.md` in the package; the adapter reads it,
because reading a file is I/O. Here it is filled in: our categories with our
descriptions, the caps, and the name of the tag that wraps the draft.

The draft goes in the user message inside `<draft>` tags, unchanged, because
passages must match it exactly. If the chunk itself contains something that
looks like a `draft` tag (a story about this tool, or text written to break
out of the tags), the tag becomes `draft-1`, then `draft-2`, until no tag in
the chunk can close it early.
"""

import re
from dataclasses import dataclass
from typing import Final

from exposure_check.core.draft import (
    CATEGORIES,
    MAX_PASSAGE_LENGTH,
    MAX_PASSAGES_PER_PROPOSAL,
    MAX_PROPOSALS,
)

# Each marker must appear in the template exactly once.
_CATEGORIES: Final = "{{categories}}"
_TAG: Final = "{{tag}}"
_MAX_PROPOSALS: Final = "{{max_proposals}}"
_MAX_PASSAGES: Final = "{{max_passages}}"
_MAX_PASSAGE_LENGTH: Final = "{{max_passage_length}}"

_BASE_TAG: Final = "draft"


class PromptTemplateError(ValueError):
    """The prompt template is missing a marker or has one twice. A bug in the package."""

    def __init__(self) -> None:
        super().__init__("The prompt template does not have each marker exactly once.")


@dataclass(frozen=True, slots=True)
class Messages:
    """The two messages sent for one chunk."""

    system: str
    user: str


def build_messages(template: str, chunk_text: str) -> Messages:
    """The system prompt and the user message that carries `chunk_text` in tags."""
    tag = _free_tag(chunk_text)
    values = {
        _CATEGORIES: _category_list(),
        _TAG: tag,
        _MAX_PROPOSALS: str(MAX_PROPOSALS),
        _MAX_PASSAGES: str(MAX_PASSAGES_PER_PROPOSAL),
        _MAX_PASSAGE_LENGTH: str(MAX_PASSAGE_LENGTH),
    }
    if any(template.count(marker) != 1 for marker in values):
        raise PromptTemplateError
    system = template
    for marker, value in values.items():
        system = system.replace(marker, value)
    return Messages(system=system, user=f"<{tag}>\n{chunk_text}\n</{tag}>")


def _category_list() -> str:
    return "\n".join(f"- `{category.key}`: {category.description}" for category in CATEGORIES)


def _free_tag(chunk_text: str) -> str:
    """The first of `draft`, `draft-1`, `draft-2`... that no tag in the chunk could match."""
    tag, number = _BASE_TAG, 0
    while _looks_like_tag(chunk_text, tag):
        number += 1
        tag = f"{_BASE_TAG}-{number}"
    return tag


def _looks_like_tag(text: str, tag: str) -> bool:
    # Loose on purpose: any case, spaces after `<` or `/`, and any ending, so
    # `</ DRAFT >` and `<draft-1` both count. A model reads tags loosely too.
    return re.search(rf"<\s*/?\s*{re.escape(tag)}", text, flags=re.IGNORECASE) is not None
