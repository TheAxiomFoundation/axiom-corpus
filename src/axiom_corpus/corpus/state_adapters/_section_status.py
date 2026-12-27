"""Decide in one place whether a section is repealed, reserved or the like.

It is when everything it prints is a notice ("Repealed by SL 2006, ch 130, § 1."), or when
it prints no text under a heading with an undated label ("Credit [Repealed]"). Any other
text that is left over is law, so the section has no such status. A form that this module
doesn't know counts as law too: a missing status is better than a wrong one.
"""

import re

_MOVED = r"(?:transferred|redesignated|renumbered|recompiled)"
_STATUS = rf"(?:repealed|reserved|expired|superseded|obsolete|terminated|unconstitutional|{_MOVED})"
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_CONTAINER = r"(?:(?:(?:sub)?(?:title|chapter|article|part)|section)s?)"
# "(b)" or "(iii)" belongs to the number before it. Elsewhere it opens a subsection.
_SUB = r"\((?:[a-z]{1,3}|[ivxlcdm]+|\d{1,3}[a-z]{0,2})(?:[-.]\w{1,3})?\)"
_NUMBER = (
    rf"(?:\d+[a-z]{{0,3}}|[a-z]{{1,2}}\d+\w{{0,2}})\b"
    rf"(?:(?:,|,?[ ](?:and|or|to|through)\b|[ ]?[-–—])?[ ]?{_SUB})*+"
)
# What a notice can hold. None of it makes a sentence of law, not even all together, so
# reading stops at the first word that isn't here.
_PIECE = rf"""(?:
    (?:[\s_.,;:§&/*'"“”‘’\[\])·‐-―-]|(?!{_SUB})\()++
  # A name isn't a notice: "Repealed laws of 1995", "Repealed § 5".
  | (?:repealed(?!\s+§)|(?!repealed){_STATUS})\b
    (?!\s+(?:(?:acts?|laws?)\b(?!,?\s+\d)|(?:code|public|secs?|{_CONTAINER})\b))
  | this\s+section\s+(?:(?:is|was|has\s+been)\s+(?:hereby\s+)?)?(?={_STATUS}\b)
  | (?:by|under)\s+(?:its|their)\s+own\s+terms\b | by\s+omission\s+from\b
  | for\s+future\s+use\b
  | {_NUMBER}
  | {_MONTH}\b
  # Citations.
  | (?:and|or|to|through|thru|by|acts?|laws?|pub|public|code|commissioner|iowa|del|pl|sl|sdc
      |mca|nmsa|ic|ss|supp|chs?|secs?|arts?|pts?|pp|nos?|h[bf]|s[bf]|reg|regular|sess|sessions?
      |ex|extraordinary|sp|special|adj|also|added|amended|enacted|replaced|formerly|[a-z])\b
  | (?:title|(?:sub)?chapter|article|section)s?\b | parts?(?=\s+(?:\d|[a-z]\b))
  | of(?:\s+(?:this|the))?\b
  | as(?=\s+(?:added|amended|enacted|§|sections?\b|\d))
  # Dates.
  | (?:effective|eff|retroactive|until)\b
  | (?:(?:for|to)\s+)?(?:(?:taxable|tax|income|calendar)\s+)?years?\s+beginning\b
  | (?:on(?:\s+(?:and|or)\s+after)?|from\s+and\s+after|after|in|as\s+of)(?=\s+(?:{_MONTH}\b|\d))
  # Editor's references.
  | (?:see(?:\s+also)?|referred\s+to\s+in)\b
  | repeal\s+(?:effective\b|applies(?=\s+to\s+(?:tax\w*\s+)?years\b))
  | for\s+(?:(?:present|current|former|prior|existing|law|preservation|application|repeal|rights
      |of|this|the|its|section|relating|to|tax|incentives|issued|awarded|or|allowed|before
      |{_MONTH}|\d+)\b[\s,]*+)++see\b
)"""
_TOKEN_RE = re.compile(rf"{_PIECE}|(?P<law>\w+|\S)", re.I | re.X)
# "15-1-114 and 15-1-115" or "§4-4-1 to 4-4-3.", but not a subsection's "(a)".
_OWN_NUMBERS = r"(?:[^\w()\[\]]|\b(?:to|through|and|(?=\w*\d)\w+)\b)*+"
_WHOLE_RE = re.compile(rf"(?:{_CONTAINER}\b)?{_OWN_NUMBERS}[\[(]?\s*(?={_STATUS}\b)", re.I)
_OPENING_RE = re.compile(
    rf"[\s(\[]*+{_OWN_NUMBERS}(?:this\s+section\s+(?:(?:is|was|has\s+been)\s+(?:hereby\s+)?)?)?{_STATUS}\b",
    re.I,
)
_BRACKETS_RE = re.compile(rf"[\[(]\s*{_STATUS}\b", re.I)
# "Credit for wages. Repealed." A capital starts the label: captions are in sentence case.
_SENTENCE_RE = re.compile(r"(?:[.—–]|--)\s*(?=(?:Repealed|REPEALED|Reserved|RESERVED)\b)")
_DATED_RE = re.compile(
    rf"\b(?:{_MONTH}|eff|effective|retroactive|until|beginning)\b|\b(?:on|after|in|as of)\s+\d"
    r"|\d/\d|\b\d{4}-\d\d?-\d|\b\d\d?-\d\d?-(?:19|20)\d\d\b",
    re.I,
)
_ACT_RE = re.compile(r"\b(?:acts?|laws?|p?l|sl|nos?)\b", re.I)
# A number is part of a date too, unless it belongs to a law or says where a section went.
_CITED_RE = re.compile(
    rf"{_ACT_RE.pattern}|§|\b(?:chs?|c|secs?|{_CONTAINER})\b"
    rf"|{_MOVED}\s+(?:(?:to|as)\s+)?\d+\w*[-.:]\d",
    re.I,
)


def section_label(heading: str | None, body: str | None, *statuses: str) -> str | None:
    """Return the first of ``statuses`` that the whole section has.

    ``body`` is all the text that the page prints under the heading, so "" if it prints none.
    None is for a heading in a list. The law can still stand on the section's own page then,
    so a date proves nothing. On that page a dated notice counts if it names its act and
    stands alone: "Repealed. 1991, No. 186, § 8, eff. May 7, 1992."
    """
    text = body or ""
    has_text = re.search(r"\w", text) is not None
    if has_text and any(token["law"] for token in _TOKEN_RE.finditer(text)):
        return None
    notices = []
    label, stands_alone = _heading_label((heading or "").strip())
    if stands_alone and not has_text:
        stands_alone = body is not None and _ACT_RE.search(label) is not None
    if label and (stands_alone or not _is_dated(label)):
        notices.append(label)
    if _OPENING_RE.match(text):
        notices.append(text)
    for notice in notices:
        words = set(re.findall(_STATUS, notice.lower()))
        for status in statuses:
            if status in words:
                return status
    return None


def _heading_label(heading: str) -> tuple[str, bool]:
    """Return the label in a heading, and whether the heading is nothing else."""
    start = 0
    for token in _TOKEN_RE.finditer(heading):
        if token["law"]:
            start = token.end()
    if heading[start - 1 : start] == "(":
        return "", False  # "Credit (b) [Repealed]" repeals a subsection.
    if start == 0 and (whole := _WHOLE_RE.match(heading)):
        return heading[whole.end() :], True
    end = heading[start:]
    if _BRACKETS_RE.search(end):
        # A date in a bracket before the label is about the label.
        return re.split(r"[\[(]", end, maxsplit=1)[1], False
    if label := _SENTENCE_RE.search(end):
        return end[label.end() :], False
    return "", False


def _is_dated(label: str) -> bool:
    if _DATED_RE.search(label):
        return True
    return re.search(r"\d", label) is not None and _CITED_RE.search(label) is None
