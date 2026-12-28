"""Decide which web and e-mail addresses in a document give a person or an organisation away.

A document can have hundreds of links, and most are its sources. One that holds
an account or leads to an organisation's storage is another matter.
"""

import re
import unicodedata
from enum import Enum, auto
from typing import Final


class LinkMeaning(Enum):
    EMAIL = auto()
    # A web address with an account in it, or in the storage of a person or an organisation.
    ACCOUNT = auto()
    # Any other web address.
    WEB = auto()
    # No web or e-mail address, such as the path of a file.
    OTHER = auto()


# Browsers skip blanks, control characters and characters without a width, wherever they are.
_SKIPPED: Final = re.compile(r"[\s\x00-\x1f\x7f\u00ad\u200b-\u200d\u2060\ufeff]+")
_ESCAPED: Final = re.compile(r"(?:%[0-9A-Fa-f]{2})+")
# An address can hold another, encoded once more. No program was seen to go deeper than two.
_MAX_DECODING: Final = 5
_WEB: Final = re.compile(r"https?:", re.IGNORECASE)
_EMAIL: Final = re.compile(r"mailto:", re.IGNORECASE)
# What stands between the signs that end the name of a host.
_NAME: Final = re.compile(r"[^\s/\\?#&=:;,|!@\"'<>()\[\]{}]+")
# In Chinese and Japanese text. Browsers take it as the dot between two names.
_IDEOGRAPHIC_FULL_STOP: Final = "\u3002"

# SharePoint, also in the national clouds of the United States, China and Germany, where the name
# of the organisation stands in front, and OneDrive. Microsoft's Defender for Cloud Apps adds an
# ending of its own, with or without a region.
_STORAGE: Final = re.compile(
    r"(?:.+\.sharepoint(?:\.(?:com|us|cn|de)|-(?:df\.com|mil\.us))"
    r"|(?:.*\.)?(?:onedrive\.live\.com|onedrive\.com|1drv\.(?:ms|com)|docs\.live\.net"
    r"|storage\.live\.com))"
    r"(?:\.(?:[a-z0-9-]{1,12}\.)?mcas(?:\.ms|-gov\.us))?",
    re.IGNORECASE,
)


def meaning_of_link(address: str) -> LinkMeaning:
    """What the address behind a link is."""
    compact = _SKIPPED.sub("", _normalised(address))
    if _EMAIL.match(compact):
        return LinkMeaning.EMAIL
    if not _WEB.match(compact):
        return LinkMeaning.OTHER
    return LinkMeaning.ACCOUNT if holds_an_account(compact) else LinkMeaning.WEB


def holds_an_account(text: str) -> bool:
    """Whether a text has an "@" in it, or an address in SharePoint or OneDrive.

    Outlook and other programs put one address inside another, with or without its "https:", so
    every name counts. A blank can end a name, or be one that browsers skip.
    """
    decoded = _decoded(_normalised(text))
    return "@" in decoded or any(
        _STORAGE.fullmatch(name.rstrip("."))
        for variant in (decoded, _SKIPPED.sub("", decoded))
        for name in _NAME.findall(variant)
    )


def _normalised(text: str) -> str:
    """The usual form of each character: browsers read the full-width ones as the usual ones."""
    return unicodedata.normalize("NFKC", text).replace(_IDEOGRAPHIC_FULL_STOP, ".")


def _decoded(text: str) -> str:
    for _ in range(_MAX_DECODING):
        decoded = _normalised(_ESCAPED.sub(_unescaped, text))
        if decoded == text:
            break
        text = decoded
    return text


def _unescaped(escaped: re.Match[str]) -> str:
    return bytes.fromhex(escaped[0].replace("%", "")).decode(errors="replace")
