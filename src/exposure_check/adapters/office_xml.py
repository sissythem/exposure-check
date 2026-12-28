"""Turn the XML of an Office part into observations, each with the name of its field.

A field is an element, or an attribute as `element@attribute`. Every text and
attribute comes out, so that the core can say which of them it does not know.
"""

from collections.abc import Callable
from typing import Final, NamedTuple

from exposure_check.adapters.office_namespaces import PREFIXES, attribute_field, name_of
from exposure_check.adapters.xml_reader import TooLargeXmlError, XmlTarget
from exposure_check.core.field_table import words
from exposure_check.core.file_read import MetadataKind, Observation, text_value
from exposure_check.core.office_fields import OFFICE_FIELDS

type Observe = Callable[[Observation], None]

# Each open element takes some two hundred bytes. Real parts are under twenty deep.
MAX_DEPTH: Final = 10_000

_COMMENT_ROOTS: Final = words(
    "x:comments tc:ThreadedComments tc:personList p:cmAuthorLst p:cmLst p188:authorLst p188:cmLst"
)

# Pieces of one text. Excel puts the author's name and the comment in two of them.
_PIECES: Final = frozenset({"x:r", "x:t", "a:r", "a:t"})
_LINES: Final = frozenset({"a:p", "a:br"})

# The types of a property's value, which stand between its name and its text.
_VALUE_TYPES: Final = frozenset(
    f"vt:{name}"
    for name in words(
        "variant vector array blob oblob empty null i1 i2 i4 i8 int ui1 ui2 ui4 "
        "ui8 uint r4 r8 decimal lpstr lpwstr bstr date filetime bool cy error "
        "stream ostream storage ostorage vstream clsid"
    )
)
# A count, or a truth value, that says nothing about the property it is in.
_COUNTS: Final = frozenset(
    f"vt:{name}" for name in words("i1 i2 i4 i8 int ui1 ui2 ui4 ui8 uint bool")
)


class _Open(NamedTuple):
    """An element that is open: the field its text belongs to, and that text so far."""

    kind: MetadataKind
    field: str
    texts: list[str]


class FieldReader(XmlTarget):
    """Hands out every text and attribute of one part.

    An element without a text is handed out once, as an empty one: the core
    skips it, unless it does not know the name.
    """

    def __init__(self, observe: Observe, kind: MetadataKind = MetadataKind.OFFICE_PROPERTY) -> None:
        self._observe = observe
        self._kind = kind
        self._open: list[_Open] = []
        # Judging each of millions of empty elements would take longer than a worker has.
        self._empty: set[str] = set()

    def start(self, tag: str, attributes: dict[str, str], /) -> None:
        if len(self._open) == MAX_DEPTH:
            raise TooLargeXmlError
        name = name_of(tag)
        self._open.append(self._opened(name, attributes))
        # Two attributes can have one name of ours, as with the usual and the Strict address.
        for attribute, value in attributes.items():
            self._keep(self._kind, attribute_field(name, name_of(attribute)), value)

    def _opened(self, name: str, attributes: dict[str, str]) -> _Open:
        """What to keep for a new element."""
        self._use_attributes(name, attributes)
        return _Open(self._kind, name, [])

    def _use_attributes(self, name: str, attributes: dict[str, str]) -> None:
        """A subclass takes out the attributes it uses, by the names in the file.

        The rest are handed out.
        """

    def data(self, text: str, /) -> None:
        self._open[-1].texts.append(text)

    def end(self, _tag: str, /) -> None:
        closed = self._open.pop()
        # A piece of a text shares the list of the element it is in.
        if not self._open or closed.texts is not self._open[-1].texts:
            self._keep(closed.kind, closed.field, "".join(closed.texts))

    def comment(self, text: str, /) -> None:
        self._keep(self._kind, "xml-comment", text)

    def pi(self, target: str, text: str | None = None, /) -> None:
        self._keep(self._kind, "xml-instruction", f"{target} {text or ''}")

    def _keep(self, kind: MetadataKind, field: str, text: str) -> None:
        value = text_value(text)
        if value.is_empty:
            if field in self._empty:
                return
            self._empty.add(field)
        self._observe(Observation(kind, field, value))


class PropertyReader(FieldReader):
    """Reads document properties, comments, and lists of their authors.

    What a part holds is told by its first element: its content type and the
    relationship that leads to it may disagree.
    """

    def __init__(self, observe: Observe) -> None:
        super().__init__(observe)
        # A property that a user made up, until one of its values was handed out.
        self._waiting: _Open | None = None

    def _opened(self, name: str, attributes: dict[str, str]) -> _Open:
        if not self._open:
            if name in _COMMENT_ROOTS:
                self._kind = MetadataKind.COMMENT
            return super()._opened(name, attributes)
        around = self._open[-1]
        if name in _PIECES:
            return around
        if name in _LINES:
            around.texts.append("\n")
            return around
        if name in _VALUE_TYPES:
            is_made_up = around.kind is MetadataKind.CUSTOM_PROPERTY
            field = name if name in _COUNTS and not is_made_up else around.field
            return _Open(around.kind, field, [])
        if name == "op:property" and "name" in attributes:
            self._hand_out_waiting()
            self._waiting = _Open(MetadataKind.CUSTOM_PROPERTY, attributes.pop("name"), [])
            return self._waiting
        return super()._opened(name, attributes)

    def end(self, _tag: str, /) -> None:
        is_property = self._open[-1] is self._waiting
        super().end(_tag)
        if is_property:
            self._hand_out_waiting()

    def _hand_out_waiting(self) -> None:
        # The name of a property can be the message, so it comes out without a value too.
        if self._waiting is not None:
            self._observe(Observation(self._waiting.kind, self._waiting.field, text_value("")))
            self._waiting = None

    def _keep(self, kind: MetadataKind, field: str, text: str) -> None:
        if kind is not MetadataKind.CUSTOM_PROPERTY:
            super()._keep(kind, field, text)
        elif text.strip("\0 \t\r\n"):
            self._observe(Observation(kind, field, text_value(text)))
            self._waiting = None


_SHEET_IN_LIST: Final = "x:sheet"
# PowerPoint gives this name to the first section by itself.
_DEFAULT_SECTION: Final = ("p14:section@name", "Default Section")


def _wanted(kind: MetadataKind) -> dict[str, str]:
    """The elements to look at in a part of this kind, each by the tag the parser gives it."""
    names = {field.partition("@")[0] for field in OFFICE_FIELDS[kind]} | {_SHEET_IN_LIST}
    return {
        f"{{{address}}}{name.removeprefix(f'{prefix}:')}": name
        for address, prefix in PREFIXES.items()
        for name in names
        if name.startswith(f"{prefix}:")
    }


class ContentReader(XmlTarget):
    """Reads a workbook, a sheet or a presentation: the fields the core has for it, and no others.

    A sheet can have a million cells, so an element without such a field costs one lookup.
    """

    def __init__(self, observe: Observe, kind: MetadataKind) -> None:
        self._observe = observe
        self._kind = kind
        self._fields = OFFICE_FIELDS[kind]
        self._wanted = _wanted(kind)
        self._has_started = False
        # An element whose own text is a field, with how deep we are in it.
        self._text_field = ""
        self._texts: list[str] = []
        self._depth = 0
        self.has_hidden_sheet = False

    def start(self, tag: str, attributes: dict[str, str], /) -> None:
        if self._depth:
            self._depth += 1
        name = self._wanted.get(tag)
        if not self._has_started:
            self._has_started = True
            # Anything else as the first element is a name the core does not know.
            self._keep(name or name_of(tag), "")
        if name is None:
            return
        if name == _SHEET_IN_LIST and attributes.get("state", "visible") != "visible":
            self.has_hidden_sheet = True
        for attribute, value in attributes.items():
            field = attribute_field(name, name_of(attribute))
            if field in self._fields and (field, value) != _DEFAULT_SECTION:
                self._keep(field, value)
        if self._fields.get(name) is not None and not self._depth:
            self._text_field, self._depth = name, 1

    def data(self, text: str, /) -> None:
        if self._depth:
            self._texts.append(text)

    def end(self, _tag: str, /) -> None:
        if self._depth:
            self._depth -= 1
            if not self._depth:
                self._keep(self._text_field, "".join(self._texts))
                self._texts.clear()

    def comment(self, text: str, /) -> None:
        self._keep("xml-comment", text)

    def pi(self, target: str, text: str | None = None, /) -> None:
        self._keep("xml-instruction", f"{target} {text or ''}")

    def _keep(self, field: str, text: str) -> None:
        self._observe(Observation(self._kind, field, text_value(text)))


class RootFoundError(Exception):
    """The first element was read, which is all we need."""


SLIDE: Final = "p:sld"
_FALSE: Final = frozenset({"0", "false"})


class RootReader(XmlTarget):
    """Reads the first element of a part, which says what the part is."""

    def __init__(self) -> None:
        self.name = ""
        # For a slide.
        self.is_hidden = False

    def start(self, tag: str, attributes: dict[str, str], /) -> None:
        self.name = name_of(tag)
        self.is_hidden = attributes.get("show", "1").strip() in _FALSE
        raise RootFoundError
