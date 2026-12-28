"""Builds invented Word files: small ones for one detail, and a whole one as Word 365 writes it.

Run as a program, it writes the document in examples/ again:
`uv run --locked python tests/adapters/word_files.py examples/minutes.docx`
"""

import sys
from pathlib import Path
from typing import Final

from office_files import (
    DOCUMENT,
    MICROSOFT,
    OPEN_XML,
    OWNER,
    VND,
    Package,
    with_app,
    with_core,
    word,
    xml,
)

AUTHOR: Final = "Mabel Tansy"
WHEN: Final = "2026-12-21T16:05:00Z"
CHANGE: Final = f'w:id="7" w:author="{OWNER}" w:date="{WHEN}"'

_WORD_TYPE: Final = f"{VND}wordprocessingml."
# The name, type and relationship of each part, by its first element.
_PARTS: Final = {
    "w:settings": ("settings", f"{OPEN_XML}settings"),
    "w:styles": ("styles", f"{OPEN_XML}styles"),
    "w:numbering": ("numbering", f"{OPEN_XML}numbering"),
    "w:fonts": ("fontTable", f"{OPEN_XML}fontTable"),
    "w:webSettings": ("webSettings", f"{OPEN_XML}webSettings"),
    "w:hdr": ("header", f"{OPEN_XML}header"),
    "w:ftr": ("footer", f"{OPEN_XML}footer"),
    "w:footnotes": ("footnotes", f"{OPEN_XML}footnotes"),
    "w:endnotes": ("endnotes", f"{OPEN_XML}endnotes"),
    "w:comments": ("comments", f"{OPEN_XML}comments"),
    "w:glossaryDocument": ("document.glossary", f"{OPEN_XML}glossaryDocument"),
    "w15:commentsEx": ("commentsExtended", f"{MICROSOFT}2011/relationships/commentsExtended"),
    "w16cid:commentsIds": ("commentsIds", f"{MICROSOFT}2016/09/relationships/commentsIds"),
    "w16cex:commentsExtensible": (
        "commentsExtensible",
        f"{MICROSOFT}2018/08/relationships/commentsExtensible",
    ),
    "w15:people": ("people", f"{MICROSOFT}2011/relationships/people"),
}


def with_part(
    package: Package, root: str, content: str, *, folder: str = "word", source: str = DOCUMENT
) -> Package:
    """Add the part that starts with this element, under the name Word gives it."""
    kind, relationship = _PARTS[root]
    name = f"{folder}/{kind}.xml"
    if root == "w:glossaryDocument":
        name = "word/glossary/document.xml"
    elif root in {"w:hdr", "w:ftr"}:
        name = f"{folder}/{kind}1.xml"
    return package.add(
        name,
        xml(f"<{root}>{content}</{root}>"),
        f"{_WORD_TYPE}{kind}+xml",
        by=relationship,
        source=source,
    )


def in_strict_form(package: Package) -> Package:
    """The same file as Word writes it as a "Strict Open XML Document"."""
    usual, strict = b"http://schemas.openxmlformats.org/", b"http://purl.oclc.org/ooxml/"
    for name, data in package.parts.items():
        strict_data = data
        for path in (b"officeDocument", b"wordprocessingml", b"drawingml", b"schemaLibrary"):
            strict_data = strict_data.replace(usual + path + b"/2006/", strict + path + b"/")
        package.parts[name] = strict_data
    return package


# --- Text ---


def paragraph(*runs: str, properties: str = "") -> str:
    settings = f"<w:pPr>{properties}</w:pPr>" if properties else ""
    return f"<w:p>{settings}{''.join(runs)}</w:p>"


def run(text: str, properties: str = "") -> str:
    settings = f"<w:rPr>{properties}</w:rPr>" if properties else ""
    return f'<w:r>{settings}<w:t xml:space="preserve">{text}</w:t></w:r>'


def deleted(text: str, change: str = CHANGE) -> str:
    text_element = f'<w:delText xml:space="preserve">{text}</w:delText>'
    return f"<w:del {change}><w:r>{text_element}</w:r></w:del>"


def field_code(*codes: str, result: str = "") -> str:
    """A field whose code is split over runs, as Word splits it."""
    mark = '<w:r><w:fldChar w:fldCharType="{}"/></w:r>'
    texts = "".join(
        f'<w:r><w:instrText xml:space="preserve">{code}</w:instrText></w:r>' for code in codes
    )
    return mark.format("begin") + texts + mark.format("separate") + result + mark.format("end")


def table(*cells: str, properties: str = "") -> str:
    rows = "".join(f"<w:tr><w:tc><w:tcPr/>{cell}</w:tc></w:tr>" for cell in cells)
    return f"<w:tbl><w:tblPr>{properties}</w:tblPr>{rows}</w:tbl>"


def text_box(content: str, properties: str = "") -> str:
    """A run with a text box, which Word writes twice: for new programs and for old ones."""
    box = f"<w:txbxContent>{content}</w:txbxContent>"
    return (
        f"<w:r><w:rPr>{properties}</w:rPr><mc:AlternateContent>"
        f'<mc:Choice Requires="wps"><w:drawing><wps:txbx>{box}</wps:txbx></w:drawing></mc:Choice>'
        f"<mc:Fallback><w:pict><v:shape><v:textbox>{box}</v:textbox></v:shape></w:pict>"
        "</mc:Fallback></mc:AlternateContent></w:r>"
    )


# --- An ordinary file of Word 365, with nobody's name in it ---

_SETTINGS_365: Final = (
    '<w:zoom w:percent="100"/><w:proofState w:spelling="clean" w:grammar="clean"/>'
    '<w:stylePaneFormatFilter w:val="3F01" w:allStyles="1"'
    ' w:customStyles="0" w:latentStyles="0" w:stylesInUse="0" w:headingStyles="0"'
    ' w:numberingStyles="0" w:tableStyles="0" w:directFormattingOnRuns="1"'
    ' w:directFormattingOnParagraphs="1" w:directFormattingOnNumbering="1"'
    ' w:directFormattingOnTables="1" w:clearFormatting="1" w:top3HeadingStyles="1"'
    ' w:visibleStyles="0" w:alternateStyleNames="0"/><w:defaultTabStop w:val="720"/>'
    '<w:characterSpacingControl w:val="doNotCompress"/>'
    '<w:hdrShapeDefaults><o:shapedefaults v:ext="edit" spidmax="2050"/></w:hdrShapeDefaults>'
    '<w:footnotePr><w:footnote w:id="-1"/><w:footnote w:id="0"/></w:footnotePr>'
    '<w:endnotePr><w:endnote w:id="-1"/><w:endnote w:id="0"/></w:endnotePr><w:compat>'
    + "".join(
        f'<w:compatSetting w:name="{name}" w:uri="http://schemas.microsoft.com/office/word"'
        f' w:val="{value}"/>'
        for name, value in {
            "compatibilityMode": 15,
            "overrideTableStyleFontSizeAndJustification": 1,
            "enableOpenTypeFeatures": 1,
            "doNotFlipMirrorIndents": 1,
            "differentiateMultirowTableHeaders": 1,
            "useWord2013TrackBottomHyphenation": 0,
        }.items()
    )
    + '</w:compat><w:rsids><w:rsidRoot w:val="00A77B3E"/><w:rsid w:val="00116D3C"/>'
    '<w:rsid w:val="00A77B3E"/></w:rsids><m:mathPr><m:mathFont m:val="Cambria Math"/>'
    '<m:brkBin m:val="before"/><m:brkBinSub m:val="--"/><m:smallFrac m:val="0"/><m:dispDef/>'
    '<m:lMargin m:val="0"/><m:rMargin m:val="0"/><m:defJc m:val="centerGroup"/>'
    '<m:wrapIndent m:val="1440"/><m:intLim m:val="subSup"/><m:naryLim m:val="undOvr"/>'
    '</m:mathPr><w:themeFontLang w:val="en-GB" w:eastAsia="ja-JP" w:bidi="ar-SA"/>'
    '<w:clrSchemeMapping w:bg1="light1" w:t1="dark1" w:bg2="light2" w:t2="dark2"'
    ' w:accent1="accent1" w:accent2="accent2" w:accent3="accent3" w:accent4="accent4"'
    ' w:accent5="accent5" w:accent6="accent6" w:hyperlink="hyperlink"'
    ' w:followedHyperlink="followedHyperlink"/><w:shapeDefaults>'
    '<o:shapedefaults v:ext="edit" spidmax="2050"/><o:shapelayout v:ext="edit">'
    '<o:idmap v:ext="edit" data="2"/></o:shapelayout></w:shapeDefaults>'
    '<w:decimalSymbol w:val="."/><w:listSeparator w:val=","/>'
    '<w14:docId w14:val="5C2D6A10"/><w15:chartTrackingRefBased/>'
    '<w15:docId w15:val="{7D0E4B52-3C1F-4E88-9A66-0B1C2D3E4F50}"/>'
)
_STYLES_365: Final = (
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:asciiTheme="minorHAnsi"'
    ' w:eastAsiaTheme="minorEastAsia" w:hAnsiTheme="minorHAnsi" w:cstheme="minorBidi"/>'
    '<w:kern w:val="2"/><w:sz w:val="24"/><w:szCs w:val="24"/>'
    '<w:lang w:val="en-GB" w:eastAsia="ja-JP" w:bidi="ar-SA"/>'
    '<w14:ligatures w14:val="standardContextual"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="278" w:lineRule="auto"/></w:pPr>'
    '</w:pPrDefault></w:docDefaults><w:latentStyles w:defLockedState="0" w:count="376">'
    '<w:lsdException w:name="Normal" w:uiPriority="0" w:qFormat="1"/></w:latentStyles>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
    '<w:qFormat/></w:style><w:style w:type="paragraph" w:styleId="Heading1">'
    '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
    '<w:link w:val="Heading1Char"/><w:uiPriority w:val="9"/><w:rsid w:val="00A77B3E"/>'
    '<w:pPr><w:keepNext/><w:outlineLvl w:val="0"/></w:pPr></w:style>'
    '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont">'
    '<w:name w:val="Default Paragraph Font"/><w:semiHidden/></w:style>'
    '<w:style w:type="table" w:default="1" w:styleId="TableNormal">'
    '<w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/></w:tblPr></w:style>'
    '<w:style w:type="numbering" w:default="1" w:styleId="NoList"><w:name w:val="No List"/>'
    "</w:style>"
    '<w:style w:type="character" w:styleId="PlaceholderText"><w:name w:val="Placeholder Text"/>'
    '<w:basedOn w:val="DefaultParagraphFont"/><w:rPr><w:color w:val="666666"/></w:rPr></w:style>'
)
_SAVED: Final = (
    'w14:paraId="1F2E3D4C" w14:textId="77777777" w:rsidR="00116D3C" w:rsidRDefault="00A77B3E"'
)
_CONTENTS_365: Final = (
    '<w:sdt><w:sdtPr><w:id w:val="-1384718243"/><w:docPartObj>'
    '<w:docPartGallery w:val="Table of Contents"/><w:docPartUnique/></w:docPartObj></w:sdtPr>'
    "<w:sdtContent>"
    + paragraph(
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve">'
        ' TOC \\o "1-3" \\h \\z \\u </w:instrText></w:r><w:r><w:fldChar'
        ' w:fldCharType="separate"/></w:r><w:hyperlink w:anchor="_Toc216812345" w:history="1">',
        run("The bridge", '<w:rStyle w:val="Hyperlink"/><w:noProof/>'),
        "<w:r><w:rPr><w:webHidden/></w:rPr><w:tab/></w:r>",
        field_code(" PAGEREF _Toc216812345 ", "\\h ", result=run("1", "<w:webHidden/>")),
        "</w:hyperlink>",
        properties='<w:pStyle w:val="TOC1"/><w:tabs><w:tab w:val="right" w:pos="9016"/></w:tabs>',
    )
    + paragraph('<w:r><w:fldChar w:fldCharType="end"/></w:r>')
    + "</w:sdtContent></w:sdt>"
)
_CONTROL_365: Final = (
    '<w:sdt><w:sdtPr><w:id w:val="1204833"/><w:placeholder>'
    '<w:docPart w:val="DefaultPlaceholder_-1854013440"/></w:placeholder><w:showingPlcHdr/>'
    '<w15:appearance w15:val="hidden"/><w:text/></w:sdtPr><w:sdtContent>'
    + run("Click or tap here to enter text.", '<w:rStyle w:val="PlaceholderText"/>')
    + "</w:sdtContent></w:sdt>"
)
_BODY_365: Final = (
    _CONTENTS_365 + f'<w:p {_SAVED}><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
    '<w:bookmarkStart w:id="0" w:name="_Toc216812345"/>'
    + run("The bridge")
    + '<w:bookmarkEnd w:id="0"/></w:p>'
    + f'<w:p {_SAVED}><w:bookmarkStart w:id="1" w:name="_GoBack"/><w:bookmarkEnd w:id="1"/>'
    '<w:proofErr w:type="spellStart"/>'
    + run("Quornshire")
    + '<w:proofErr w:type="spellEnd"/><w:r><w:lastRenderedPageBreak/><w:t> is old.</w:t></w:r>'
    '<w:hyperlink r:id="rId900" w:history="1">'
    + run("The report")
    + "</w:hyperlink></w:p>"
    + paragraph(_CONTROL_365)
    + paragraph(
        run("Figure "), field_code(" SEQ Figure \\* ARABIC ", result=run("1", "<w:noProof/>"))
    )
    + '<w:sectPr w:rsidR="00116D3C"><w:footerReference w:type="default" r:id="rId8"/>'
    '<w:pgSz w:w="11906" w:h="16838"/><w:cols w:space="708"/><w:docGrid w:linePitch="360"/>'
    "</w:sectPr>"
)
_BLOCK_365: Final = (
    '<w:docParts><w:docPart><w:docPartPr><w:name w:val="DefaultPlaceholder_-1854013440"/>'
    '<w:category><w:name w:val="General"/><w:gallery w:val="placeholder"/></w:category>'
    '<w:types><w:type w:val="bbPlcHdr"/></w:types><w:behaviors><w:behavior w:val="content"/>'
    '</w:behaviors><w:guid w:val="{3B0C1D2E-4F50-4A61-8B72-93A4B5C6D7E8}"/></w:docPartPr>'
    "<w:docPartBody>"
    + paragraph(run("Click or tap here to enter text.", '<w:rStyle w:val="PlaceholderText"/>'))
    + "</w:docPartBody></w:docPart></w:docParts>"
)
_SEPARATORS: Final = (
    '<{0} w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></{0}>'
    '<{0} w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p>'
    "</{0}>"
)


def word_365() -> Package:
    """A document as Word 365 saves it, with contents, a footer, a control and a link."""
    package = word(_BODY_365)
    package.link(
        f"{OPEN_XML}hyperlink",
        "https://quornshire.example/report?page=2#costs",
        source=DOCUMENT,
        mode="External",
        link_id="rId900",
    )
    for root, content in {
        "w:settings": _SETTINGS_365,
        "w:styles": _STYLES_365,
        "w:fonts": '<w:font w:name="Aptos"><w:panose1 w:val="020B0004020202020204"/>'
        '<w:charset w:val="00"/><w:family w:val="swiss"/><w:pitch w:val="variable"/>'
        '<w:sig w:usb0="20000287" w:usb1="00000003" w:usb2="00000000" w:usb3="00000000"'
        ' w:csb0="0000019F" w:csb1="00000000"/></w:font>',
        "w:webSettings": '<w:optimizeForBrowser/><w:allowPNG/><w:divs><w:div w:id="85"><w:bodyDiv'
        ' w:val="1"/></w:div></w:divs>',
        "w:numbering": '<w:abstractNum w:abstractNumId="0" w15:restartNumberingAfterBreak="0">'
        '<w:nsid w:val="0A1B2C3D"/><w:multiLevelType w:val="hybridMultilevel"/>'
        '<w:tmpl w:val="4E5F6071"/><w:lvl w:ilvl="0" w:tplc="08090001"><w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/><w:lvlText w:val="\uf0b7"/><w:rPr><w:rFonts w:ascii="Symbol"'
        ' w:hAnsi="Symbol" w:hint="default"/></w:rPr></w:lvl></w:abstractNum>',
        "w:ftr": paragraph(
            field_code(" PAGE   \\* MERGEFORMAT ", result=run("2")),
            properties='<w:pStyle w:val="Footer"/>',
        ),
        "w:footnotes": _SEPARATORS.format("w:footnote"),
        "w:endnotes": _SEPARATORS.format("w:endnote"),
        "w:glossaryDocument": _BLOCK_365,
    }.items():
        with_part(package, root, content)
    glossary = "word/glossary/document.xml"
    with_part(package, "w:styles", _STYLES_365, folder="word/glossary", source=glossary)
    return with_part(package, "w:settings", _SETTINGS_365, folder="word/glossary", source=glossary)


# --- The document in examples/ ---

_INITIALS: Final = "MT"
_NEXT_DAY: Final = "2026-12-22T09:12:00Z"
_THE_COMMENT: Final = "3C4D5E6F"


def example_document() -> bytes:
    """The document in examples/: invented minutes, with what Word leaves in such a file."""
    by_author = f'w:author="{AUTHOR}" w:date="{_NEXT_DAY}" w16du:dateUtc="2026-12-22T07:12:00Z"'
    package = word(
        paragraph(
            run("Minutes, Quornshire Bridges Office"), properties='<w:pStyle w:val="Heading1"/>'
        )
        + '<w:p w:rsidR="00B41C07" w:rsidRDefault="005A2E91">'
        + run("The inspection of the viaduct was ")
        + f"<w:ins {CHANGE}>{run('postponed')}</w:ins>"
        + deleted("cancelled after Ida Fennel asked about the bolts")
        + '<w:commentRangeStart w:id="0"/>'
        + run(".")
        + '<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r></w:p>'
        + paragraph(
            f'<w:moveFromRangeStart w:id="3" {by_author} w:name="move216812345"/>'
            f'<w:moveFrom w:id="4" {by_author}>{run("The report is due in January.")}</w:moveFrom>'
            '<w:moveFromRangeEnd w:id="3"/>'
        )
        + paragraph(run("Costs were agreed."), run(" Call Ida at home.", "<w:vanish/>"))
        + paragraph(
            f'<w:moveTo w:id="5" {by_author}>{run("The report is due in January.")}</w:moveTo>'
        )
        + paragraph(run("Source: the night shift."), properties='<w:pStyle w:val="InternalNote"/>')
        + paragraph(run("Καλημέρα", '<w:lang w:val="el-GR"/>'))
        + paragraph(run("Case "), field_code(" DOCVARIABLE CaseNumber ", result=run("QB-0001")))
        + '<w:p><w:r><w:object><o:OLEObject Type="Embed" ProgID="Excel.Sheet.12" ObjectID="_1"'
        ' r:id="rId900"/></w:object></w:r></w:p>'
    )
    _add_example_parts(package)
    package.link(
        f"{OPEN_XML}hyperlink",
        "https://quornshire-my.sharepoint.com/personal/zquorn/minutes.docx",
        source=DOCUMENT,
        mode="External",
    )
    package.defaults["bin"] = f"{VND}oleObject"
    package.parts["word/embeddings/oleObject1.bin"] = b"An invented workbook"
    package.link(
        f"{OPEN_XML}oleObject", "embeddings/oleObject1.bin", source=DOCUMENT, link_id="rId900"
    )
    with_core(package, f"<dc:creator>{OWNER}</dc:creator>")
    with_app(package, "<ep:Application>Microsoft Office Word</ep:Application>")
    return package.build()


def _add_example_parts(package: Package) -> None:
    saved = f'w14:paraId="{_THE_COMMENT}"'
    comment_text = run("Do not name the engineer who told us.")
    for root, content in {
        "w:settings": '<w:mailMerge><w:mainDocumentType w:val="formLetters"/>'
        '<w:dataType w:val="spreadsheet"/><w:connectString'
        ' w:val="Data Source=C:\\Users\\zquorn\\Bridge inquiry\\contacts.xlsx"/>'
        '<w:query w:val="SELECT * FROM `Engineers$`"/></w:mailMerge><w:trackRevisions/>'
        '<w:docVars><w:docVar w:name="CaseNumber" w:val="QB-0001"/></w:docVars>'
        '<w:rsids><w:rsidRoot w:val="005A2E91"/><w:rsid w:val="005A2E91"/>'
        '<w:rsid w:val="00B41C07"/></w:rsids><w14:docId w14:val="1B6E2F30"/>',
        "w:styles": '<w:docDefaults><w:rPrDefault><w:rPr><w:lang w:val="en-GB"'
        ' w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
        '</w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:basedOn w:val="Normal"/><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:customStyle="1" w:styleId="InternalNote">'
        '<w:name w:val="Internal note"/><w:basedOn w:val="Normal"/><w:rPr><w:vanish/></w:rPr>'
        "</w:style>",
        "w:comments": f'<w:comment w:id="0" w:author="{AUTHOR}" w:date="{_NEXT_DAY}"'
        f' w:initials="{_INITIALS}"><w:p {saved}>{comment_text}</w:p></w:comment>',
        "w15:commentsEx": f'<w15:commentEx w15:paraId="{_THE_COMMENT}" w15:done="0"/>',
        "w15:people": f'<w15:person w15:author="{AUTHOR}"><w15:presenceInfo'
        ' w15:providerId="AD" w15:userId="S::mabel@quornshire.example::85"/></w15:person>',
    }.items():
        with_part(package, root, content)


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(example_document())
