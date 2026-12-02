"""Abstract base class for storage backends."""

from abc import ABC, abstractmethod
from datetime import date

from axiom_corpus.models import SearchResult, Section, TitleInfo


class UnsupportedAsOfError(ValueError):
    """Raised when a storage backend cannot serve a dated statute lookup."""

    def __init__(self) -> None:
        super().__init__("Omit as_of for statute lookups.")


class StorageBackend(ABC):
    """Abstract storage backend interface."""

    @abstractmethod
    def store_section(self, section: Section) -> None:
        """Store a section in the database."""
        pass

    @abstractmethod
    def get_section(
        self,
        title: int,
        section: str,
        subsection: str | None = None,
        as_of: date | None = None,
    ) -> Section | None:
        """Retrieve a section by citation.

        Raise UnsupportedAsOfError if the backend cannot honor a supplied date.
        """
        pass

    @abstractmethod
    def search(
        self,
        query: str,
        title: int | None = None,
        limit: int = 20,
    ) -> list[SearchResult]:
        """Full-text search across sections."""
        pass

    @abstractmethod
    def list_titles(self) -> list[TitleInfo]:
        """List all available titles with metadata."""
        pass

    @abstractmethod
    def get_references_to(self, title: int, section: str) -> list[str]:
        """Get sections that this section references."""
        pass

    @abstractmethod
    def get_referenced_by(self, title: int, section: str) -> list[str]:
        """Get sections that reference this section."""
        pass
