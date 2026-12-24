from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, NamedTuple, Protocol, runtime_checkable

if TYPE_CHECKING:
    from playwright.sync_api import Page


DEFAULT_TARGET_DELAY: float = 2.0
DEFAULT_SEQUENCE_DELAY: float = 5.0


@runtime_checkable
class TargetSequence(Protocol):
    """Cursor-like protocol representing a sequence of pages to scrape."""

    def description(self) -> str:
        """Return a description of the target sequence for progress displays."""
        ...

    def advance(self, page: Page, current_index: int = -1) -> None:
        """Navigate to the next target entry; raise StopIteration when exhausted."""
        ...

    def reload(self, page: Page, current_index: int = 0) -> None:
        """Attempt to reload the current target during retries."""
        ...

    def check(self, page: Page) -> None:
        """Check the current page for errors or challenges, raising on problems."""
        ...

    def estimate_remaining(self, page: Page, current_index: int = -1) -> int | None:
        """Estimate the number of pages remaining to scrape (or total if current_index == -1)."""
        ...

    def delay_seconds(self) -> float:
        """Return the delay in seconds to wait between consecutive targets (default 2.0)."""
        return DEFAULT_TARGET_DELAY


@runtime_checkable
class PageScraper(Protocol):
    """Protocol for extracting/recording data from a single loaded page."""

    def scrape(self, page: Page) -> None:
        """Scrape the current page, raising ChicagoScraperException subclasses on problems."""
        ...


class ChicagoTriple(NamedTuple):
    """Bundles a target sequence, a page scraper, and a retry backoff schedule."""

    targets: TargetSequence
    scraper: PageScraper
    backoff: Sequence[float] = (5.0, 10.0, 20.0)


class SequenceStatus(StrEnum):
    """Lifecycle status of an individual TargetSequence."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    ABORTED = "aborted"
    STOPPED = "stopped"


@dataclass(frozen=True)
class SkippedTarget:
    """Record of a target skipped during a sequence."""

    index: int
    reason: str


@dataclass
class SequenceResult:
    """Outcome summary for a single TargetSequence."""

    description: str
    status: SequenceStatus
    items_recorded: int = 0
    failures: int = 0
    last_index: int = -1
    skipped: list[SkippedTarget] = field(default_factory=list)
    error: Exception | None = None


@dataclass
class ScrapeSummary:
    """Aggregate summary returned by chicago_scrape."""

    total_items: int = 0
    total_failures: int = 0
    elapsed_seconds: float = 0.0
    stopped_by_user: bool = False
    sequences: list[SequenceResult] = field(default_factory=list)
