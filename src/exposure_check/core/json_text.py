"""Parse JSON text from outside, failing with our own errors only.

Both the model's reply and Ollama's envelope around it are outside text. The
standard library's `json.loads` can fail in more ways than `JSONDecodeError`:
an integer of thousands of digits raises a plain `ValueError` (Python's limit
on converting digits to an int), and deep nesting raises `RecursionError`.
Each is turned into `NotJsonError` here, raised from None, because the
library's messages can quote the text.

`json.loads` also keeps the last of two equal keys, so a reply could say one
thing to a reader of the raw text and another to us. A key given twice in any
object raises `DuplicateKeyError`.
"""

import json


class JsonTextError(ValueError):
    """The text is not JSON we accept. The message is fixed and quotes nothing."""


class NotJsonError(JsonTextError):
    def __init__(self) -> None:
        super().__init__("The text is not valid JSON.")


class DuplicateKeyError(JsonTextError):
    def __init__(self) -> None:
        super().__init__("The text has a key more than once in one object.")


def parse_json(text: str) -> object:
    """The value of `text`. Raises `NotJsonError` or `DuplicateKeyError`."""
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except DuplicateKeyError:
        raise
    # JSONDecodeError is a ValueError, as is the int-digits limit.
    except ValueError, RecursionError:
        raise NotJsonError from None


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise DuplicateKeyError
    return fields
