"""What a saved page prints: plain characters, and a site's outage notice against the law."""

import re

# Hyphens and dashes read as "-", zero-width marks as blanks. The length stays the same.
PLAIN = str.maketrans(
    {
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014", "-"),
        **dict.fromkeys("\u200b\u200c\u200d\u2060\ufeff", " "),
    }
)

# What a notice reports. Every notice has at least one of these.
_FAULT_RE = re.compile(
    r"\b(?:unavailable|unable|off-?line|outages?|interruption|overloaded|too busy|out of service"
    r"|downtime|down for|(?:are|be|is|page|site|server|system|temporarily|was|website) down"
    r"|(?:emergency|performing|planned|routine|scheduled|server|site|system|under(?:going)?|website)"
    r" maintenance|under construction|(?:difficult|problem|trouble)\w*|time[ds]?[ -]?out"
    r"|error (?:\d{3}|(?:has )?occurred|processing)|encountered an|(?:server|unexpected) error"
    r"|bad gateway|403 forbidden|access (?:is |was )?denied|have permission|javascript|cookies"
    r"|try again|back (?:soon|shortly|later|online)|sorry|apolog\w+)\b"
    r"|(?:not|n.t) (?:be )?(?:found|exist|available|displayed|loaded|reached|processed)\b"
    r"|^(?:\d+\W+)?(?:maintenance|forbidden)\W*$"
)
# A notice has no other words. Law about an outage does: who must act, and on what.
_WORDS = """
a about access affected affecting after again alert all am an and any apache apologies apologise
apologize application apr april are arizona as assembly assistance at aug august available aware
back bad be because been before being browser busy but by can cannot capacity caused causing cdt
central changed check checking click client cloudflare come complete completed connect connection
construction contact content cookies could couldn council cst ct currently data database day days
dec december deleted denied difficulties difficulty directory displayed do document does doesn don
down downtime due during eastern edt emergency enable encountered engineers error errors est et
exist existing expect expected experience experiencing failed failure feb february few file fix
fixed for forbidden found fri friday from gateway general give go gov had handle has have help here
high home host hour hours http https id if iis illinois immediately improve in inconvenience
information internal internet interruption investigating is isn issue issues it its jan january
javascript jul july jun june just later legislative legislature link ll load loaded loading log
longer looking m maintain maintenance mar march may mdt message microsoft midnight might minute
minutes moment mon monday moved mst mt name need network new nginx no noon normal not notice nov
november now number occurred oct october of off offline on online or origin our out outage outages
overload overloaded p page pages patience pdt perform performance performed performing permission
persist persists planned please pm port possible problem problems process processed processing pst
ray re reached receive reference refresh regret reload removed report request requested requests
required requires resolve resolved resource resources restore restored resume retry return revised
right routine s sat saturday schedule scheduled section security sept september server servers
service services shortly should site sites soon sorry state statute statutes sun sunday support
system systems t team technical temporarily temporary thank thanks that the then there this thu
thursday time timed timeout to today tomorrow tonight too traffic trouble troubleshooting try trying
tue tuesday unable unavailable under undergoing understanding unexpected unexpectedly until up
update updates updating upgrade upgrades upgrading url us use using ve very view visit was we web
webmaster webpage website wed wednesday week weekend were when where which while will with work
working you your
"""
_NOTICE_WORDS = frozenset(_WORDS.split())


def is_service_notice(text: str) -> bool:
    """Whether the whole text, however long, is a notice that the site is out of reach."""
    text = re.sub(r"\S+@\S+|https?://\S+|\bwww\.\S+|\b[\w.-]+\.(?:gov|com|org|net|us)\b", " ", text)
    text = " ".join(text.casefold().split())
    words = (word for word in re.findall(r"[^\W_]+", text) if word.isalpha())
    return _FAULT_RE.search(text) is not None and _NOTICE_WORDS.issuperset(words)
