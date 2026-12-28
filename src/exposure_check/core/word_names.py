"""Names and texts that Word and other programs write into a document by themselves.

A bookmark, a form field or a caption label that a user named can be the
message. So each shape here is as narrow as the names that programs make.
"""

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from exposure_check.core.field_table import words

# The bookmarks that programs make, by what each is for.
BOOKMARK_SHAPES: Final[Mapping[str, re.Pattern[str]]] = MappingProxyType(
    {
        name: re.compile(shape)
        for name, shape in {
            # Word.
            "the last place edited": r"_GoBack",
            "the top of the page": r"_top",
            "contents, references and links": r"_(?:Toc|TOC_|Ref|Hlk|Hlt|MON_)[0-9]{1,10}",
            "pasted text": r"OLE_LINK[0-9]{1,3}",
            "pictures of a list": r"_PictureBullets",
            "an e-mail": r"_Mail(?:AutoSig|Original|EndCompose)",
            "notes": r"_(?:ftn|edn)(?:ref)?[0-9]{1,4}",
            "comments on a web page": r"_mso(?:anchor|com)_[0-9]{1,4}",
            "compared versions": r"_DV_[MCX][0-9]{1,5}",
            "a numbered bookmark": r"_?bookmark[0-9]{1,4}",
            # Google Docs.
            "a heading of Google": r"_heading=h\.[a-z0-9]{6,14}",
            "a bookmark of Google": r"_?bookmark=(?:id|kix)\.[a-z0-9]{6,14}",
            "a long number of Google": r"_[1-4][a-z0-9]{6}",
            # Six letters and digits. Without a digit or a vowel among them, few are a name.
            "a short number of Google": (
                r"_(?:(?=[a-z]*[0-9])[a-z0-9]{6}|[bcdfghjklmnpqrstvwxz]{6})"
            ),
            "text pasted from Google": (
                r"docs-internal-guid-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
            ),
            # LibreOffice.
            "a mark of LibreOffice": (
                r"__(?:RefHeading|DdeLink|RefNumPara|UnoMark|Fieldmark)__"
                r"(?:_Toc)?[0-9]{1,10}_[0-9]{1,10}"
            ),
            "text moved in LibreOffice": r"move[0-9]{4,12}",
        }.items()
    }
)
_BOOKMARK: Final = re.compile("|".join(shape.pattern for shape in BOOKMARK_SHAPES.values()))
_FORM_FIELD: Final = re.compile(
    # What Word calls a new form field, in English and German, and LibreOffice in English.
    r"(?:Text|Check|Dropdown|Kontrollkästchen)[0-9]{1,4}",
    re.IGNORECASE,
)

# Labels of captions, in the languages whose Word we know them from.
CAPTION_LABELS: Final = words(
    "Figure Table Equation Illustration Drawing Text Listing Εικόνα Πίνακας Εξίσωση Σχήμα "
    "Abbildung Tabelle Formel Gleichung Figura Tabla Ecuación Ilustración Tabela Equação "
    "Tabella Equazione Tableau Équation Figuur Tabel Vergelijking Figur Tabell Ekvation "
    "Likning Ligning Rysunek Równanie Рисунок Таблица Формула 図 表 数式 图 公式 "
    # Finnish, Estonian, Czech, Slovak, Hungarian, Turkish, Romanian, Catalan.
    "Kuva Kuvio Taulukko Yhtälö Kaava Joonis Obrázek Tabulka Rovnice Obrázok Tabuľka Rovnica "
    "Ábra ábra Táblázat táblázat Egyenlet egyenlet Şekil Tablo Denklem Ecuație Ecuaţie Taula "
    # Slovenian, Croatian, Serbian, Bulgarian, Ukrainian.
    "Equació Slika Tablica Enačba Jednadžba Слика Табела Фигура Уравнение Таблиця Рівняння "
    # Chinese in Taiwan, Korean, Vietnamese, Indonesian, Hebrew, Arabic.
    "圖 方程式 그림 표 수식 Hình Bảng Gambar Persamaan איור טבלה شكل جدول"
)

_SMART_TAGS: Final = words(
    "PersonName place City State country-region address Street date time PlaceName PlaceType "
    "PostalCode metricconverter stockticker phone chmetcnv chsdate tcsc"
)
_SMART_TAG_ATTRIBUTES: Final = words(
    "ProductID Year Month Day Hour Minute Second ls trans IsLunarDate IsROCDate UnitName "
    "SourceValue HasSpace Negative NumberType TCSC w:st"
)
_OFFICE_ADDRESS: Final = (
    r"(?:https?://schemas\.(?:openxmlformats\.org|microsoft\.com)/[A-Za-z0-9/._-]{0,120}"
    r"|https?://purl\.(?:org|oclc\.org)/(?:dc|ooxml)/[A-Za-z0-9/._-]{0,80})"
)
_DOCUMENT_PROPERTIES: Final = (
    "coreProperties|Properties|CoverPageProperties|creator|title|subject|keywords|description"
    "|category|contentStatus|Company|Manager|Abstract|PublishDate|CompanyAddress|CompanyPhone"
    "|CompanyFax|CompanyEmail"
)

# Word's own names for the parts of an address in a mail merge.
_ADDRESS_FIELDS: Final = frozenset(
    {
        "Unique Identifier",
        "Courtesy Title",
        "First Name",
        "Middle Name",
        "Last Name",
        "Suffix",
        "Nickname",
        "Job Title",
        "Company",
        "Address 1",
        "Address 2",
        "City",
        "State",
        "Postal Code",
        "Country or Region",
        "Business Phone",
        "Business Fax",
        "Home Phone",
        "Home Fax",
        "E-mail Address",
        "Web Page",
        "Department",
    }
)

# What a content control shows until someone types in it. Word keeps each as a building block.
_PLACEHOLDERS: Final = frozenset(
    {
        "Click or tap here to enter text.",
        "Click here to enter text.",
        "Click or tap to enter a date.",
        "Click here to enter a date.",
        "Choose an item.",
        "Choose a building block.",
        "Enter any content that you want to repeat, including other content controls."
        " You can also insert this control around table rows in order to repeat parts of a table.",
    }
)


def _one_of(names: frozenset[str]) -> re.Pattern[str]:
    return re.compile("|".join(re.escape(name) for name in sorted(names)))


# What a program writes by itself in a field that otherwise holds what a user typed.
_WRITTEN_BY_PROGRAMS: Final[Mapping[str, re.Pattern[str]]] = MappingProxyType(
    {
        **dict.fromkeys(
            words(
                "w:bookmarkStart@name w:moveFromRangeStart@name w:moveToRangeStart@name "
                "w:hyperlink@anchor"
            ),
            re.compile(f"(?:{_BOOKMARK.pattern})|(?i:{_FORM_FIELD.pattern})"),
        ),
        "w:ffData/w:name@val": _FORM_FIELD,
        "w:tag@val": re.compile(r"goog_rdk_[0-9]{1,6}"),
        # LibreOffice and Word write the text that stands for no choice.
        "w:listItem@displayText": re.compile(r"Choose an item\."),
        "w:listItem@value": re.compile(r"Choose an item\."),
        "w:textInput/w:format@val": re.compile(
            r"(?i:uppercase|lowercase|first capital|title case)"
        ),
        "w:docPart@val": re.compile(r"DefaultPlaceholder_-?[0-9]{1,12}|[0-9A-F]{32}"),
        "w:docPartPr/w:name@val": re.compile(r"DefaultPlaceholder_-?[0-9]{1,12}|[0-9A-F]{32}"),
        "w:category/w:name@val": re.compile(r"General"),
        "w:docPartCategory@val": re.compile(r"General|Built-In"),
        "w:smartTag@element": _one_of(_SMART_TAGS),
        "w:smartTag@uri": re.compile(
            r"urn:schemas-microsoft-com:office:(?:smarttags|cs:smarttags)"
            r"|schemas-(?:tilde-lv|accountants|workshare)[a-z./-]{0,40}"
        ),
        "w:attr@name": _one_of(_SMART_TAG_ATTRIBUTES),
        # Numbers and truth values that Word takes from a date or a measure in the text.
        "w:attr@val": re.compile(r"[0-9]{1,4}|True|False"),
        "w:hyperlink@tgtFrame": re.compile(r"_?(?:blank|top|self|parent|new)", re.IGNORECASE),
        **dict.fromkeys(
            words("w:dataBinding@prefixMappings w15:dataBinding@prefixMappings"),
            re.compile(rf"(?:\s*xmlns:ns[0-9]{{1,3}}=(?P<q>['\"]){_OFFICE_ADDRESS}(?P=q))*\s*"),
        ),
        **dict.fromkeys(
            words("w:dataBinding@xpath w15:dataBinding@xpath"),
            re.compile(rf"(?:/ns[0-9]{{1,3}}:(?:{_DOCUMENT_PROPERTIES})(?:\[1\])?){{1,3}}/?"),
        ),
        # In the settings.
        "w:attachedSchema@val": re.compile(_OFFICE_ADDRESS),
        "sl:schema@uri": re.compile(_OFFICE_ADDRESS),
        "w:smartTagType@name": _one_of(_SMART_TAGS),
        "w:smartTagType@namespaceuri": re.compile(
            r"urn:schemas-microsoft-com:office:(?:smarttags|cs:smarttags)"
        ),
        "w:smartTagType@url": re.compile(r"http://www\.(?:microsoft|5iantlavalamp)\.com/?"),
        "w:mappedName@val": _one_of(_ADDRESS_FIELDS),
        "w:caption@name": _one_of(CAPTION_LABELS),
        "w:autoCaption@caption": _one_of(CAPTION_LABELS),
        "w:autoCaption@name": re.compile(
            r"(?:Word|Excel|PowerPoint|Equation|MSGraph|Visio|Package|PBrush|Paint|AcroExch)"
            r"(?:\.[A-Za-z]{3,20})?(?:\.[0-9]{1,2})?"
        ),
        **dict.fromkeys(
            words("w:clickAndTypeStyle@val w:defaultTableStyle@val"),
            re.compile(r"Normal|BodyText|TableNormal|TableGrid"),
        ),
        "m:mathFont@val": re.compile(r"(?:Cambria|Latin Modern|STIX Two|XITS) Math"),
    }
)


def is_program_bookmark(name: str) -> bool:
    """Whether a program gives a bookmark this name by itself."""
    return _BOOKMARK.fullmatch(name) is not None


def is_written_by_programs(field: str, value: str) -> bool:
    """Whether a program writes this value into this field by itself."""
    shape = _WRITTEN_BY_PROGRAMS.get(field)
    return shape is not None and shape.fullmatch(value.strip()) is not None


def is_placeholder(text: str) -> bool:
    """Whether a building block has only the text that Word puts in an empty content control."""
    return text.strip() in _PLACEHOLDERS
