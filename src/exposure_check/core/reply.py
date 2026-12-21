"""The shape of the model's reply: the JSON schema we ask for, and the strict parser.

The model is asked for `{"proposals": [{"category": "...", "passages": ["...", ...]}, ...]}`.
The schema goes to the model server, which constrains the reply to it. The
parser does not trust that: it checks the shape again, and any other shape
fails loudly with a message that names the place in the reply, never a value.

The parser checks shape, not counts or lengths. `check_proposals` applies the
caps, so a reply past `MAX_PROPOSALS` still reaches it and is counted rather
than rejected whole.
"""

import json
from enum import StrEnum
from typing import Final, cast

from exposure_check.core.draft import (
    MAX_PASSAGE_LENGTH,
    MAX_PASSAGES_PER_PROPOSAL,
    MAX_PROPOSALS,
    CategoryKey,
    Proposal,
)

_PROPOSALS: Final = "proposals"
_CATEGORY: Final = "category"
_PASSAGES: Final = "passages"


def reply_schema() -> dict[str, object]:
    """The JSON schema for one reply, built from our categories and caps.

    A new dict each call, so no caller can change another's copy.
    """
    passage = {"type": "string", "minLength": 1, "maxLength": MAX_PASSAGE_LENGTH}
    proposal = {
        "type": "object",
        "properties": {
            _CATEGORY: {"type": "string", "enum": [key.value for key in CategoryKey]},
            _PASSAGES: {
                "type": "array",
                "items": passage,
                "minItems": 1,
                "maxItems": MAX_PASSAGES_PER_PROPOSAL,
            },
        },
        "required": [_CATEGORY, _PASSAGES],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            _PROPOSALS: {"type": "array", "items": proposal, "maxItems": MAX_PROPOSALS},
        },
        "required": [_PROPOSALS],
        "additionalProperties": False,
    }


class Problem(StrEnum):
    """What can be wrong with a reply's shape. Each is fixed text, with no value from it."""

    NOT_JSON = "is not valid JSON"
    DUPLICATE_KEY = "has a key more than once"
    NOT_AN_OBJECT = "must be a JSON object"
    UNKNOWN_KEY = "has a key the format does not allow"
    MISSING = "is missing"
    NOT_A_LIST = "must be a list"
    NOT_A_STRING = "must be a string"
    NOT_A_LIST_OF_STRINGS = "must be a list of strings"


class ReplyFormatError(ValueError):
    """The reply does not have the shape of the schema.

    The message names the place in the reply and the problem, never a value.
    """

    def __init__(self, where: str, problem: Problem, *, key: str | None = None) -> None:
        self.where = where
        self.problem = problem
        self.key = key
        place = where if key is None else f"{where} `{key}`"
        super().__init__(f"{place} {problem}.")


# Where in the reply a problem is, for the top level.
_REPLY: Final = "The reply"


def parse_reply(text: str) -> tuple[Proposal, ...]:
    """Parse one reply. Raises `ReplyFormatError` on any other shape."""
    try:
        data: object = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except json.JSONDecodeError:
        # The decoder's message quotes the text around the error.
        raise ReplyFormatError(_REPLY, Problem.NOT_JSON) from None
    except _DuplicateKeyError:
        raise ReplyFormatError(_REPLY, Problem.DUPLICATE_KEY) from None
    fields = _object(data, _REPLY, allowed={_PROPOSALS})
    items = _required(fields, _PROPOSALS, _REPLY)
    if not isinstance(items, list):
        raise ReplyFormatError(_REPLY, Problem.NOT_A_LIST, key=_PROPOSALS)
    return tuple(_proposal(item, index) for index, item in enumerate(cast(list[object], items)))


class _DuplicateKeyError(Exception):
    pass


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    # json.loads keeps the last of two equal keys, so a reply could show one
    # category to a reader of the raw text and another to us.
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise _DuplicateKeyError
    return fields


def _proposal(item: object, index: int) -> Proposal:
    where = f"Proposal {index}"
    fields = _object(item, where, allowed={_CATEGORY, _PASSAGES})
    category = _required(fields, _CATEGORY, where)
    if not isinstance(category, str):
        raise ReplyFormatError(where, Problem.NOT_A_STRING, key=_CATEGORY)
    passages = _required(fields, _PASSAGES, where)
    return Proposal(category=category, passages=_strings(passages, where, key=_PASSAGES))


def _object(value: object, where: str, *, allowed: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ReplyFormatError(where, Problem.NOT_AN_OBJECT)
    # A JSON object's keys are always strings.
    fields = cast(dict[str, object], value)
    if not fields.keys() <= allowed:
        raise ReplyFormatError(where, Problem.UNKNOWN_KEY)
    return fields


def _required(fields: dict[str, object], name: str, where: str) -> object:
    if name not in fields:
        raise ReplyFormatError(where, Problem.MISSING, key=name)
    return fields[name]


def _strings(value: object, where: str, *, key: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ReplyFormatError(where, Problem.NOT_A_LIST_OF_STRINGS, key=key)
    strings: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str):
            raise ReplyFormatError(where, Problem.NOT_A_LIST_OF_STRINGS, key=key)
        strings.append(item)
    return tuple(strings)
