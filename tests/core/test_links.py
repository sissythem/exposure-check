"""Which addresses hold an account, and which are any other page on the web."""

import pytest

from exposure_check.core.links import LinkMeaning, holds_an_account, meaning_of_link


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("mailto:ida@quornshire.example", LinkMeaning.EMAIL),
        (" MailTo:ida@quornshire.example", LinkMeaning.EMAIL),
        ("https://quornshire.example/report?page=2#costs", LinkMeaning.WEB),
        ("HTTP://quornshire.example", LinkMeaning.WEB),
        ("file:///C:/Users/ida/memo.docx", LinkMeaning.OTHER),
        ("..\\ida\\memo.docx", LinkMeaning.OTHER),
        # An account in the address, also as Outlook writes it when it rewrites a link.
        ("https://ida@quornshire.example/", LinkMeaning.ACCOUNT),
        ("https://quornshire.example/?to=ida%40mill.example", LinkMeaning.ACCOUNT),
        ("https://quornshire.example/?data=05%7Cida%2540mill.example", LinkMeaning.ACCOUNT),
        ("https://quornshire.example/?to=ida%252540mill.example", LinkMeaning.ACCOUNT),
        ("https://quornshire.example/?100%", LinkMeaning.WEB),
        # The storage of a person or an organisation.
        ("https://quorn-my.sharepoint.com/personal/ida", LinkMeaning.ACCOUNT),
        ("https://quorn.SharePoint.com:443/sites/bridge", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.us/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.cn/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.de/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint-df.com/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint-mil.us/a", LinkMeaning.ACCOUNT),
        ("https://onedrive.com/a", LinkMeaning.ACCOUNT),
        ("https://1drv.com/a", LinkMeaning.ACCOUNT),
        ("https://storage.live.com/a", LinkMeaning.ACCOUNT),
        ("https://quorn.share\x01point.com/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.com./a", LinkMeaning.ACCOUNT),
        ("https://onedrive.live.com/?cid=85", LinkMeaning.ACCOUNT),
        ("https://1drv.ms/w/s!A", LinkMeaning.ACCOUNT),
        ("https://d.docs.live.net/85/memo.docx", LinkMeaning.ACCOUNT),
        ("ht\ntps://quorn.share\tpoint.com/a", LinkMeaning.ACCOUNT),
        ("https:\\\\quorn.sharepoint.com\\a", LinkMeaning.ACCOUNT),
        ("https://out.example/?url=https%3A%2F%2Fquorn.sharepoint.com%2Fa", LinkMeaning.ACCOUNT),
        ("https://out.example/?u=quorn-my.sharepoint.com%2Fpersonal%2Fida", LinkMeaning.ACCOUNT),
        ("https://out.example/?u=onedrive.live.com%2F85", LinkMeaning.ACCOUNT),
        # As a company's security service rewrites it.
        ("https://quorn.sharepoint.com.mcas.ms/personal/ida", LinkMeaning.ACCOUNT),
        ("https://quorn-my.sharepoint.com.eu2.mcas.ms/personal/ida", LinkMeaning.ACCOUNT),
        # Characters that a browser takes for the usual ones.
        ("https://out.example/?u=ida\uff20quornshire.example", LinkMeaning.ACCOUNT),
        ("https://out.example/?u=ida%EF%BC%A0quornshire.example", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint\u3002com/a", LinkMeaning.ACCOUNT),
        ("https://quorn.\uff53harepoint\uff0ecom/a", LinkMeaning.ACCOUNT),
        ("https://quorn.share\u00adpoint.com/a", LinkMeaning.ACCOUNT),
        ("\uff4dailto:ida.example", LinkMeaning.EMAIL),
        # Names that only look like it.
        ("https://sharepoint.com.quornshire.example/a", LinkMeaning.WEB),
        ("https://quorn.sharepoint.com.quornshire.example/a", LinkMeaning.WEB),
        ("https://notsharepoint.example/a", LinkMeaning.WEB),
        ("https://quornshire.example.mcas.ms/a", LinkMeaning.WEB),
        ("https://www.microsoft.example/?u=sharepoint.com", LinkMeaning.WEB),
        ("https://sharepoint.com.example/a", LinkMeaning.WEB),
        ("https://notsharepoint.com/a", LinkMeaning.WEB),
        ("https://quornshire.example/sharepoint.com", LinkMeaning.WEB),
    ],
)
def test_an_address_is_told_by_what_it_holds(address: str, expected: LinkMeaning) -> None:
    assert meaning_of_link(address) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Mail ida@quornshire.example", True),
        ("Open quorn.sharepoint.com now", True),
        ("https://quorn.share\npoint.com/a", True),
        ("The report", False),
    ],
)
def test_a_tip_can_hold_an_account_between_other_words(text: str, expected: bool) -> None:
    assert holds_an_account(text) is expected
