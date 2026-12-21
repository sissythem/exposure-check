import json
from typing import cast

import pytest

from exposure_check.core.draft import (
    MAX_PASSAGE_LENGTH,
    MAX_PASSAGES_PER_PROPOSAL,
    MAX_PROPOSALS,
    CategoryKey,
    Proposal,
)
from exposure_check.core.reply import ReplyFormatError, parse_reply, reply_schema


def _at(value: object, *keys: str) -> object:
    for key in keys:
        assert isinstance(value, dict)
        value = cast(dict[str, object], value)[key]
    return value


def test_the_schema_allows_only_our_categories_within_the_caps() -> None:
    schema = reply_schema()

    proposal = _at(schema, "properties", "proposals", "items")
    passages = _at(proposal, "properties", "passages")
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["proposals"]
    assert _at(schema, "properties", "proposals", "maxItems") == MAX_PROPOSALS
    assert _at(proposal, "additionalProperties") is False
    assert _at(proposal, "required") == ["category", "passages"]
    assert _at(proposal, "properties", "category", "enum") == [key.value for key in CategoryKey]
    assert _at(passages, "maxItems") == MAX_PASSAGES_PER_PROPOSAL
    assert _at(passages, "items", "maxLength") == MAX_PASSAGE_LENGTH


def test_a_reply_in_the_schema_parses_into_proposals() -> None:
    reply = '{"proposals": [{"category": "timing", "passages": ["14 March", "night shift"]}]}'

    assert parse_reply(reply) == (
        Proposal(category="timing", passages=("14 March", "night shift")),
    )


def test_the_parser_checks_shape_not_caps() -> None:
    # check_proposals counts proposals past the cap, so the parser must let them through.
    one: dict[str, object] = {"category": "not ours", "passages": []}
    reply = json.dumps({"proposals": [one] * (MAX_PROPOSALS + 5)})

    assert len(parse_reply(reply)) == MAX_PROPOSALS + 5


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        pytest.param("{not json Wilhelmina", "The reply is not valid JSON.", id="not JSON"),
        pytest.param('["Wilhelmina"]', "The reply must be a JSON object.", id="not an object"),
        pytest.param("[" * 200_000, "The reply is not valid JSON.", id="nesting past the limit"),
        pytest.param("1" * 5000, "The reply is not valid JSON.", id="a number past the limit"),
        pytest.param(
            '{"proposals": [{"category": "timing", "category": "place", "passages": []}]}',
            "The reply has a key more than once.",
            id="duplicate key in a proposal",
        ),
        pytest.param(
            '{"Wilhelmina": 1}', "The reply has a key the format does not allow.", id="unknown key"
        ),
        pytest.param(
            '{"proposals": [], "proposals": [{"category": "Wilhelmina"}]}',
            "The reply has a key more than once.",
            id="duplicate key",
        ),
        pytest.param("{}", "The reply `proposals` is missing.", id="missing proposals"),
        pytest.param(
            '{"proposals": "Wilhelmina"}',
            "The reply `proposals` must be a list.",
            id="proposals not a list",
        ),
        pytest.param(
            '{"proposals": ["Wilhelmina"]}',
            "Proposal 0 must be a JSON object.",
            id="proposal not an object",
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
            '{"proposals": [{"category": "timing"}]}',
            "Proposal 0 `passages` is missing.",
            id="missing passages",
        ),
        pytest.param(
            '{"proposals": [{"category": ["Wilhelmina"], "passages": []}]}',
            "Proposal 0 `category` must be a string.",
            id="category not a string",
        ),
        pytest.param(
            '{"proposals": [{"category": "timing", "passages": ["Wilhelmina", 3]}]}',
            "Proposal 0 `passages` must be a list of strings.",
            id="passage not a string",
        ),
    ],
)
def test_a_reply_of_another_shape_fails_naming_the_place_not_the_value(
    reply: str, message: str
) -> None:
    with pytest.raises(ReplyFormatError) as raised:
        parse_reply(reply)

    assert str(raised.value) == message
    # Nothing from the JSON decoder, whose message quotes the reply, is chained.
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None or raised.value.__suppress_context__
