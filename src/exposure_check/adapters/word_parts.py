"""Read all parts of a Word file, in the order that keeps the most when the time is up.

What leads to a part and what its type says may disagree, so its first element
decides how it is read. The settings and the lists that go with comments have
few fields, and any that the core does not know is named. For the other parts
see `word_text.py`.
"""

from collections.abc import Callable, Iterable
from contextlib import suppress
from typing import Final

from exposure_check.adapters.office_xml import FieldReader, RootFoundError, RootReader
from exposure_check.adapters.word_findings import WordFindings
from exposure_check.adapters.word_text import TEXT_ROOTS, TextReader
from exposure_check.adapters.xml_reader import XmlTarget
from exposure_check.adapters.zip_reader import Part
from exposure_check.core.field_table import words
from exposure_check.core.file_read import MetadataKind, Observation, text_value
from exposure_check.core.word_fields import is_ordinary

type ReadXml = Callable[[Part, XmlTarget], None]

_SETTINGS: Final = "w:settings"
_COMMENT_LISTS: Final = words(
    "w15:people w15:commentsEx w16cid:commentsIds w16cex:commentsExtensible"
)
# The styles say which text is hidden, so they come before every text. Comments and settings come
# next: a large document can use up the time.
_FIRST: Final = ("w:styles", "w:comments", *sorted(_COMMENT_LISTS), _SETTINGS)
_LAST: Final = ("w:document", "w:glossaryDocument")
_LANGUAGES: Final = words("w:themeFontLang@val w:activeWritingStyle@lang")


class SettingsReader(FieldReader):
    """Reads the settings. What is reported once for a file goes to the findings."""

    def __init__(self, findings: WordFindings) -> None:
        super().__init__(findings.observe, MetadataKind.SETTING)
        self._findings = findings

    def _keep(self, kind: MetadataKind, field: str, text: str) -> None:
        if field == "w:rsidRoot@val":
            self._findings.first_session = text
        if field in {"w:rsid@val", "w:rsidRoot@val"}:
            self._findings.add_session_number(text)
        elif field in _LANGUAGES:
            self._findings.add_language(text)
        elif not is_ordinary(field, text):
            super()._keep(kind, field, text)


def read_word_parts(parts: Iterable[Part], findings: WordFindings, read_xml: ReadXml) -> None:
    """Read the parts of a Word file. `read_xml` notes what is wrong with the XML of one."""
    roots = [(part, _root_of(part, read_xml)) for part in parts]
    for part, root in sorted(roots, key=lambda each: _place(each[1])):
        if root in TEXT_ROOTS:
            text = TextReader(findings, root)
            read_xml(part, text)
            text.finish()
        elif root == _SETTINGS:
            read_xml(part, SettingsReader(findings))
        elif root in _COMMENT_LISTS:
            read_xml(part, FieldReader(findings.observe, MetadataKind.COMMENT))
        elif root:
            findings.observe(Observation(MetadataKind.PACKAGE, root, text_value(root)))
    findings.finish()


def _root_of(part: Part, read_xml: ReadXml) -> str:
    """The first element of a part, or "" where the XML is damaged before it."""
    root = RootReader()
    with suppress(RootFoundError):
        read_xml(part, root)
    return root.name


def _place(root: str) -> int:
    if root in _FIRST:
        return _FIRST.index(root)
    if root in _LAST:
        return len(_FIRST) + 1 + _LAST.index(root)
    return len(_FIRST)
