"""State-specific source-first corpus adapters."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import islice


@dataclass
class SectionAttempts[Gap]:
    """Keep the first failure only until a listing yields a usable section."""

    limit: int | None = None
    pending: dict[str, Gap] = field(default_factory=dict)
    written: set[str] = field(default_factory=set)

    def defer_gap(self, citation: str, gap: Gap) -> None:
        if citation not in self.written:
            self.pending.setdefault(citation, gap)

    def record_success(self, citation: str) -> None:
        self.pending.pop(citation, None)
        self.written.add(citation)

    def fetch_batches[Target, Result](
        self,
        targets: Iterable[Target],
        fetch: Callable[[list[Target]], list[Result]],
    ) -> Iterator[Result]:
        """Refill a limited batch after failures without fetching past the limit."""
        remaining = iter(targets)
        while True:
            size = None if self.limit is None else max(0, self.limit - len(self.written))
            batch = list(islice(remaining, size))
            if not batch:
                return
            yield from fetch(batch)
