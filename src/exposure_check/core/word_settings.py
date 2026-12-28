"""What each setting of a Word document gives away.

The names are those of `CT_Settings` in ISO/IEC 29500-1 and of Microsoft's
[MS-DOCX]. A harmless setting must hold a value that Word gives it.
"""

import re
from collections.abc import Iterable
from typing import Final

from exposure_check.core.field_table import FileCategoryKey, containers, table, words

_K = FileCategoryKey


def _with(attribute: str, elements: str) -> list[str]:
    return [f"{element}@{attribute}" for element in elements.split()]


def _in_word(names: str) -> str:
    return " ".join(f"w:{name}" for name in names.split())


# Settings that are on or off, some with a value that says so.
_SWITCHES: Final = _in_word(
    "removePersonalInformation removeDateAndTime doNotDisplayPageBoundaries displayBackgroundShape"
    " printPostScriptOverText printFractionalCharacterWidth printFormsData embedTrueTypeFonts"
    " embedSystemFonts saveSubsetFonts saveFormsData mirrorMargins alignBordersAndEdges"
    " bordersDoNotSurroundHeader bordersDoNotSurroundFooter gutterAtTop hideSpellingErrors"
    " hideGrammaticalErrors formsDesign linkStyles trackRevisions doNotTrackMoves"
    " doNotTrackFormatting autoFormatOverride styleLockTheme styleLockQFSet autoHyphenation"
    " doNotHyphenateCaps showEnvelope evenAndOddHeaders bookFoldRevPrinting bookFoldPrinting"
    " doNotUseMarginsForDrawingGridOrigin doNotShadeFormData noPunctuationKerning printTwoOnOne"
    " strictFirstAndLastChars savePreviewPicture doNotValidateAgainstSchema saveInvalidXml"
    " ignoreMixedContent alwaysShowPlaceholderText doNotDemarcateInvalidXml saveXmlDataOnly"
    " useXSLTWhenSaving showXMLTags alwaysMergeEmptyNamespace updateFields"
    " doNotIncludeSubdocsInStats doNotAutoCompressPictures forceUpgrade doNotEmbedSmartTags"
    " uiCompat97To2003"
    # The mail merge.
    " linkToQuery doNotSuppressBlankLines mailAsAttachment viewMergedData fHdr dynamicAddress"
    # Compatibility with older versions.
    " useSingleBorderforContiguousCells wpJustification noTabHangInd noLeading spaceForUL"
    " noColumnBalance balanceSingleByteDoubleByteWidth noExtraLineSpacing"
    " doNotLeaveBackslashAlone ulTrailSpace doNotExpandShiftReturn spacingInWholePoints"
    " lineWrapLikeWord6 printBodyTextBeforeHeader printColBlack wpSpaceWidth showBreaksInFrames"
    " subFontBySize suppressBottomSpacing suppressTopSpacing suppressSpacingAtTopOfPage"
    " suppressTopSpacingWP suppressSpBfAfterPgBrk swapBordersFacingPages convMailMergeEsc"
    " truncateFontHeightsLikeWP6 mwSmallCaps usePrinterMetrics doNotSuppressParagraphBorders"
    " wrapTrailSpaces footnoteLayoutLikeWW8 shapeLayoutLikeWW8 alignTablesRowByRow"
    " forgetLastTabAlignment adjustLineHeightInTable autoSpaceLikeWord95 noSpaceRaiseLower"
    " doNotUseHTMLParagraphAutoSpacing layoutRawTableWidth layoutTableRowsApart"
    " useWord97LineBreakRules doNotBreakWrappedTables doNotSnapToGridInCell"
    " selectFldWithFirstOrLastChar applyBreakingRules doNotWrapTextWithPunct"
    " doNotUseEastAsianBreakRules useWord2002TableStyleRules growAutofit useFELayout"
    " useNormalStyleForList doNotUseIndentAsNumberingTabStop useAltKinsokuLineBreakRules"
    " allowSpaceOfSameStyleInTable doNotSuppressIndentation doNotAutofitConstrainedTables"
    " autofitToFirstFixedWidthCell underlineTabInNumList displayHangulFixedWidth"
    " splitPgBreakAndParaMark doNotVertAlignCellWithSp doNotBreakConstrainedForcedTable"
    " doNotVertAlignInTxbx useAnsiKerningPairs cachedColBalance"
)
_MORE_SWITCHES: Final = (
    "w15:chartTrackingRefBased w14:conflictMode w14:discardImageEditingData"
    " m:smallFrac m:dispDef m:wrapRight"
)
_NUMBERS: Final = (
    _in_word(
        "consecutiveHyphenLimit bookFoldPrintingSheets displayHorizontalDrawingGridEvery"
        " displayVerticalDrawingGridEvery activeRecord checkErrors colDelim column numStart"
    )
    + " w14:defaultImageDpi"
)
_LENGTHS: Final = (
    _in_word(
        "defaultTabStop hyphenationZone drawingGridHorizontalSpacing drawingGridVerticalSpacing"
        " drawingGridHorizontalOrigin drawingGridVerticalOrigin summaryLength"
    )
    + " m:lMargin m:rMargin m:preSp m:postSp m:interSp m:intraSp m:wrapIndent"
)
_WITH_A_VALUE: Final = (
    _in_word(
        "view zoom documentType stylePaneSortMethod stylePaneFormatFilter characterSpacingControl"
        " mainDocumentType dataType destination type pos numFmt numRestart decimalSymbol"
        " listSeparator noLineBreaksAfter noLineBreaksBefore lid"
        " rsidRoot rsid themeFontLang attachedSchema connectString query udl table"
        " addressFieldName mailSubject name mappedName clickAndTypeStyle defaultTableStyle"
    )
    + " w14:docId w15:docId m:mathFont m:brkBin m:brkBinSub m:defJc m:intLim m:naryLim"
)
_GROUPS: Final = (
    _in_word(
        "settings writeProtection activeWritingStyle proofState attachedTemplate mailMerge"
        " dataSource headerSource odso src fieldMapData recipientData revisionView"
        " documentProtection saveThroughXslt hdrShapeDefaults shapeDefaults footnotePr footnote"
        " endnotePr endnote compat compatSetting docVars docVar rsids clrSchemeMapping captions"
        " caption autoCaptions autoCaption readModeInkLockDown smartTagType"
    )
    + " m:mathPr sl:schemaLibrary sl:schema o:shapedefaults o:shapelayout o:idmap o:regrouptable"
    " o:entry o:rules o:r o:proxy o:colormru o:colormenu o:lock v:fill v:stroke v:shadow v:textbox"
)
_CONTAINERS, _CONTAINER_SHAPES = containers(
    f"{_SWITCHES} {_MORE_SWITCHES} {_NUMBERS} {_LENGTHS} {_WITH_A_VALUE} {_GROUPS}"
)

_ON_OFF: Final = r"0|1|true|false|on|off"
_VML_ON_OFF: Final = r"t|f|true|false"
_COLOUR: Final = (
    r"(?:#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?|none|black|white|silver|gray|maroon|red|purple"
    r"|fuchsia|green|lime|olive|yellow|navy|blue|teal|aqua|window|windowText)"
    r"(?: \[[0-9]{1,5}\])?"
)
_SCHEME_COLOUR: Final = r"dark[12]|light[12]|accent[1-6]|hyperlink|followedHyperlink"
# Two letters, or one of the languages with three that Windows knows. A free choice of letters for
# each part could spell a name.
_LANGUAGE_CODE: Final = (
    r"(?i:(?:[a-z]{2}|arn|chr|ckb|dsb|fil|gsw|haw|hsb|kok|moh|nso|prs|quc|qut|quz|sah|sma|smj|smn"
    r"|sms|syr|tzm)(?:-(?:Arab|Beng|Cans|Cher|Cyrl|Deva|Guru|Hans|Hant|Latn|Mong|Tfng))?"
    r"(?:-(?:[a-z]{2}|[0-9]{3}))?(?:_tradnl)?|x-none)"
)
_NUMBERING: Final = "|".join(
    sorted(
        words(
            "decimal upperRoman lowerRoman upperLetter lowerLetter ordinal cardinalText ordinalText"
            " hex chicago ideographDigital japaneseCounting aiueo iroha decimalFullWidth"
            " decimalHalfWidth japaneseLegal japaneseDigitalTenThousand decimalEnclosedCircle"
            " decimalFullWidth2 aiueoFullWidth irohaFullWidth decimalZero bullet ganada chosung"
            " decimalEnclosedFullstop decimalEnclosedParen decimalEnclosedCircleChinese"
            " ideographEnclosedCircle ideographTraditional ideographZodiac"
            " ideographZodiacTraditional taiwaneseCounting ideographLegalTraditional"
            " taiwaneseCountingThousand taiwaneseDigital chineseCounting chineseLegalSimplified"
            " chineseCountingThousand koreanDigital koreanCounting koreanLegal koreanDigital2"
            " vietnameseCounting russianLower russianUpper none numberInDash hebrew1 hebrew2"
            " arabicAlpha arabicAbjad hindiVowels hindiConsonants hindiNumbers hindiCounting"
            " thaiLetters thaiNumbers thaiCounting bahtText dollarText custom"
        )
    )
)
_RELATIONSHIP: Final = r"(?:rId|Id|rel|R)[0-9]{1,6}|R[0-9a-fA-F]{15,32}"

_SHAPES_OF_ONE: Final = {
    "w:view@val": r"none|print|outline|masterPages|normal|web",
    "w:zoom@val": r"none|fullPage|bestFit|textFit",
    "w:zoom@percent": r"[0-9]{1,4}%?",
    "w:activeWritingStyle@appName": r"MSWord|",
    "w:proofState@spelling": r"clean|dirty",
    "w:proofState@grammar": r"clean|dirty",
    "w:documentType@val": r"notSpecified|letter|eMail",
    "w:stylePaneSortMethod@val": r"name|priority|default|font|basedOn|type|000[0-5]",
    "w:stylePaneFormatFilter@val": r"[0-9A-Fa-f]{4}",
    "w:characterSpacingControl@val": r"doNotCompress|compressPunctuation(?:AndJapaneseKana)?",
    "w:documentProtection@edit": r"none|readOnly|comments|trackedChanges|forms",
    # Signs that a line may not start or end with. Japanese has letters among them: the small
    # ones and the signs that repeat a letter, with which no name can be written.
    "w:noLineBreaksAfter@val": r"[\W_]*",
    "w:noLineBreaksBefore@val": r"[\W_々〻ぁぃぅぇぉっゃゅょゎゕゖゝゞ"
    r"ァィゥェォッャュョヮヵヶーヽヾㇰ-ㇿｧ-ｰﾞﾟ]*",
    "w:noLineBreaksAfter@lang": _LANGUAGE_CODE,
    "w:noLineBreaksBefore@lang": _LANGUAGE_CODE,
    "w:decimalSymbol@val": r"[^\w\s]{0,3}",
    "w:listSeparator@val": r"[^\w\s]{0,3}",
    "w:themeFontLang@eastAsia": _LANGUAGE_CODE,
    "w:themeFontLang@bidi": _LANGUAGE_CODE,
    "w:compatSetting@name": r"compatibilityMode|overrideTableStyleFontSizeAndJustification"
    r"|enableOpenTypeFeatures|doNotFlipMirrorIndents|differentiateMultirowTableHeaders"
    r"|useWord2013TrackBottomHyphenation|allowHyphenationAtTrackBottom"
    r"|allowTextAfterFloatingTableBreak",
    "w:compatSetting@uri": r"http://schemas\.microsoft\.com/office/word",
    "w:compatSetting@val": r"[0-9]{1,4}|true|false",
    # The mail merge.
    "w:mainDocumentType@val": r"catalog|envelopes|mailingLabels|formLetters|email|fax",
    "w:dataType@val": r"textFile|database|spreadsheet|query|odbc|native",
    "w:destination@val": r"newDocument|printer|email|fax",
    "w:type@val": r"database|addressBook|document[12]|text|email|native|legacy|master|null"
    r"|dbColumn",
    "w:lid@val": _LANGUAGE_CODE,
    # Notes and captions.
    "w:pos@val": r"pageBottom|beneathText|sectEnd|docEnd",
    "w:numRestart@val": r"continuous|eachSect|eachPage",
    "w:numFmt@val": _NUMBERING,
    "w:numFmt@format": r"[0-9, .\-]{0,40}",
    "w:caption@numFmt": _NUMBERING,
    "w:caption@pos": r"above|below|left|right",
    "w:caption@sep": r"hyphen|period|colon|emDash|enDash",
    # How a password was turned into a number.
    "cryptProviderType": r"rsaAES|rsaFull|custom",
    "cryptAlgorithmClass": r"hash|custom",
    "cryptAlgorithmType": r"typeAny|custom",
    "cryptProvider": r"(?:Microsoft (?:(?:(?:Base|Enhanced)(?: DSS and Diffie-Hellman)?|Strong"
    r"|Base DSS|RSA SChannel|DH SChannel) Cryptographic Provider(?: v1\.0)?"
    r"|Enhanced RSA and AES Cryptographic Provider(?: \(Prototype\))?"
    r"|Base Smart Card Crypto Provider))?",
    "algorithmName": r"SHA-?(?:1|256|384|512)|MD[245]|RIPEMD-160|WHIRLPOOL",
    # Mathematics.
    "m:brkBin@val": r"before|after|repeat",
    "m:brkBinSub@val": r"--|-\+|\+-",
    "m:defJc@val": r"left|right|center|centerGroup",
    "m:intLim@val": r"subSup|undOvr",
    "m:naryLim@val": r"subSup|undOvr",
    # How shapes are drawn.
    "o:shapedefaults@style": r"(?:(?:mso-[a-z-]{2,30}|position|width|height|z-index"
    r"|v-text-anchor|margin-(?:left|top)):[a-z0-9.%-]{1,20};?)*",
    "o:idmap@data": r"[0-9]{1,6}(?:,[0-9]{1,6})*",
    "o:r@id": r"V:Rule[0-9]{1,5}",
    "o:r@type": r"arc|callout|connector|align",
    "o:r@how": r"top|middle|bottom|left|center|right",
    "o:r@idref": r"#?_x0000_s[0-9]{1,8}",
    "o:proxy@idref": r"#?_x0000_s[0-9]{1,8}",
    "o:proxy@start": r"t|f|",
    "o:proxy@end": r"t|f|",
    "o:colormru@colors": rf"{_COLOUR}(?:,{_COLOUR}){{0,20}}",
    "v:stroke@weight": r"[0-9.]{1,8}(?:pt|px|in|cm|mm)?",
    "v:textbox@inset": r"[0-9.,-]{0,40}(?:(?:pt|px|in|cm|mm),?[0-9.,-]{0,20}){0,4}",
}


def _compiled(names: Iterable[str], shape: str) -> dict[str, re.Pattern[str]]:
    return dict.fromkeys(names, re.compile(shape))


_PROTECTED: Final = ("w:documentProtection", "w:writeProtection")
_SECRETS: Final = " ".join(
    f"{element}@{name}"
    for element in _PROTECTED
    for name in ("hashValue", "saltValue", "hash", "salt")
)
_PROTECTION: Final = {
    f"{element}@{name}": re.compile(_SHAPES_OF_ONE[name])
    for element in _PROTECTED
    for name in _SHAPES_OF_ONE
    if ":" not in name
}
_PROTECTION_NUMBERS: Final = " ".join(
    f"{element}@{name}"
    for element in _PROTECTED
    for name in ("spinCount", "cryptSpinCount", "cryptAlgorithmSid")
)

_SHAPES: Final = (
    _compiled(_with("val", f"{_SWITCHES} {_MORE_SWITCHES}"), _ON_OFF)
    | _compiled(_with("val", _LENGTHS), r"-?[0-9]{1,6}(?:\.[0-9]{1,6})?(?:mm|cm|in|pt|pc|pi|%)?")
    | {name: re.compile(shape) for name, shape in _SHAPES_OF_ONE.items() if ":" in name}
    | _PROTECTION
    | _compiled(
        words(
            "w:writeProtection@recommended w:documentProtection@formatting "
            "w:documentProtection@enforcement w:activeWritingStyle@nlCheck "
            "w:activeWritingStyle@checkStyle w:revisionView@markup w:revisionView@comments "
            "w:revisionView@insDel w:revisionView@formatting w:revisionView@inkAnnotations "
            "w:caption@chapNum w:caption@noLabel w:readModeInkLockDown@actualPg"
        )
        | {
            f"w:stylePaneFormatFilter@{name}"
            for name in words(
                "allStyles customStyles latentStyles stylesInUse headingStyles numberingStyles "
                "tableStyles directFormattingOnRuns directFormattingOnParagraphs "
                "directFormattingOnNumbering directFormattingOnTables clearFormatting "
                "top3HeadingStyles visibleStyles alternateStyleNames"
            )
        },
        _ON_OFF,
    )
    | _compiled(
        {
            f"w:clrSchemeMapping@{name}"
            for name in words(
                "bg1 t1 bg2 t2 accent1 accent2 accent3 accent4 accent5 accent6 hyperlink "
                "followedHyperlink"
            )
        },
        _SCHEME_COLOUR,
    )
    | _compiled(["r:id"], _RELATIONSHIP)
    | _compiled(
        words("v:ext v:fill@ext v:stroke@ext v:shadow@ext v:textbox@ext"),
        r"edit|view|backwardCompatible",
    )
    | _compiled(
        words(
            "o:shapedefaults@fill o:shapedefaults@stroke o:shapedefaults@allowincell "
            "v:fill@on v:stroke@on v:shadow@on"
        ),
        _VML_ON_OFF,
    )
    | _compiled(
        words(
            "o:shapedefaults@fillcolor o:shapedefaults@strokecolor o:colormenu@fillcolor "
            "o:colormenu@strokecolor o:colormenu@shadowcolor o:colormenu@extrusioncolor "
            "v:fill@color v:stroke@color v:shadow@color"
        ),
        _COLOUR,
    )
)
# Each of these holds a number.
_OTHER_NUMBERS: Final = (
    f"{' '.join(_with('val', _NUMBERS))} {_PROTECTION_NUMBERS}"
    " w:activeWritingStyle@vendorID w:activeWritingStyle@dllVersion"
    " w:footnote@id w:endnote@id w:caption@heading"
    " w:readModeInkLockDown@w w:readModeInkLockDown@h w:readModeInkLockDown@fontSz"
    " o:shapedefaults@spidmax o:entry@new o:entry@old o:proxy@connectloc"
)

SETTING_FIELDS: Final = (
    _CONTAINERS
    | table(f"{_OTHER_NUMBERS} {' '.join(_SHAPES)}", {})
    | table(
        "",
        {
            _K.IDENTIFIER: f"w14:docId@val w15:docId@val {_SECRETS} w:saveThroughXslt@solutionID",
            # Where a mail merge takes its names and addresses from.
            _K.FILE_NAME: "w:connectString@val w:query@val w:udl@val w:table@val"
            " sl:schema@schemaLocation sl:schema@manifestLocation",
            _K.FREE_TEXT: "w:docVar@name w:docVar@val w:mailSubject@val w:addressFieldName@val"
            " w:name@val w:mappedName@val w:attachedSchema@val sl:schema@uri"
            " w:smartTagType@name w:smartTagType@namespaceuri w:smartTagType@url"
            " w:caption@name w:autoCaption@name w:autoCaption@caption m:mathFont@val"
            " w:clickAndTypeStyle@val w:defaultTableStyle@val",
        },
    )
)
SETTING_SHAPES: Final = _CONTAINER_SHAPES | _SHAPES
