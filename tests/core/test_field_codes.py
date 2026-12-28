"""Which codes behind the text of a Word document are Word's own, with nothing personal in them."""

import pytest

from exposure_check.core.field_codes import is_harmless_code
from exposure_check.core.field_table import words


@pytest.mark.parametrize(
    "code",
    [
        "",
        "PAGE",
        " PAGE   \\* MERGEFORMAT ",
        " page ",
        " NUMPAGES  \\* Arabic  \\* MERGEFORMAT ",
        ' TOC \\o "1-3" \\h \\z \\u ',
        ' TOC \\h \\z \\c "Figure" ',
        " PAGEREF _Toc216812345 \\h ",
        " REF _Ref216812345 \\r \\h  \\* MERGEFORMAT ",
        " _Ref216812345 \\h ",
        " SEQ Figure \\* ARABIC ",
        ' DATE \\@ "dddd, d MMMM yyyy" ',
        ' DATE \\@"M/d/yy" ',
        ' TIME \\@ "HH:mm:ss" ',
        " SAVEDATE \\@ \"d 'de' MMMM 'de' yyyy\" ",
        " FORMTEXT ",
        ' INDEX \\c "2" \\z "2057" ',
        " =SUM(ABOVE) ",
        ' =SUM(ABOVE) \\# "0.00" ',
        ' =SUM(LEFT) \\# "#,##0" \\* MERGEFORMAT ',
        # What these say is on the page.
        " TITLE  \\* MERGEFORMAT ",
        " AUTHOR ",
        " USERINITIALS ",
        " LASTSAVEDBY ",
        " TITLE ",
        ' TIME \\@ "h:mm am/pm" ',
        ' INDEX \\h "A" ',
        ' PAGE \\# "#,##0" ',
        " =AVERAGE(LEFT) ",
        ' HYPERLINK \\L "_Toc1" ',
        " NOTEREF _Ref1 \\h ",
        " USERNAME \\* Upper ",
        " FILENAME \\p ",
        " SEQ Taulukko \\* ARABIC ",
        ' STYLEREF "Heading 1" ',
        ' SYMBOL 74 \\f "Wingdings" \\s 11 ',
        ' HYPERLINK "https://quornshire.example/report" \\t "_blank" ',
        ' HYPERLINK "https://quornshire.example/report" \\l "costs" ',
        ' HYPERLINK \\l "_Toc216812345" ',
    ],
)
def test_a_code_that_word_writes_by_itself_is_harmless(code: str) -> None:
    assert is_harmless_code(code)


_BY_THEMSELVES = sorted(
    words("""
    PAGE NUMPAGES SECTIONPAGES SECTION DATE TIME CREATEDATE SAVEDATE PRINTDATE EDITTIME REVNUM
    NUMWORDS NUMCHARS FILESIZE FORMTEXT FORMCHECKBOX FORMDROPDOWN INDEX TOA TOC BIBLIOGRAPHY
    LISTNUM AUTONUM AUTONUMLGL AUTONUMOUT ADVANCE NEXT MERGEREC MERGESEQ
    TITLE SUBJECT AUTHOR KEYWORDS COMMENTS LASTSAVEDBY FILENAME TEMPLATE USERNAME USERINITIALS
    USERADDRESS
    """)
)


@pytest.mark.parametrize("name", _BY_THEMSELVES)
def test_a_field_of_word_is_harmless_until_a_text_is_with_it(name: str) -> None:
    assert is_harmless_code(f" {name} ")
    assert not is_harmless_code(f' {name} "Ask Ida" ')


@pytest.mark.parametrize(
    "code",
    [
        ' USERNAME "Ida Fennel" ',
        " AUTHOR Ida ",
        " TITLE 85 ",
        " USERINITIALS IF ",
        " LASTSAVEDBY Ida ",
        " =SUM(AskIda) ",
        " Ida =SUM(ABOVE) ",
        " =IDA(ABOVE) ",
        " _Ref216812345 Ida ",
        ' "Ask Ida" PAGE ',
        ' PAGE "6912345678" ',
        ' DATE \\@ "ida" ',
        ' DATE \\@ "d Ida" ',
        " DATE \\@ \"d 'Ida' M\" ",
        " STYLEREF Ida ",
        ' STYLEREF "Quorn 1" ',
        " SYMBOL 74 \\f Ida ",
        ' HYPERLINK \\o "tip" "file:///C:/Users/ida/memo.docx" ',
        ' HYPERLINK "https://quornshire.example/" \\t "Ida" ',
        ' HYPERLINK "https://quornshire.example/" \\* Ida ',
        ' FILENAME \\p "Ida" ',
        ' =SUM(ABOVE) \\# "Ida" ',
        " =SUM(ABOVE) Ida ",
        # Longer than any code of Word.
        " PAGE" + " 0" * 5_000,
        ' HYPERLINK "https://quornshire.example/" \\l "ida@quornshire.example" ',
        " DOCVARIABLE CaseNumber ",
        " MERGEFIELD Surname ",
        ' XE "Ida Fennel" ',
        ' INCLUDEPICTURE "C:\\\\Users\\\\ida\\\\bridge.jpg" \\d ',
        " LINK Excel.Sheet.12 C:\\\\Users\\\\ida\\\\costs.xlsx ",
        ' ADDIN ZOTERO_ITEM CSL_CITATION {"uris":["http://zotero.example/users/85"]} ',
        " ADDIN EN.CITE <EndNote><Cite><Author>Fennel</Author></Cite></EndNote> ",
        " PAGE Ida ",
        ' PAGE "Ask Ida" ',
        " PAGE \\* Ida ",
        ' PAGE \\# "Ida" ',
        ' DATE \\@ "Ida" ',
        ' TOC \\t "Ida;1" ',
        " REF AskIda \\h ",
        " PAGEREF _TocIda \\h ",
        " SEQ Ida ",
        " AskIda ",
        ' "PAGE" ',
        " \\h PAGE ",
        ' PAGE "Ida ',
        ' HYPERLINK "mailto:ida@quornshire.example" ',
        ' HYPERLINK "https://quorn-my.sharepoint.com/personal/ida" ',
        ' HYPERLINK "file:///C:/Users/ida/memo.docx" ',
        ' HYPERLINK "https://quornshire.example/" \\o "mailto:ida@quornshire.example" ',
        ' HYPERLINK \\l "AskIda" ',
    ],
)
def test_any_other_code_is_not(code: str) -> None:
    assert not is_harmless_code(code)
