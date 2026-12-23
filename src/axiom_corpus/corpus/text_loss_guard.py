"""Refuse an official-document ingest whose rows lost a passage of a source.

``source_coverage`` measures which words of a source reached its rows. This module
turns that measure into a rule for every new ingest: a missing passage of
``PASSAGE_WORDS`` words or more stops the run, before any row is written, unless the
manifest accepts that passage and gives the reason::

    accepted_text_loss:
      - starts_with: Click here to see this page in full context
        words: 10
        reason: Link text of the help viewer, not part of the policy.

``starts_with`` is the opening of the passage as the refusal prints it, and ``words``
its number of missing words, so an acceptance never covers a loss that grew or moved.
One entry covers each passage with that opening and length. An entry that covers
nothing is an error too: it hides that the source or the reader changed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from axiom_corpus.corpus.source_coverage import MissingRun, SourceCoverage

# The shortest missing passage that stops an ingest. In a sample of 1,593 documents
# of older scopes, 7% had one. Shorter ones were mostly headings that a page repeats.
PASSAGE_WORDS = 8

_ACCEPTANCE_KEYS = {"starts_with", "words", "reason"}


class SourceTextLossError(ValueError):
    """An ingest lost passages of its sources and the manifest does not accept them."""


@dataclass(frozen=True)
class AcceptedTextLoss:
    """A missing passage that the manifest accepts, with the reason."""

    starts_with: str
    words: int
    reason: str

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
        if not isinstance(entry, Mapping) or set(entry) != _ACCEPTANCE_KEYS:
            raise ValueError(
                f"an accepted_text_loss entry needs exactly {sorted(_ACCEPTANCE_KEYS)}: {entry!r}"
            )
        starts_with, count, reason = entry["starts_with"], entry["words"], entry["reason"]
        for name, text in (("starts_with", starts_with), ("reason", reason)):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"accepted_text_loss {name} must be text: {entry!r}")
        if not isinstance(count, int) or isinstance(count, bool) or count < PASSAGE_WORDS:
            raise ValueError(
                f"accepted_text_loss words must be a whole number of at least {PASSAGE_WORDS}: "
                f"{entry!r}"
            )
        return cls(starts_with=" ".join(starts_with.split()), words=count, reason=reason.strip())

    def covers(self, passage: MissingRun) -> bool:
        return passage.words == self.words and passage.text.startswith(self.starts_with)


@dataclass(frozen=True)
class SourceTextLoss:
    """The missing passages of one source, and what its manifest entry accepts."""

    source_id: str
    refused: tuple[MissingRun, ...] = ()
    accepted: tuple[tuple[MissingRun, str], ...] = ()
    unused: tuple[AcceptedTextLoss, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.refused and not self.unused

    def to_mapping(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "refused": [{"words": run.words, "text": run.text} for run in self.refused],
            "accepted": [
                {"words": run.words, "text": run.text, "reason": reason}
                for run, reason in self.accepted
            ],
            "unused_acceptances": [entry.starts_with for entry in self.unused],
        }


def check_text_loss(
    source_id: str, figures: SourceCoverage, accepted: Sequence[AcceptedTextLoss]
) -> SourceTextLoss:
    """Compare the missing passages of a source with those its manifest accepts.

    ``figures`` must hold every missing run, not only the longest ones.
    """
    refused: list[MissingRun] = []
    covered: list[tuple[MissingRun, str]] = []
    used: set[AcceptedTextLoss] = set()
    for run in sorted(figures.longest_missing_runs, key=lambda run: run.offset):
        if run.words < PASSAGE_WORDS:
            continue
        entry = next((entry for entry in accepted if entry.covers(run)), None)
        if entry is None:
            refused.append(run)
        else:
            covered.append((run, entry.reason))
            used.add(entry)
    return SourceTextLoss(
        source_id=source_id,
        refused=tuple(refused),
        accepted=tuple(covered),
        unused=tuple(entry for entry in accepted if entry not in used),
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
            f"the rows lost passages of {PASSAGE_WORDS} words or more; no row was written. "
            "Correct the extraction, or accept the loss in the manifest "
            "(docs/source-coverage-check.md):"
        )
        for source in self.sources:
            for run in source.refused:
                yield f"- {source.source_id}: {run.words} words: {run.text}"
            for entry in source.unused:
                yield (
                    f"- {source.source_id}: accepted_text_loss covers no passage: "
                    f"{entry.words} words: {entry.starts_with}"
                )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "passage_words": PASSAGE_WORDS,
            "sources_checked": len(self.sources),
            "sources_not_checked": list(self.not_checked),
            "findings": [
                source.to_mapping()
                for source in self.sources
                if source.refused or source.accepted or source.unused
            ],
        }
