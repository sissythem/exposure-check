"""Decide which web and e-mail addresses in a document give a person or an organisation away.

A document can have hundreds of links, and most are its sources. One that holds
an account or leads to an organisation's storage is another matter.
"""

import re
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


# Browsers skip blanks and control characters, wherever in an address they are.
_SKIPPED: Final = re.compile(r"[\s\x00-\x1f\x7f]+")
_ESCAPED: Final = re.compile(r"%([0-7][0-9A-Fa-f])")
# An address can hold another, encoded once more. No program was seen to go deeper than two.
_MAX_DECODING: Final = 5
_WEB: Final = re.compile(r"https?:", re.IGNORECASE)
_EMAIL: Final = re.compile(r"mailto:", re.IGNORECASE)
_HOST: Final = re.compile(r"https?:[/\\]*([^/\\?#&\"'<>]*)", re.IGNORECASE)

# SharePoint, also in the national clouds of the United States, China and Germany, and OneDrive.
_STORAGE: Final = re.compile(
    r"(?:.*\.)?(?:sharepoint\.(?:com|us|cn|de)|sharepoint-(?:df\.com|mil\.us)"
    r"|onedrive\.live\.com|onedrive\.com|1drv\.(?:ms|com)|docs\.live\.net|storage\.live\.com)",
    re.IGNORECASE,
)


def meaning_of_link(address: str) -> LinkMeaning:
    """What the address behind a link is."""
    compact = _SKIPPED.sub("", address)
    if _EMAIL.match(compact):
        return LinkMeaning.EMAIL
    if not _WEB.match(compact):
        return LinkMeaning.OTHER
    return LinkMeaning.ACCOUNT if holds_an_account(compact) else LinkMeaning.WEB


def holds_an_account(text: str) -> bool:
    """Whether a text has an "@" in it, or an address in SharePoint or OneDrive.

    Outlook and other programs put one address inside another, so every address counts.
    """
    decoded = _decoded(_SKIPPED.sub("", text))
    return "@" in decoded or any(
        _STORAGE.fullmatch(_name_of(host)) for host in _HOST.findall(decoded)
    )


def _name_of(host: str) -> str:
    """The name in a host, without its port and the dot that may end it."""
    return host.partition(":")[0].rstrip(".")


def _decoded(text: str) -> str:
    for _ in range(_MAX_DECODING):
        decoded = _ESCAPED.sub(lambda match: chr(int(match[1], 16)), text)
        if decoded == text:
            break
        text = decoded
    return text
