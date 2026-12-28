"""Decide which field codes in a Word document hold nothing but instructions to Word.

A field code is the instruction behind a text, such as `PAGE` or the address of
a link. The syntax is that of ISO/IEC 29500-1, 17.16: a name, then arguments
and switches in any order. Any code that is not known to be harmless is taken
as free text, because citation managers and users write there too.
"""

import binascii
import re
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Final, NamedTuple

from exposure_check.core.field_table import words
from exposure_check.core.links import LinkMeaning, holds_an_account, meaning_of_link
from exposure_check.core.word_names import CAPTION_LABELS, is_program_bookmark

_TOKEN: Final = re.compile(r'\s*(?:\\(?P<switch>[^\s"])|"(?P<quoted>[^"]*)"|(?P<bare>[^\s"\\]+))')

# The pattern of a date. Short words in quotes stand between its parts in some languages. No part
# is tried in two ways, as a long text of one letter would take for ever.
_DATE: Final = re.compile(
    r"(?:d{1,4}+|M{1,4}+|[yY]{1,4}+|h{1,2}+|H{1,2}+|m{1,2}+|s{1,2}+|am/pm|AM/PM"
    r"|[ ,./:\-]|'[^\W\d_]{1,2}\.?'|[年月日时時分秒년월일시분초]){1,30}+"
)
_NUMBER_FORMAT: Final = re.compile(r"[#0x.,%+\-;$£€¥() ]{0,40}")
_CASES: Final = words(
    "mergeformat charformat caps firstcap lower upper alphabetic arabic arabicdash cardtext "
    "dollartext hex ordinal ordtext roman"
)
# Numbers, a range of heading levels, punctuation, and the heading of an index.
_PLAIN: Final = re.compile(r"[0-9]{1,6}(?:-[0-9]{1,6})?|[^\w\s]{0,3}|\s{0,3}|A")
# A code that Word writes is far shorter. Taking one of millions of characters apart costs too much.
_MAX_CODE_LENGTH: Final = 10_000
_SUM: Final = re.compile(
    r"\s*=\s*(?:SUM|AVERAGE|COUNT|MAX|MIN|PRODUCT)\((?:ABOVE|BELOW|LEFT|RIGHT)\)", re.IGNORECASE
)
_BUILT_IN_STYLE: Final = re.compile(r"[1-9]|(?:Heading|heading) [1-9]|Title|Subtitle")
_SYMBOL_FONT: Final = re.compile(r"[0-9]{1,6}|Symbol|Wingdings(?: [23])?|Webdings")


class _Argument(NamedTuple):
    """A word or a quoted text, with the switch it follows: "" before the first switch."""

    switch: str
    text: str


def _is_plain(argument: _Argument) -> bool:
    match argument.switch:
        case "*":
            return argument.text.lower() in _CASES
        case "@":
            return _DATE.fullmatch(argument.text) is not None
        case "#":
            return _NUMBER_FORMAT.fullmatch(argument.text) is not None
        case _:
            return _PLAIN.fullmatch(argument.text) is not None


def _is_plain_switch(argument: _Argument) -> bool:
    """These fields show a property of the file on the page. A text in the code would set it."""
    return argument.switch != "" and _is_plain(argument)


def _matches(shape: re.Pattern[str]) -> Callable[[_Argument], bool]:
    return lambda argument: _is_plain(argument) or shape.fullmatch(argument.text) is not None


def _is_plain_or_bookmark(argument: _Argument) -> bool:
    return _is_plain(argument) or is_program_bookmark(argument.text)


def _is_plain_or_label(argument: _Argument) -> bool:
    return _is_plain(argument) or argument.text in CAPTION_LABELS


def _is_plain_link(argument: _Argument) -> bool:
    match argument.switch.lower():
        case "":
            return meaning_of_link(argument.text) is LinkMeaning.WEB
        case "t":
            return argument.text.lower() in {"_blank", "_top", "_self", "_parent", "_new"}
        case "l":
            # In the document. A place in a web page was taken out before.
            return is_program_bookmark(argument.text)
        case "o":
            # The tip that a link shows is a known gap. One with an account in it is not.
            return not holds_an_account(argument.text)
        case _:
            return _is_plain(argument)


_HYPERLINK: Final = "HYPERLINK"
# What each argument of a harmless code may be, by the name of the field.
_CODES: Final[Mapping[str, Callable[[_Argument], bool]]] = MappingProxyType(
    {
        **dict.fromkeys(
            words(
                "PAGE NUMPAGES SECTIONPAGES SECTION DATE TIME CREATEDATE SAVEDATE PRINTDATE "
                "EDITTIME REVNUM NUMWORDS NUMCHARS FILESIZE FORMTEXT FORMCHECKBOX FORMDROPDOWN "
                "INDEX TOA BIBLIOGRAPHY LISTNUM AUTONUM AUTONUMLGL AUTONUMOUT ADVANCE NEXT "
                "MERGEREC MERGESEQ"
            ),
            _is_plain,
        ),
        **dict.fromkeys(
            words(
                "TITLE SUBJECT AUTHOR KEYWORDS COMMENTS LASTSAVEDBY FILENAME TEMPLATE USERNAME "
                "USERINITIALS USERADDRESS"
            ),
            _is_plain_switch,
        ),
        **dict.fromkeys(words("PAGEREF REF NOTEREF"), _is_plain_or_bookmark),
        **dict.fromkeys(words("SEQ TOC"), _is_plain_or_label),
        "STYLEREF": _matches(_BUILT_IN_STYLE),
        "SYMBOL": _matches(_SYMBOL_FONT),
        _HYPERLINK: _is_plain_link,
    }
)

# What Word keeps for a link to a bookmark starts so: the identifier of a link, its version, and
# a flag that says it only has a place in the document. The length and the name of that follow.
_LINK_TO_A_BOOKMARK: Final = bytes.fromhex("08d0c9ea79f9bace118c8200aa004ba90b0200000008000000")


def is_data_of_word(data: str) -> bool:
    """Whether the data in a field is what Word keeps there by itself: a link to a bookmark."""
    try:
        raw = binascii.a2b_base64("".join(data.split()), strict_mode=True)
    # ValueError: a text that is not ASCII.
    except ValueError:
        return False
    start = len(_LINK_TO_A_BOOKMARK)
    # The length takes four bytes.
    name = raw[start + 4 :].decode("utf-16-le", errors="replace")
    return (
        raw[:start] == _LINK_TO_A_BOOKMARK
        and name.endswith("\0")
        and is_program_bookmark(name[:-1])
    )


def is_harmless_code(code: str) -> bool:
    """Whether a field code is one of Word's own with nothing personal in it."""
    if len(code) > _MAX_CODE_LENGTH:
        return False
    if not code.strip():
        return True
    formula = _SUM.match(code)
    if formula is not None:
        return has_only_switches(code[formula.end() :])
    parsed = _parse(code)
    if parsed is None:
        return False
    name, arguments = parsed
    may_be = _CODES.get(name)
    if may_be is not None:
        if name == _HYPERLINK:
            arguments = _without_place_in_web_page(arguments)
        return all(may_be(argument) for argument in arguments)
    # A bookmark's name alone is a reference to it.
    return is_program_bookmark(name) and all(_is_plain(argument) for argument in arguments)


def has_only_switches(code: str) -> bool:
    """Whether what follows the name of a field is harmless, as with an object that is linked."""
    return is_harmless_code(f"PAGE {code}")


def is_date_pattern(text: str) -> bool:
    """Whether a text says how to write a date, and nothing else."""
    return _DATE.fullmatch(text) is not None


def _without_place_in_web_page(arguments: list[_Argument]) -> list[_Argument]:
    """Leave out an ordinary place inside a web page. The address is judged by itself."""
    has_address = any(not argument.switch for argument in arguments)
    return [
        each
        for each in arguments
        if not (has_address and each.switch.lower() == "l" and not holds_an_account(each.text))
    ]


def _parse(code: str) -> tuple[str, list[_Argument]] | None:
    """The name of the field in capitals, and its arguments. None where there is no such name."""
    code = code.strip()
    name = ""
    arguments: list[_Argument] = []
    position, switch = 0, ""
    while position < len(code):
        token = _TOKEN.match(code, position)
        if token is None:
            return None
        position = token.end()
        if token["switch"] is not None:
            switch = token["switch"]
        elif not name:
            name = token["bare"] or ""
            if switch or not name:
                return None
        else:
            quoted: str | None = token["quoted"]
            arguments.append(_Argument(switch, token["bare"] if quoted is None else quoted))
            # Only the first text after a switch belongs to it.
            switch = ""
    return (name if is_program_bookmark(name) else name.upper()), arguments
