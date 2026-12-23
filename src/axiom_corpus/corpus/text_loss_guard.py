"""Refuse an official-document ingest whose rows lost text of a source.

``source_coverage`` records what the reader read from a source and what a filter of the
manifest dropped. This module turns that record into three rules for every new ingest.
The run stops, before any row is written, when

- a passage of ``PASSAGE_WORDS`` words or more did not reach a row;
- a number of the source is in no row of that source; or
- a filter dropped a line that does not repeat from page to page. Page furniture
  repeats. A line of the rule that only looks like a page header does not.

The manifest can accept a loss, with the reason::

    accepted_text_loss:
      - starts_with: Click here to see this page in full context
        words: 10
        digest: 5f0c7a1be2d4
        reason: Link text of the help viewer, not part of the policy.

``starts_with`` is the opening of the lost text (the whole number for a number) and
``words`` its number of words. One entry can cover several losses with ``times``, for
example 141 lines "Page 135", "Page 136" and so on. ``digest`` stands for the whole text
of every loss that the entry covers, so an acceptance does not cover a loss that grew,
changed or got company. The refusal prints all of these values.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from axiom_corpus.corpus.source_coverage import (
    NUMBER,
    DroppedLine,
    SourceCoverage,
    SourceRegion,
    missing_numbers,
    words,
)

# The shortest missing passage that stops an ingest. See docs/source-coverage-check.md
# for the sample of older documents behind it.
PASSAGE_WORDS = 8
# A dropped line is page furniture when it repeats on this many pages of the file, or on
# both pages of a two-page file: the same words, or the same words with other digits (a
# page number) at the same height. In a source without pages nothing is page furniture.
REPEAT_PAGES = 3
SAME_HEIGHT_POINTS = 3.0
DIGEST_LENGTH = 12

LossKind = Literal["passage", "number", "dropped line"]
_ACCEPTANCE_KEYS = {"starts_with", "words", "digest", "reason"}
_OPTIONAL_ACCEPTANCE_KEYS = {"times"}


class SourceTextLossError(ValueError):
    """An ingest lost text of its sources and the manifest does not accept it."""


@dataclass(frozen=True)
class TextLoss:
    """One lost passage, number or dropped line of a source."""

    kind: LossKind
    words: int
    text: str
    # The whole lost text, where ``text`` leaves out its middle.
    full_text: str = field(default="", compare=False, repr=False)

    @property
    def whole(self) -> str:
        return " ".join((self.full_text or self.text).split())

    def to_mapping(self) -> dict[str, Any]:
        return {"kind": self.kind, "words": self.words, "text": self.text}


@dataclass(frozen=True)
class AcceptedTextLoss:
    """A loss that the manifest accepts, with the reason."""

    starts_with: str
    words: int
    digest: str
    reason: str
    times: int = 1

    @classmethod
    def from_manifest(cls, value: object) -> tuple[AcceptedTextLoss, ...]:
        """Read the ``accepted_text_loss`` list of one manifest document."""
        if value is None:
            return ()
        if not isinstance(value, list):
            raise ValueError("accepted_text_loss must be a list")
        entries = tuple(cls._from_mapping(entry) for entry in value)
        if len({(entry.starts_with, entry.words) for entry in entries}) < len(entries):
            raise ValueError("two accepted_text_loss entries have the same starts_with and words")
        return entries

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
        digest = entry["digest"]
        for name, text in (("starts_with", starts_with), ("digest", digest), ("reason", reason)):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"accepted_text_loss {name} must be quoted text: {entry!r}")
        times = entry.get("times", 1)
        for name, number in (("words", count), ("times", times)):
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                raise ValueError(f"accepted_text_loss {name} must be a whole number: {entry!r}")
        return cls(
            starts_with=" ".join(starts_with.split()),
            words=count,
            digest=digest.strip(),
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
    # Entries that do not match the losses they cover, with the number of those losses and
    # their digest.
    mismatched: tuple[tuple[AcceptedTextLoss, int, str], ...] = ()

    @property
    def passed(self) -> bool:
        return not self.refused and not self.mismatched

    def to_mapping(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "refused": [loss.to_mapping() for loss in self.refused],
            "accepted": [{**loss.to_mapping(), "reason": reason} for loss, reason in self.accepted],
            "mismatched_acceptances": [
                {"starts_with": entry.starts_with, "times": found, "digest": digest}
                for entry, found, digest in self.mismatched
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
        TextLoss("passage", run.words, run.text, run.full_text)
        for run in sorted(figures.longest_missing_runs, key=lambda run: run.offset)
        if run.words >= PASSAGE_WORDS
    ]
    page_numbers, single = _split_dropped_lines(region)
    lost_numbers = missing_numbers(
        region.texts,
        extracted,
        set_aside=[*region.set_aside, *region.printed_labels, *page_numbers],
        outside_runs_of=PASSAGE_WORDS,
    )
    return (
        *passages,
        *(TextLoss("number", 1, number) for number in lost_numbers),
        *(TextLoss("dropped line", len(words(line)), line) for line in single),
    )


def _split_dropped_lines(region: SourceRegion) -> tuple[list[str], list[str]]:
    """The dropped bare numbers that are page numbers, and the lines that are no furniture."""
    needed = 2 if region.page_count == 2 else REPEAT_PAGES
    exact: dict[str, set[int]] = defaultdict(set)
    placed: dict[str, list[DroppedLine]] = defaultdict(list)
    for line in (*region.dropped_lines, *region.dropped_cells, *region.other_lines):
        if line.page is not None:
            exact[_key(line)].add(line.page)
            if line.height is not None:
                placed[_masked(line)].append(line)

    def repeats(line: DroppedLine) -> bool:
        if line.page is None:
            return False
        has_letters = re.search(r"[^\W\d_]", line.text) is not None
        if has_letters and len(exact[_key(line)]) >= needed:
            return True
        height = line.height
        if height is None:
            return False
        same_place = [
            other
            for other in placed[_masked(line)]
            if other.height is not None and abs(other.height - height) <= SAME_HEIGHT_POINTS
        ]
        if has_letters:
            return len({other.page for other in same_place}) >= needed
        # Without letters the line can be an amount. It is furniture when it is the same
        # text in the same place, or when a number in it counts the pages.
        steps = _page_steps(line)
        same_text = not line.text.strip().isdigit() and [
            other for other in same_place if _key(other) == _key(line)
        ]
        groups = [same_text or []]
        groups += [
            [other for other in same_place if _page_steps(other)[index] == step]
            for index, step in enumerate(steps)
            if step is not None
        ]
        if line.text.strip().isdigit():
            # The page numbers can start again in every chapter.
            places = {
                (other.page or 0, int(other.text))
                for other in same_place
                if other.text.strip().isdigit()
            }
            counts_on = {
                (page, number)
                for page, number in places
                if {(page - 1, number - 1), (page + 1, number + 1)} & places
            }
            if (line.page, int(line.text)) in counts_on:
                groups.append([other for other in same_place if other.page in dict(counts_on)])
        return any(len({other.page for other in group}) >= needed for group in groups)

    return (
        [line.text for line in region.dropped_cells if repeats(line)],
        [
            " ".join(line.text.split())
            for line in region.dropped_lines
            if words(line.text) and not repeats(line)
        ],
    )


def _key(line: DroppedLine) -> str:
    return " ".join(line.text.split()).casefold()


def _masked(line: DroppedLine) -> str:
    return NUMBER.sub("#", _key(line))


def _page_steps(line: DroppedLine) -> list[int | None]:
    """How far each number of the line is from its page: the same on every page for a page
    number. ``None`` for a number with a point or a comma, which counts no pages."""
    return [
        int(number) - (line.page or 0) if number.isdigit() else None
        for number in NUMBER.findall(_key(line))
    ]


def _digest(losses: Iterable[TextLoss]) -> str:
    text = "\n".join(loss.whole for loss in losses)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:DIGEST_LENGTH]


def check_text_loss(
    source_id: str, losses: Iterable[TextLoss], accepted: Sequence[AcceptedTextLoss]
) -> SourceTextLoss:
    """Compare the losses of a source with those its manifest entry accepts."""
    refused: list[TextLoss] = []
    covered: list[tuple[TextLoss, str]] = []
    found: dict[AcceptedTextLoss, list[TextLoss]] = {entry: [] for entry in accepted}
    # A loss belongs to the entry that quotes most of it.
    entries = sorted(accepted, key=lambda entry: -len(entry.starts_with))
    for loss in losses:
        entry = next((entry for entry in entries if entry.covers(loss)), None)
        if entry is None:
            refused.append(loss)
        else:
            covered.append((loss, entry.reason))
            found[entry].append(loss)
    return SourceTextLoss(
        source_id=source_id,
        refused=tuple(refused),
        accepted=tuple(covered),
        mismatched=tuple(
            (entry, len(group), _digest(group))
            for entry, group in found.items()
            if len(group) != entry.times or _digest(group) != entry.digest
        ),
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
            groups: dict[tuple[str, str], list[TextLoss]] = defaultdict(list)
            for loss in source.refused:
                groups[(loss.kind, loss.whole)].append(loss)
            for group in groups.values():
                loss = group[0]
                times = f", times {len(group)}" if len(group) > 1 else ""
                yield (
                    f"- {source.source_id}: {loss.kind}, words {loss.words}{times}, "
                    f"digest {_digest(group)}: {loss.text}"
                )
            for entry, found, digest in source.mismatched:
                yield (
                    f"- {source.source_id}: accepted_text_loss has times {entry.times} and digest "
                    f"{entry.digest}, but covers times {found}, digest {digest}: "
                    f"words {entry.words}: {entry.starts_with}"
                )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "sources_checked": len(self.sources),
            "sources_not_checked": list(self.not_checked),
            "findings": [
                source.to_mapping()
                for source in self.sources
                if source.refused or source.accepted or source.mismatched
            ],
        }
