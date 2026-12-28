"""Which addresses hold an account, and which are any other page on the web."""

import pytest

from exposure_check.core.links import LinkMeaning, meaning_of_link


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
        ("https://quornshire.example/?100%", LinkMeaning.WEB),
        # The storage of a person or an organisation.
        ("https://quorn-my.sharepoint.com/personal/ida", LinkMeaning.ACCOUNT),
        ("https://quorn.SharePoint.com:443/sites/bridge", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.us/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.cn/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint-df.com/a", LinkMeaning.ACCOUNT),
        ("https://quorn.sharepoint.com./a", LinkMeaning.ACCOUNT),
        ("https://onedrive.live.com/?cid=85", LinkMeaning.ACCOUNT),
        ("https://1drv.ms/w/s!A", LinkMeaning.ACCOUNT),
        ("https://d.docs.live.net/85/memo.docx", LinkMeaning.ACCOUNT),
        ("ht\ntps://quorn.share\tpoint.com/a", LinkMeaning.ACCOUNT),
        ("https:\\\\quorn.sharepoint.com\\a", LinkMeaning.ACCOUNT),
        ("https://out.example/?url=https%3A%2F%2Fquorn.sharepoint.com%2Fa", LinkMeaning.ACCOUNT),
        # Names that only look like it.
        ("https://sharepoint.com.example/a", LinkMeaning.WEB),
        ("https://notsharepoint.com/a", LinkMeaning.WEB),
        ("https://quornshire.example/sharepoint.com", LinkMeaning.WEB),
    ],
)
def test_an_address_is_told_by_what_it_holds(address: str, expected: LinkMeaning) -> None:
    assert meaning_of_link(address) is expected
