"""Whole-section labels and notices shared by state statute readers."""

import re

_STATUS = (
    r"(?:repealed|reserved|expired|transferred|redesignated|renumbered|recompiled"
    r"|superseded|obsolete|terminated|unconstitutional)"
)
_NUMBER = r"(?=\w*\d)\w+"
# "15-1-114 and 15-1-115", ", 5854." or "§4-4-1 to 4-4-3.", but not a subsection's "(a)".
_NUMBERS = rf"(?:[^\w()\[\]]|\b(?:to|through|and|{_NUMBER})\b)*"
_CONTAINER = r"(?:(?:sub)?(?:title|chapter|article|part|section)s?\b)?"
# What a notice prints beside its status: session laws, targets and dates. The words
# alone make a name, as in "Repealed laws", so a notice also needs a number.
_CITATION = (
    r"(?:\W|\b(?:by|its|own|terms|omission|from|effective|eff|retroactive|to|through|and|or"
    r"|as|see|also|in|of|on|after|for taxable years beginning|replaced|added|amended|sections?|secs?|chapters?|chs?|articles?|art"
    r"|parts?|pt|title|acts?|laws?|del|pl|sl|sdc|supp|no|reg|sess|ex|sp|adj|iowa|ss|code|commissioner"
    r"|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    rf"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|[a-z]|{_STATUS}|{_NUMBER})\b)*"
)
_LABEL = rf"{_STATUS}(?:(?:\W|\b(?:and|or)\b)+{_STATUS})*(?: for future use)?"
_NOTICE = rf"(?:{_LABEL}|{_STATUS}\b(?=.*\d){_CITATION})"
_HEADING_RE = re.compile(rf"{_CONTAINER}{_NUMBERS}(?P<notice>{_NOTICE})\W*", re.I | re.S)
_SUFFIX_RE = re.compile(rf"[\[(]\s*(?P<notice>{_NOTICE})\W*[\])]\W*$", re.I | re.S)
# "Credit for wages. Repealed." A capital starts the label: captions are in sentence case.
_SENTENCE_RE = re.compile(r"(?:[.—–]|--)\s*(?P<notice>Repealed|REPEALED|Reserved|RESERVED)\W*$")
# Editors can say after a notice where to look or when the repeal applies.
_EDITORIAL = (
    r"(?:\s+(?:See|For\b[^.]*\bsee|\d{4} repeal)\b"
    r"(?:[^.]|\.(?!\s+[A-Z][a-z]*\s+[a-z])|\.(?=\s+See\b))*)?"
)
_BODY_RE = re.compile(
    rf"\W*{_NUMBERS}(?:this section (?:is |was |has been )?)?(?P<notice>{_NOTICE})\W*"
    rf"(?-i:{_EDITORIAL})",
    re.I | re.S,
)
_CITATION_RE = re.compile(_CITATION, re.I)


def section_label(heading: str | None, body: str | None, *statuses: str) -> str | None:
    """Return the first of ``statuses`` that labels the whole section.

    The label is the heading, the end of the heading, or a body that is nothing but a
    notice. A label with a citation or a date doesn't count while the body prints law,
    and one that dates the repeal of a captioned section counts only beside a notice.
    """
    heading = (heading or "").strip()[-1000:]
    body = (body or "").strip()
    # Longer text is no notice, and matching it can take long.
    body_notice = _BODY_RE.fullmatch(body) if len(body) <= 1000 else None
    whole = _HEADING_RE.fullmatch(heading)
    label = whole or _SUFFIX_RE.search(heading) or _SENTENCE_RE.search(heading)
    if label is not None and re.search(r"\d", label[0]):
        no_law = _CITATION_RE.fullmatch(body) is not None
        dated = whole is None and re.search(r"\beff", label["notice"], re.I) is not None
        if not no_law or (dated and not body):
            label = None
    for notice in (label, body_notice):
        if notice is not None:
            words = set(re.findall(_STATUS, notice["notice"].lower()))
            for status in statuses:
                if status in words:
                    return status
    return None
