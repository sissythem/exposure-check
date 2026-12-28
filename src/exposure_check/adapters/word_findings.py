"""What the parts of one Word file have in common while they are read."""

import re
from dataclasses import dataclass, field
from typing import Final

from exposure_check.adapters.office_xml import Observe
from exposure_check.core.file_read import MetadataKind, Observation, ReadGap, text_value
from exposure_check.core.word_fields import CHANGE_FIELDS, LANGUAGE, SESSION_NUMBER
from exposure_check.core.word_styles import StyleSheet

_SESSION_NUMBER: Final = re.compile(r"[0-9A-Fa-f]{8}")
# Google Docs writes it for every paragraph, and Word where it has no number.
_NO_SESSION: Final = "00000000"
# Word's value for text without a language.
_NO_LANGUAGE: Final = "x-none"
# Real files have a few thousand at most, and a file can be made of nothing else.
MAX_SESSION_NUMBERS: Final = 200_000
# One that comes after so many is reported again with each kind of change. It is not lost.
_MAX_CHANGES: Final = 50_000


@dataclass(slots=True)
class WordFindings:
    """The styles that hide text, and what is reported for the file once and not for each part."""

    observe: Observe
    gaps: set[ReadGap]
    styles: StyleSheet = field(default_factory=StyleSheet)
    # The number of the session that made the file, and all of them in the order they were found.
    first_session: str = ""
    _session_numbers: dict[str, None] = field(default_factory=dict[str, None])
    _languages: set[str] = field(default_factory=set[str])
    # The authors and times of tracked changes, each with what it is.
    _changes: set[tuple[str, str]] = field(default_factory=set[tuple[str, str]])

    def is_repeated(self, name: str, text: str) -> bool:
        """Whether an earlier change has this author or time. Any other field is never repeated."""
        if name not in CHANGE_FIELDS:
            return False
        change = (CHANGE_FIELDS[name], text)
        if change in self._changes:
            return True
        if len(self._changes) < _MAX_CHANGES:
            self._changes.add(change)
        return False

    def add_session_number(self, text: str) -> None:
        """Keep a session number for the end. A text that is none is handed out at once."""
        # Whether it was seen before changes nothing in the report. It only saves memory.
        if not text or text in self._session_numbers or text == _NO_SESSION:
            return
        if _SESSION_NUMBER.fullmatch(text) is None:
            self._hand_out(SESSION_NUMBER, text)
        elif len(self._session_numbers) < MAX_SESSION_NUMBERS:
            self._session_numbers[text.upper()] = None
        else:
            self.gaps.add(ReadGap.TOO_MUCH_METADATA)

    def add_language(self, text: str) -> None:
        if text not in self._languages and text != _NO_LANGUAGE:
            self._languages.add(text)
            self._hand_out(LANGUAGE, text)

    def finish(self) -> None:
        """Hand out all session numbers as one text, that of the first session in front."""
        first = self.first_session.upper()
        if first in self._session_numbers:
            self._session_numbers = {first: None} | self._session_numbers
        self._hand_out(SESSION_NUMBER, ", ".join(self._session_numbers))

    def _hand_out(self, name: str, text: str) -> None:
        self.observe(Observation(MetadataKind.DOCUMENT, name, text_value(text)))
