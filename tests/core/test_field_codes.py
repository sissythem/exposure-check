"""Which codes behind the text of a Word document are Word's own, with nothing personal in them."""

import pytest

from exposure_check.core.field_codes import is_harmless_code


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
        ' STYLEREF "Heading 1" ',
        ' SYMBOL 74 \\f "Wingdings" \\s 11 ',
        ' HYPERLINK "https://quornshire.example/report" \\t "_blank" ',
        ' HYPERLINK "https://quornshire.example/report" \\l "costs" ',
        ' HYPERLINK \\l "_Toc216812345" ',
    ],
)
def test_a_code_that_word_writes_by_itself_is_harmless(code: str) -> None:
    assert is_harmless_code(code)


@pytest.mark.parametrize(
    "code",
    [
        " USERNAME ",
        " AUTHOR ",
        " FILENAME \\p ",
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
