"""Read the parts of a Word file that hold text and formatting.

They have some six hundred elements. We hand out the attributes that the core
has a field for, and follow the text itself: what was deleted, what the page
does not show, and the codes behind the fields. An element without a field of
its own costs one lookup, as a document can have a million.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from exposure_check.adapters.office_namespaces import attribute_field, name_of
from exposure_check.adapters.office_xml import MAX_DEPTH
from exposure_check.adapters.word_codes import FieldCodes
from exposure_check.adapters.word_findings import WordFindings
from exposure_check.adapters.word_layout import Layout
from exposure_check.adapters.xml_reader import TooLargeXmlError, XmlTarget
from exposure_check.core.field_codes import is_data_of_word
from exposure_check.core.field_table import words
from exposure_check.core.file_read import MetadataKind, Observation, ReadGap, text_value
from exposure_check.core.word_fields import (
    COMMENT_TEXT,
    DELETED_CODE,
    LANGUAGE,
    SESSION_NUMBER,
    TEXT_FIELDS,
    is_ordinary,
)
from exposure_check.core.word_styles import PassageField, Style

_COMMENTS: Final = "w:comments"
_BUILDING_BLOCKS: Final = "w:glossaryDocument"
TEXT_ROOTS: Final = words(
    "w:document w:glossaryDocument w:styles w:numbering w:fonts w:webSettings w:footnotes"
    " w:endnotes w:hdr w:ftr w:comments"
)

_TEXTS: Final = words("w:t m:t w:delText w:instrText w:delInstrText w:fldData")
_REMOVED: Final = {
    "w:del": PassageField.DELETED,
    "w14:conflictDel": PassageField.DELETED,
    "w:moveFrom": PassageField.MOVED,
}
# Each has a text of its own, so a field does not go on from one into the next.
_STORIES: Final = words("w:txbxContent w:footnote w:endnote w:comment w:docPart")
# What stands between two words. The character of a symbol means nothing without its font.
_BETWEEN: Final = {
    "w:tab": "\t",
    "w:ptab": "\t",
    "w:br": "\n",
    "w:cr": "\n",
    "w:noBreakHyphen": "-",
    "w:sym": " ",
}
# Names of an element that means something else elsewhere, such as `w:name`, and where it counts.
_WITH_PARENT: Final = frozenset(
    name.partition("@")[0].rpartition("/")[2] for name in TEXT_FIELDS if "/" in name
)
_OF_WORD: Final = ("w:", "w14:", "w15:")
_IS_FALSE: Final = frozenset({"0", "false", "off"})
_RUNS: Final = frozenset({"w:r", "m:r"})
_ANCHOR: Final = "w:hyperlink@anchor"
_TYPE_OF_DEFAULT: Final = "paragraph"


@dataclass(slots=True)
class _Tag:
    """What we know of an element: its name, and the field of each attribute seen so far."""

    name: str
    # The name in our table, with the element around it if that matters.
    full_name: str
    attributes: dict[str, str] = field(default_factory=dict[str, str])


class TextReader(XmlTarget):
    """Reads one part. Call `finish` after it, also when the XML was damaged."""

    def __init__(self, findings: WordFindings, root: str) -> None:
        self._findings = findings
        self._kind = MetadataKind.COMMENT if root == _COMMENTS else MetadataKind.DOCUMENT
        self._tags: dict[str, _Tag] = {}
        # The names of the open elements.
        self._path: list[str] = []
        self._texts: list[str] = []
        self._text_names: list[str] = []
        self._comment: list[str] = []
        is_building_block = root == _BUILDING_BLOCKS
        self._layout = Layout(
            findings.styles,
            PassageField.BUILDING_BLOCK if is_building_block else None,
            self._report,
            self._show,
        )
        self._codes = [FieldCodes(self._report)]
        self._style: Style | None = None
        self._opened = self._openers()
        self._closed = self._closers()

    # What to do where an element starts, and where it ends. Of any other only the attributes
    # count.

    def _openers(self) -> dict[str, Callable[[dict[str, str]], None]]:
        return {
            **dict.fromkeys(_TEXTS, self._open_text),
            **dict.fromkeys(_BETWEEN, self._open_between),
            **dict.fromkeys(_REMOVED, self._open_removed),
            **dict.fromkeys(_RUNS, self._open_run),
            **dict.fromkeys(_STORIES, self._open_story),
            "w:p": self._open_paragraph,
            "w:tbl": self._open_table,
            "w:tr": self._open_row,
            "w:tc": self._open_cell,
            "w:cellDel": self._open_deleted_cell,
            "w:rStyle": self._open_run_style,
            "w:pStyle": self._open_paragraph_style,
            "w:tblStyle": self._open_table_style,
            "w:vanish": self._open_vanish,
            "w:style": self._open_style,
            "w:basedOn": self._open_based_on,
            "w:fldChar": self._open_field_mark,
        }

    def _closers(self) -> dict[str, Callable[[], None]]:
        return {
            **dict.fromkeys(_TEXTS, self._close_text),
            **dict.fromkeys(_REMOVED, self._close_removed),
            **dict.fromkeys(_RUNS, self._close_run),
            **dict.fromkeys(_STORIES, self._close_story),
            "w:p": self._close_paragraph,
            "w:tbl": self._close_table,
            "w:style": self._close_style,
        }

    # --- What the parser calls ---

    def start(self, tag: str, attributes: dict[str, str], /) -> None:
        path = self._path
        if len(path) == MAX_DEPTH:
            raise TooLargeXmlError
        known = self._tags.get(tag) or self._learn(tag)
        name = known.name
        if name in _WITH_PARENT and path:
            full_name = f"{path[-1]}/{name}"
            known = self._tags.get(full_name) or self._learn_with_parent(full_name, name)
        path.append(name)
        if attributes:
            self._read_attributes(known, attributes)
        opened = self._opened.get(name)
        if opened is not None:
            opened(attributes)

    def end(self, _tag: str, /) -> None:
        self._close_last()

    def data(self, text: str, /) -> None:
        if self._text_names:
            self._texts.append(text)
        elif not text.isspace():
            self._name_text_out_of_place()

    def comment(self, text: str, /) -> None:
        self._report("xml-comment", text)

    def pi(self, target: str, text: str | None = None, /) -> None:
        self._report("xml-instruction", f"{target} {text or ''}")

    def finish(self) -> None:
        """Close what is still open, and hand out what was found there."""
        while self._path:
            self._close_last()
        self._close_paragraph()
        self._codes[-1].close()
        self._close_comment()

    def _close_last(self) -> None:
        name = self._path.pop()
        closed = self._closed.get(name)
        if closed is not None:
            closed()

    # --- Names and attributes ---

    def _learn(self, tag: str) -> _Tag:
        name = name_of(tag)
        if ":" not in name or name.startswith("{"):
            self._name_unknown(name)
        known = self._tags[tag] = _Tag(name, name)
        return known

    def _learn_with_parent(self, full_name: str, name: str) -> _Tag:
        known = self._tags[full_name] = _Tag(name, full_name)
        return known

    def _read_attributes(self, tag: _Tag, attributes: dict[str, str]) -> None:
        fields = tag.attributes
        for attribute, value in attributes.items():
            name = fields.get(attribute)
            if name is None:
                name = fields[attribute] = self._field_of(tag.full_name, attribute)
            if not name:
                continue
            if name == SESSION_NUMBER:
                self._findings.add_session_number(value)
            elif name == LANGUAGE:
                self._findings.add_language(value)
            elif not is_ordinary(name, value) and not (
                name == _ANCHOR and _is_in_web_page(attributes)
            ):
                self._report(name, value)

    def _field_of(self, element: str, attribute: str) -> str:
        """The field of an attribute, or "" when it gives nothing away."""
        name = name_of(attribute)
        if name.startswith("{"):
            self._name_unknown(name)
            return ""
        full_name = attribute_field(element, name)
        if name.startswith("w:rsid") or full_name in {"w:rsid@val", "w:rsidRoot@val"}:
            return SESSION_NUMBER
        if full_name in TEXT_FIELDS:
            return full_name
        # An author is one on any element.
        return name if name in TEXT_FIELDS else ""

    # --- Text ---

    def _open_text(self, _attributes: dict[str, str]) -> None:
        self._take_text()
        self._text_names.append(self._path[-1])

    def _close_text(self) -> None:
        self._take_text()
        self._text_names.pop()

    def _take_text(self) -> None:
        """Put away what was read of the text that is open."""
        if not self._texts:
            return
        text, name = "".join(self._texts), self._text_names[-1]
        self._texts.clear()
        match name:
            case "w:instrText" | "w:delInstrText":
                self._codes[-1].add_code(text, is_deleted=name == DELETED_CODE)
            case "w:fldData":
                if text.strip() and not is_data_of_word(text):
                    self._findings.gaps.add(ReadGap.ADD_IN_DATA)
            case _:
                self._add_text(text, is_deleted=name == "w:delText")

    def _open_between(self, _attributes: dict[str, str]) -> None:
        # Among the settings of a paragraph, a tab is a place on the ruler.
        if self._path[-2] in _RUNS:
            self._add_text(_BETWEEN[self._path[-1]], is_deleted=False)

    def _add_text(self, text: str, *, is_deleted: bool) -> None:
        self._codes[-1].add_text(text)
        self._layout.add_text(text, is_deleted=is_deleted)

    def _show(self, text: str) -> None:
        if self._kind is MetadataKind.COMMENT:
            self._comment.append(text)

    # --- Paragraphs, runs and tables ---

    def _open_paragraph(self, _attributes: dict[str, str]) -> None:
        self._layout.open_paragraph()

    def _close_paragraph(self) -> None:
        self._layout.close_paragraph()
        if self._comment:
            self._comment.append("\n")

    def _open_run(self, _attributes: dict[str, str]) -> None:
        self._layout.open_run()

    def _close_run(self) -> None:
        self._layout.close_run()

    def _open_table(self, _attributes: dict[str, str]) -> None:
        self._layout.open_table()

    def _close_table(self) -> None:
        self._layout.close_table()

    def _open_row(self, _attributes: dict[str, str]) -> None:
        self._layout.open_row()

    def _open_cell(self, _attributes: dict[str, str]) -> None:
        self._layout.open_cell()

    def _open_deleted_cell(self, _attributes: dict[str, str]) -> None:
        if self._owner() == "w:tc":
            self._layout.delete_cell()

    def _open_removed(self, _attributes: dict[str, str]) -> None:
        name = self._path[-1]
        self._layout.open_removed(_REMOVED[name])
        if name == "w:del" and self._owner() == "w:tr":
            self._layout.delete_row()

    def _close_removed(self) -> None:
        self._layout.close_removed()

    # --- Formatting ---

    def _owner(self) -> str:
        """The element that the formatting we are in belongs to.

        For a formatting from before a tracked change, that is the record of the change.
        """
        # The last three are the owner, its group of settings and this setting.
        return "".join(self._path[-3:-2])

    def _open_run_style(self, attributes: dict[str, str]) -> None:
        if self._owner() in _RUNS:
            self._layout.set_run_style(_value(attributes))

    def _open_paragraph_style(self, attributes: dict[str, str]) -> None:
        if self._owner() == "w:p":
            self._layout.set_paragraph_style(_value(attributes))

    def _open_table_style(self, attributes: dict[str, str]) -> None:
        if self._owner() == "w:tbl":
            self._layout.set_table_style(_value(attributes))

    def _open_vanish(self, attributes: dict[str, str]) -> None:
        is_hidden = _value(attributes).strip().lower() not in _IS_FALSE
        owner = self._owner()
        if owner in _RUNS:
            self._layout.set_hidden(is_hidden=is_hidden)
        elif owner == "w:rPrDefault":
            self._findings.styles.hides_by_default |= is_hidden
        elif self._style is not None and (
            owner == "w:style" or (owner == "w:tblStylePr" and is_hidden)
        ):
            # A style for a part of a table hides that part, whatever the rest says.
            self._style.is_hidden = is_hidden

    # --- Definitions of styles ---

    def _open_style(self, attributes: dict[str, str]) -> None:
        self._close_style()
        self._style = Style(
            name=_value(attributes, "styleId"),
            type=_value(attributes, "type") or _TYPE_OF_DEFAULT,
            is_default=_value(attributes, "default").strip().lower() not in _IS_FALSE | {""},
        )

    def _open_based_on(self, attributes: dict[str, str]) -> None:
        if self._style is not None:
            self._style.based_on = _value(attributes)

    def _close_style(self) -> None:
        if self._style is not None:
            self._findings.styles.add(self._style)
            self._style = None

    # --- Fields and stories ---

    def _open_field_mark(self, attributes: dict[str, str]) -> None:
        codes = self._codes[-1]
        match _value(attributes, "fldCharType"):
            case "begin":
                codes.begin()
            case "separate":
                codes.separate()
            case "end":
                codes.end()
            case _:
                pass

    def _open_story(self, _attributes: dict[str, str]) -> None:
        self._codes.append(FieldCodes(self._report))

    def _close_story(self) -> None:
        self._codes.pop().close()
        if self._path[-1:] == [_COMMENTS]:
            self._close_comment()

    def _close_comment(self) -> None:
        self._report(COMMENT_TEXT, "".join(self._comment))
        self._comment.clear()

    # --- What is handed out ---

    def _report(self, name: str, text: str) -> None:
        value = text_value(text)
        if not value.is_empty:
            self._findings.observe(Observation(self._kind, name, value))

    def _name_unknown(self, name: str) -> None:
        self._findings.observe(Observation(self._kind, name, text_value("")))

    def _name_text_out_of_place(self) -> None:
        """Name an element of Word that has a text and should only hold other elements."""
        name = self._path[-1]
        if name.startswith(_OF_WORD):
            self._name_unknown(f"{name}/text")


def _is_in_web_page(attributes: dict[str, str]) -> bool:
    """Whether a link leads out of the document. Its anchor is then a place in a web page."""
    return any(name_of(attribute) == "r:id" for attribute in attributes)


def _value(attributes: dict[str, str], wanted: str = "val") -> str:
    """An attribute, whether it has the usual namespace, the Strict one or none."""
    for attribute, value in attributes.items():
        if attribute.rpartition("}")[2] == wanted:
            return value
    return ""
