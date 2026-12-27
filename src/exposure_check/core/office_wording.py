"""Plain English for what an inspector saw in an Office file, or in its ZIP, and did not read.

`wording.py` has the rules these sentences follow.
"""

from typing import Literal, assert_never

from exposure_check.core.file_read import MetadataKind, ReadGap

type ZipGap = Literal[
    ReadGap.UNLISTED_DATA,
    ReadGap.PARTS_DISAGREE,
    ReadGap.REPEATED_PART,
    ReadGap.ENCRYPTED_PART,
    ReadGap.UNKNOWN_COMPRESSION,
    ReadGap.TOO_MANY_PARTS,
    ReadGap.REFUSED_XML,
    ReadGap.MISSING_PART,
    ReadGap.UNREACHED_PART,
]
type DocumentGap = Literal[
    ReadGap.WORD_REVISIONS,
    ReadGap.BINARY_WORKBOOK,
    ReadGap.HIDDEN_PAGES,
    ReadGap.SPEAKER_NOTES,
    ReadGap.COPIED_DATA,
    ReadGap.DATA_CONNECTIONS,
    ReadGap.SHARED_HISTORY,
]
type AttachedGap = Literal[
    ReadGap.MEDIA,
    ReadGap.EMBEDDED_FILES,
    ReadGap.MACROS,
    ReadGap.CUSTOM_XML,
    ReadGap.ADD_IN_DATA,
    ReadGap.PRINTER_SETTINGS,
    ReadGap.SIGNATURES,
    ReadGap.SENSITIVITY_LABELS,
]


def office_gap_text(reason: ZipGap | DocumentGap | AttachedGap) -> str:
    """What an Office file holds that was seen and not read."""
    match reason:
        case ReadGap.WORD_REVISIONS:
            text = (
                "this version cannot look for tracked changes, comments, hidden text"
                " and document settings in Word files yet."
            )
        case ReadGap.BINARY_WORKBOOK:
            text = "its sheets are in Excel's binary form, which this version cannot read."
        case ReadGap.HIDDEN_PAGES:
            text = "it has hidden sheets or slides. Unhide them to see what they show."
        case ReadGap.SPEAKER_NOTES:
            text = "it has pages for speaker notes, which this version does not read."
        case ReadGap.COPIED_DATA:
            text = (
                "it keeps a copy of the data behind a pivot table or a filter,"
                " which can hold rows that no sheet shows. It was not read."
            )
        case ReadGap.DATA_CONNECTIONS:
            text = (
                "it has a connection to data in another place, or a copy of that data,"
                " which this version cannot read."
            )
        case ReadGap.SHARED_HISTORY:
            text = (
                "it has a history of who edited it, or tasks given to people,"
                " which this version cannot read."
            )
        case _:
            text = _attached_gap_text(reason)
    return text


def _attached_gap_text(reason: ZipGap | AttachedGap) -> str:
    """What is kept in the file beside the document."""
    match reason:
        case ReadGap.MEDIA:
            text = (
                "it holds pictures, sound or video, whose own metadata this version"
                " does not read inside Office files."
            )
        case ReadGap.EMBEDDED_FILES:
            text = "it holds other files, such as documents or fonts, which were not opened."
        case ReadGap.MACROS:
            text = "it has macros or controls, which this version cannot read."
        case ReadGap.CUSTOM_XML:
            text = "it has custom XML, which programs add and no page shows. It was not read."
        case ReadGap.ADD_IN_DATA:
            text = (
                "it has data from add-ins or changes to the menus, which this version cannot read."
            )
        case ReadGap.PRINTER_SETTINGS:
            text = (
                "it has printer settings, which can name a printer. This version cannot read them."
            )
        case ReadGap.SIGNATURES:
            text = "it has a digital signature, which can name who signed. It was not read."
        case ReadGap.SENSITIVITY_LABELS:
            text = (
                "it has sensitivity labels, which can point to an organisation. They were not read."
            )
        case _:
            text = _zip_gap_text(reason)
    return text


def _zip_gap_text(reason: ZipGap) -> str:
    """What is wrong with how the file is put together."""
    match reason:
        case ReadGap.UNLISTED_DATA:
            text = "it has data that belongs to none of its parts, which this version cannot read."
        case ReadGap.PARTS_DISAGREE:
            text = (
                "its list of parts does not agree with the parts themselves,"
                " so another program may show something else."
            )
        case ReadGap.REPEATED_PART:
            text = "two of its parts have one name, and programs differ in which one they show."
        case ReadGap.ENCRYPTED_PART:
            text = "a part of it is encrypted, so it could not be read."
        case ReadGap.UNKNOWN_COMPRESSION:
            text = (
                "a part of it is compressed in a way that Office does not use, so it was not read."
            )
        case ReadGap.TOO_MANY_PARTS:
            text = "it has more parts than this version reads, so the rest were not read."
        case ReadGap.REFUSED_XML:
            text = "a part of it has a document type, which can hide text, so it was not read."
        case ReadGap.MISSING_PART:
            text = "it refers to a part that is not in the file."
        case ReadGap.UNREACHED_PART:
            text = (
                "it has a part that nothing in the document leads to,"
                " such as a page left over from an earlier version."
            )
        case _:
            assert_never(reason)
    return text


type OfficeKind = Literal[
    MetadataKind.OFFICE_PROPERTY,
    MetadataKind.CUSTOM_PROPERTY,
    MetadataKind.COMMENT,
    MetadataKind.WORKBOOK,
    MetadataKind.SHEET,
    MetadataKind.PRESENTATION,
    MetadataKind.LINK,
    MetadataKind.PART,
    MetadataKind.PACKAGE,
    MetadataKind.ZIP,
]


def office_kind_name(kind: OfficeKind) -> str:
    match kind:
        case MetadataKind.OFFICE_PROPERTY:
            name = "Property"
        case MetadataKind.CUSTOM_PROPERTY:
            name = "Custom property"
        case MetadataKind.COMMENT:
            name = "Comment"
        case MetadataKind.WORKBOOK:
            name = "Workbook"
        case MetadataKind.SHEET:
            name = "Sheet"
        case MetadataKind.PRESENTATION:
            name = "Presentation"
        case MetadataKind.LINK:
            name = "Link"
        case MetadataKind.PART:
            name = "Part"
        case MetadataKind.PACKAGE:
            name = "Package"
        case MetadataKind.ZIP:
            name = "ZIP"
        case _:
            assert_never(kind)
    return name
