from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, NamedTuple, Protocol, runtime_checkable

if TYPE_CHECKING:
    from playwright.sync_api import Page


DEFAULT_TARGET_DELAY: float = 2.0
"""Default delay in seconds waited between consecutive targets in a sequence."""

DEFAULT_SEQUENCE_DELAY: float = 5.0
"""Default delay in seconds waited between consecutive target sequences."""


@runtime_checkable
class TargetSequence(Protocol):
    """Cursor-like protocol representing a sequence of pages to scrape.

    Implementations drive browser navigation across an ordered series of target
    pages. The engine passes a zero-based ``current_index`` (starting at ``-1``
    before the first target is loaded) so stateless or index-driven sequences
    can track their position without duplicating cursor logic.
    """

    def description(self) -> str:
        """Return a human-readable label for the sequence in TUI displays.

        Returns:
            Short descriptive title shown on the sequence progress bar and logs.
        """
        ...

    def advance(self, page: Page, current_index: int = -1) -> None:
        """Navigate ``page`` to the next target entry.

        Args:
            page: Playwright synchronous ``Page`` to navigate.
            current_index: Zero-based index of the last processed target, or
                ``-1`` before the first target has been visited.

        Raises:
            StopIteration: When no more targets remain in the sequence.
            RecoverableTargetError: On a transient navigation failure that
                should be retried according to the triple's backoff schedule.
            RequireHumanIntervention: When operator action is needed in the
                browser before proceeding.
            SkipTarget: When the next target should be skipped without retries.
            UnrecoverableTargetError: On a fatal error that should abort the
                entire scraping session.
        """
        ...

    def reload(self, page: Page, current_index: int = 0) -> None:
        """Reload or re-navigate to the current target during retries.

        Called by the engine after a backoff sleep when :meth:`check` or
        :meth:`PageScraper.scrape` raises :exc:`RecoverableTargetError`.

        Args:
            page: Playwright synchronous ``Page`` to reload.
            current_index: Zero-based index of the target currently being
                retried.
        """
        ...

    def check(self, page: Page) -> None:
        """Inspect the loaded page for errors, rate limits, or challenges.

        Called after every successful :meth:`advance` or :meth:`reload`, and
        again immediately after the operator resumes from
        :exc:`RequireHumanIntervention`.

        Args:
            page: Playwright synchronous ``Page`` currently loaded.

        Raises:
            RequireHumanIntervention: If a CAPTCHA, login wall, or other manual
                challenge is detected.
            RecoverableTargetError: If a transient error page is shown.
            SkipTarget: If the page represents a missing or unscrapeable item.
            UnrecoverableTargetError: If a fatal condition is detected.
        """
        ...

    def estimate_remaining(self, page: Page, current_index: int = -1) -> int | None:
        """Estimate the number of targets remaining after ``current_index``.

        Args:
            page: Playwright synchronous ``Page`` currently loaded.
            current_index: Zero-based index of the most recently processed
                target, or ``-1`` before the sequence begins (in which case the
                returned value represents the initial total).

        Returns:
            Non-negative count of remaining targets, or ``None`` if the total
            length is unknown (the TUI progress bar displays ``completed/?``).
        """
        ...

    def delay_seconds(self) -> float:
        """Return the delay in seconds to wait between consecutive targets.

        Called before advancing to each target after the first (skipped if
        :meth:`estimate_remaining` returned ``0``).

        Returns:
            Non-negative wait duration in seconds (defaults to
            :data:`DEFAULT_TARGET_DELAY`).
        """
        return DEFAULT_TARGET_DELAY


@runtime_checkable
class PageScraper(Protocol):
    """Protocol for extracting or recording data from a single loaded page."""

    def scrape(self, page: Page) -> None:
        """Extract and record data from the currently loaded page.

        Args:
            page: Playwright synchronous ``Page`` that has already passed
                :meth:`TargetSequence.check`.

        Raises:
            RecoverableTargetError: If extraction failed transiently and the
                target should be reloaded and retried.
            RequireHumanIntervention: If operator action is required before
                scraping can proceed.
            SkipTarget: If this target should be skipped without retrying.
            UnrecoverableTargetError: If a fatal error should abort the session.
        """
        ...


class ChicagoTriple(NamedTuple):
    """Bundles a target sequence, a page scraper, and a retry backoff schedule.

    Attributes:
        targets: :class:`TargetSequence` controlling navigation and page checks.
        scraper: :class:`PageScraper` invoked on each verified target page.
        backoff: Sequence of non-negative sleep durations (in seconds) between
            retry attempts when :exc:`RecoverableTargetError` is raised. The
            number of retries equals ``len(backoff)``. Defaults to
            ``(5.0, 10.0, 20.0)``.
    """

    targets: TargetSequence
    scraper: PageScraper
    backoff: Sequence[float] = (5.0, 10.0, 20.0)


class SequenceStatus(StrEnum):
    """Lifecycle status of an individual :class:`TargetSequence`."""

    QUEUED = "queued"
    """Waiting to start."""

    RUNNING = "running"
    """Currently executing."""

    COMPLETED = "completed"
    """Finished all targets (``advance()`` raised ``StopIteration``)."""

    ABORTED = "aborted"
    """Halted by an :exc:`UnrecoverableTargetError` or unexpected exception."""

    STOPPED = "stopped"
    """Stopped cleanly by the operator pressing ``Q`` or ``Ctrl+C``."""


@dataclass(frozen=True)
class SkippedTarget:
    """Record of a target skipped during a sequence.

    Attributes:
        index: Zero-based target index within the sequence.
        reason: Human-readable explanation for why the target was skipped.
    """

    index: int
    reason: str


@dataclass
class SequenceResult:
    """Outcome summary for a single :class:`TargetSequence`.

    Attributes:
        description: Display description returned by
            :meth:`TargetSequence.description`.
        status: Final :class:`SequenceStatus` of the sequence.
        items_recorded: Number of targets successfully scraped.
        failures: Number of targets skipped or failed after exhausting retries.
        last_index: Zero-based index of the last target attempted, or ``-1`` if
            no targets were attempted.
        skipped: Ordered list of :class:`SkippedTarget` records for every failed
            or skipped target.
        error: Fatal exception that aborted the sequence, if
            ``status == SequenceStatus.ABORTED``.
    """

    description: str
    status: SequenceStatus
    items_recorded: int = 0
    failures: int = 0
    last_index: int = -1
    skipped: list[SkippedTarget] = field(default_factory=list)
    error: Exception | None = None


@dataclass
class ScrapeSummary:
    """Aggregate summary returned by :func:`chicago_scrape`.

    Attributes:
        total_items: Total targets successfully scraped across all sequences.
        total_failures: Total targets skipped or failed across all sequences.
        elapsed_seconds: Total wall-clock duration of the scraping session.
        stopped_by_user: ``True`` if the operator exited early via ``Q`` or
            ``Ctrl+C``.
        sequences: Per-sequence :class:`SequenceResult` entries in execution
            order.
    """

    total_items: int = 0
    total_failures: int = 0
    elapsed_seconds: float = 0.0
    stopped_by_user: bool = False
    sequences: list[SequenceResult] = field(default_factory=list)
