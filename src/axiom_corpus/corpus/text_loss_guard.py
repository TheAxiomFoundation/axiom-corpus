"""Refuse an official-document ingest whose rows lost text of a source.

``source_coverage`` records what the reader read from a source and what a filter of the
manifest dropped. This module turns that record into three rules for every new ingest.
The run stops, before any row is written, when

- a passage of ``PASSAGE_WORDS`` words or more did not reach a row;
- a number of the source is in no row of that source; or
- a filter dropped a line that does not repeat from page to page. Page furniture
  repeats. A line of the rule that only looks like a page header does not.

The manifest can accept a loss, one entry for each, with the reason::

    accepted_text_loss:
      - starts_with: Click here to see this page in full context
        words: 10
        reason: Link text of the help viewer, not part of the policy.

``starts_with`` is the opening of the lost text as the refusal prints it (the whole
number for a number) and ``words`` its number of words. An entry that covers more than
one loss says how many with ``times``, for example 141 lines "Page 135", "Page 136" and
so on. So an acceptance never covers a loss that grew, moved or got company. An entry
that covers another number of losses is an error: the source or the reader changed.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from axiom_corpus.corpus.source_coverage import (
    DroppedLine,
    SourceCoverage,
    SourceRegion,
    missing_numbers,
    words,
)

# The shortest missing passage that stops an ingest. See docs/source-coverage-check.md
# for the sample of older documents behind it.
PASSAGE_WORDS = 8
# A dropped line is page furniture when it repeats on this many pages, or on both pages
# of a two-page source: the same words, or the same words with other digits (a page
# number) at the same height.
REPEAT_PAGES = 3
SAME_HEIGHT_POINTS = 3.0

LossKind = Literal["passage", "number", "dropped line"]
_ACCEPTANCE_KEYS = {"starts_with", "words", "reason"}
_OPTIONAL_ACCEPTANCE_KEYS = {"times"}


class SourceTextLossError(ValueError):
    """An ingest lost text of its sources and the manifest does not accept it."""


@dataclass(frozen=True)
class TextLoss:
    """One lost passage, number or dropped line of a source."""

    kind: LossKind
    words: int
    text: str

    def to_mapping(self) -> dict[str, Any]:
        return {"kind": self.kind, "words": self.words, "text": self.text}


@dataclass(frozen=True)
class AcceptedTextLoss:
    """A loss that the manifest accepts, with the reason."""

    starts_with: str
    words: int
    reason: str
    times: int = 1

    @classmethod
    def from_manifest(cls, value: object) -> tuple[AcceptedTextLoss, ...]:
        """Read the ``accepted_text_loss`` list of one manifest document."""
        if value is None:
            return ()
        if not isinstance(value, list):
            raise ValueError("accepted_text_loss must be a list")
        return tuple(cls._from_mapping(entry) for entry in value)

    @classmethod
    def _from_mapping(cls, entry: object) -> AcceptedTextLoss:
        if (
            not isinstance(entry, Mapping)
            or set(entry) - _OPTIONAL_ACCEPTANCE_KEYS != _ACCEPTANCE_KEYS
        ):
            raise ValueError(
                f"an accepted_text_loss entry needs {sorted(_ACCEPTANCE_KEYS)} and may have "
                f"{sorted(_OPTIONAL_ACCEPTANCE_KEYS)}: {entry!r}"
            )
        starts_with, count, reason = entry["starts_with"], entry["words"], entry["reason"]
        for name, text in (("starts_with", starts_with), ("reason", reason)):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"accepted_text_loss {name} must be quoted text: {entry!r}")
        times = entry.get("times", 1)
        for name, number in (("words", count), ("times", times)):
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                raise ValueError(f"accepted_text_loss {name} must be a whole number: {entry!r}")
        return cls(
            starts_with=" ".join(starts_with.split()),
            words=count,
            reason=reason.strip(),
            times=times,
        )

    def covers(self, loss: TextLoss) -> bool:
        if loss.kind == "number":
            return self.words == 1 and self.starts_with == loss.text
        return self.words == loss.words and loss.text.startswith(self.starts_with)


@dataclass(frozen=True)
class SourceTextLoss:
    """The losses of one source, and what its manifest entry accepts."""

    source_id: str
    refused: tuple[TextLoss, ...] = ()
    accepted: tuple[tuple[TextLoss, str], ...] = ()
    # Entries that cover another number of losses than they say, with that number.
    miscounted: tuple[tuple[AcceptedTextLoss, int], ...] = ()

    @property
    def passed(self) -> bool:
        return not self.refused and not self.miscounted

    def to_mapping(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "refused": [loss.to_mapping() for loss in self.refused],
            "accepted": [{**loss.to_mapping(), "reason": reason} for loss, reason in self.accepted],
            "miscounted_acceptances": [
                {"starts_with": entry.starts_with, "times": entry.times, "found": found}
                for entry, found in self.miscounted
            ],
        }


def find_text_losses(
    region: SourceRegion, figures: SourceCoverage, extracted: Sequence[str]
) -> tuple[TextLoss, ...]:
    """Find every loss of one source.

    ``figures`` is the coverage of ``extracted`` with every missing run, not only the
    longest ones.
    """
    passages = [
        TextLoss("passage", run.words, run.text)
        for run in sorted(figures.longest_missing_runs, key=lambda run: run.offset)
        if run.words >= PASSAGE_WORDS
    ]
    furniture, single = _split_dropped_lines(region)
    lost_numbers = missing_numbers(
        region.texts,
        extracted,
        dropped_from_region=[*region.set_aside, *furniture],
        outside_runs_of=PASSAGE_WORDS,
    )
    return (
        *passages,
        *(TextLoss("number", 1, number) for number in lost_numbers),
        *(TextLoss("dropped line", len(words(line)), line) for line in single),
    )


def _split_dropped_lines(region: SourceRegion) -> tuple[list[str], list[str]]:
    """The dropped lines that repeat from page to page, and those that do not."""
    needed = 2 if region.page_count == 2 else REPEAT_PAGES
    exact: dict[str, set[int]] = defaultdict(set)
    placed: dict[str, list[DroppedLine]] = defaultdict(list)
    for line in region.dropped_lines:
        exact[_key(line)].add(line.page)
        placed[_masked(line)].append(line)

    def repeats(line: DroppedLine) -> bool:
        # A bare number repeats as a value in any table; only its place tells.
        if not line.text.strip().isdigit() and len(exact[_key(line)]) >= needed:
            return True
        height = line.height
        if height is None:
            return False
        pages = {
            other.page
            for other in placed[_masked(line)]
            if other.height is not None and abs(other.height - height) <= SAME_HEIGHT_POINTS
        }
        return len(pages) >= needed

    furniture: list[str] = []
    single: dict[str, None] = {}
    for line in region.dropped_lines:
        text = " ".join(line.text.split())
        if repeats(line):
            furniture.append(text)
        elif words(text) and not text.isdigit():
            # A bare number that is no page number is in the region, so the number and
            # passage rules read it.
            single[text] = None
    return furniture, list(single)


def _key(line: DroppedLine) -> str:
    return " ".join(line.text.split()).casefold()


def _masked(line: DroppedLine) -> str:
    return re.sub(r"\d+", "#", _key(line))


def check_text_loss(
    source_id: str, losses: Iterable[TextLoss], accepted: Sequence[AcceptedTextLoss]
) -> SourceTextLoss:
    """Compare the losses of a source with those its manifest entry accepts."""
    refused: list[TextLoss] = []
    covered: list[tuple[TextLoss, str]] = []
    used: Counter[AcceptedTextLoss] = Counter()
    for loss in losses:
        entry = next((entry for entry in accepted if entry.covers(loss)), None)
        if entry is None:
            refused.append(loss)
        else:
            covered.append((loss, entry.reason))
            used[entry] += 1
    return SourceTextLoss(
        source_id=source_id,
        refused=tuple(refused),
        accepted=tuple(covered),
        miscounted=tuple((entry, used[entry]) for entry in accepted if used[entry] != entry.times),
    )


@dataclass(frozen=True)
class TextLossReport:
    """The text loss check of one ingest."""

    sources: tuple[SourceTextLoss, ...]
    # Sources in a format whose reader records no region, so nothing was compared.
    not_checked: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return all(source.passed for source in self.sources)

    def require_passed(self) -> None:
        if not self.passed:
            raise SourceTextLossError("\n".join(self._refusals()))

    def _refusals(self) -> Iterable[str]:
        yield (
            "the rows lost text of the sources; no row was written. Correct the "
            "extraction, or accept the loss in the manifest (docs/source-coverage-check.md):"
        )
        for source in self.sources:
            for loss in source.refused:
                yield f"- {source.source_id}: {loss.kind}, {loss.words} words: {loss.text}"
            for entry, found in source.miscounted:
                yield (
                    f"- {source.source_id}: accepted_text_loss covers {found} losses, not "
                    f"{entry.times}: {entry.words} words: {entry.starts_with}"
                )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "sources_checked": len(self.sources),
            "sources_not_checked": list(self.not_checked),
            "findings": [
                source.to_mapping()
                for source in self.sources
                if source.refused or source.accepted or source.miscounted
            ],
        }
