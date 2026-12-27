"""Subdivisions of a section of the CDSS Manual of Policies and Procedures (MPP).

MPP numbers the parts of a section with digits after the section number: 49-025 has .1,
.1 has .11 and .12, and .11 has .111. CDSS cites a part by its whole number ("MPP Section
49-020.312"). The digits name every parent, so a part's place doesn't have to be read from
its indentation. This module finds the parts in a section's lines and refuses a section
whose numbers don't follow each other: a wrong part is worse than none.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

# ".1" alone on its line, or ".111 An applicant ...".
_NUMBER_RE = re.compile(r"^\.(?P<number>\d+)(?:\s+(?P<text>.*))?$")
# ".32," or ".32)": the end of a citation that the line break cut. Any other line that opens
# with a point and a digit has to be a number.
_CUT_CITATION_RE = re.compile(r"^\.\d+[,;:.)\]]")
_POINT_AND_DIGIT_RE = re.compile(r"^\.\s*\d")
_INLINE_NUMBER_RE = re.compile(r"\s\.\s*\d+\s+[A-Z]")
_REFERENCE_END_RE = re.compile(r"\b(?:section|\d+-\d+(?:\.\d+)?)$", re.IGNORECASE)
# The authority note after the last part belongs to the section.
_NOTE_RE = re.compile(r"^NOTE:?\s+Authority cited\b", re.IGNORECASE)
# Handbook passages explain the regulation and are not part of it. A page break can print
# one of the other headings inside a passage.
_HANDBOOK_BEGINS = "HANDBOOK BEGINS HERE"
_HANDBOOK_ENDS = "HANDBOOK ENDS HERE"
_HANDBOOK_INSIDE = {_HANDBOOK_ENDS, "HANDBOOK CONTINUES", "HANDBOOK CONTINUE"}


@dataclass(frozen=True)
class MppSubdivision:
    """One numbered part of a section: ``lines[start:end]``, its own parts included."""

    number: str
    start: int
    end: int
    # The part starts inside a handbook passage. The passage can end within the part.
    starts_in_handbook: bool

    @property
    def parent_number(self) -> str:
        """The number of the part that holds this one, or "" for the section."""
        return self.number[:-1]


def check_mpp_heading(line: str, page: int) -> None:
    """Check before a heading can absorb a part or disappear as a page repeat."""
    if re.search(r"(?<!\S)\.\s*\d+", line):
        raise ValueError(f"page {page}: possible part number in heading line {line!r}")


def split_mpp_subdivisions(
    lines: Sequence[str], *, section: str, pages: Sequence[int] | None = None
) -> tuple[MppSubdivision, ...]:
    """Find a section's numbered parts at every depth, in printed order.

    A handbook heading right above a number goes with that number. Text before the first
    number and from the authority note on belongs to no part.
    """
    starts: list[tuple[str, int, bool]] = []
    in_handbook = False
    note: int | None = None
    for index, raw in enumerate(lines):
        line = " ".join(raw.split())
        location = f"{section}: "
        if pages is not None:
            location += f"page {pages[index]}, section line {index + 1}: "
        if _INLINE_NUMBER_RE.search(line):
            raise ValueError(f"{location}{line!r} contains a possible part number")
        if line.startswith("HANDBOOK ") and line.isupper():
            if line != _HANDBOOK_BEGINS and not (in_handbook and line in _HANDBOOK_INSIDE):
                raise ValueError(f"{location}{line!r} does not fit the handbook passages")
            in_handbook = line != _HANDBOOK_ENDS
            continue
        if note is None and _NOTE_RE.match(line):
            note = index
        match = _NUMBER_RE.match(line)
        if match is None:
            if _POINT_AND_DIGIT_RE.match(line) and not _CUT_CITATION_RE.match(line):
                raise ValueError(f"{location}{line[:60]!r} is not a number the manual uses")
            continue
        number = match.group("number")
        text = match.group("text") or next((x.strip() for x in lines[index + 1 :] if x.strip()), "")
        last = starts[-1][0] if starts else ""
        if (
            (index and _REFERENCE_END_RE.search(lines[index - 1].strip()))
            or note is not None
            or number not in _next_numbers(last)
            or not text
            or text[0].islower()
            or (match.group("text") and _NUMBER_RE.match(text))
        ):
            after = f"after .{last}" if last else "as the first number"
            raise ValueError(f"{location}{line[:60]!r} cannot start a part {after}")
        start = index
        while start and " ".join(lines[start - 1].split()) == _HANDBOOK_BEGINS:
            start -= 1
        starts.append((number, start, in_handbook))
    if in_handbook:
        raise ValueError(f"{section}: a handbook passage never ends")
    end = len(lines) if note is None else note
    return tuple(
        MppSubdivision(
            number=number,
            start=start,
            end=next(
                (begin for other, begin, _ in starts[place + 1 :] if not other.startswith(number)),
                end,
            ),
            starts_in_handbook=handbook,
        )
        for place, (number, start, handbook) in enumerate(starts)
    )


def _next_numbers(last: str) -> set[str]:
    """The numbers that can follow ``last``: its first part, or the next one at any depth.

    ".10" is not among them. It would be the tenth part to a reader and a part of .1 by its
    digits, so a section that prints it is refused.
    """
    following = {f"{last}1"}
    for depth, digit in enumerate(last):
        if digit != "9":
            following.add(f"{last[:depth]}{int(digit) + 1}")
    return following
