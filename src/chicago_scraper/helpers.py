from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Literal

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from chicago_scraper.exceptions import RecoverableTargetError
from chicago_scraper.types import DEFAULT_TARGET_DELAY

if TYPE_CHECKING:
    from playwright.sync_api import Page


WaitUntilState = Literal["commit", "domcontentloaded", "load", "networkidle"]
"""Playwright navigation readiness state passed to ``page.goto()`` and ``page.reload()``."""


class UrlListTargetSequence:
    """Simple :class:`~chicago_scraper.TargetSequence` backed by a static list of URLs.

    Navigates sequentially through ``urls`` using ``page.goto()`` and retries
    with ``page.reload()``. By default, Playwright navigation timeouts are
    converted to :exc:`~chicago_scraper.RecoverableTargetError` so the engine
    retries them according to the triple's backoff schedule.

    Args:
        urls: Ordered sequence of URLs to visit. Copied internally on init.
        description: Display label shown in the Rich TUI progress bar.
        delay: Seconds to wait between consecutive URLs (default
            :data:`~chicago_scraper.types.DEFAULT_TARGET_DELAY`).
        check_fn: Optional callback ``(page: Page) -> None`` invoked by
            :meth:`check` after each navigation or reload.
        wait_until: Optional Playwright ``wait_until`` lifecycle event passed
            to ``page.goto()`` and ``page.reload()``.
        timeout: Optional Playwright navigation timeout in milliseconds.
        retry_on_timeout: If ``True`` (default), convert Playwright
            ``TimeoutError`` into :exc:`~chicago_scraper.RecoverableTargetError`
            so retries run automatically. If ``False``, timeout errors propagate
            and abort the session.

    Raises:
        ValueError: If ``delay`` is negative.
    """

    def __init__(
        self,
        urls: Sequence[str],
        description: str = "URLs",
        *,
        delay: float = DEFAULT_TARGET_DELAY,
        check_fn: Callable[[Page], None] | None = None,
        wait_until: WaitUntilState | None = None,
        timeout: float | None = None,
        retry_on_timeout: bool = True,
    ) -> None:
        if delay < 0:
            raise ValueError(f"Target delay must be non-negative; got {delay!r}.")
        self._urls = list(urls)
        self._description = description
        self._delay = float(delay)
        self._check_fn = check_fn
        self._retry_on_timeout = retry_on_timeout
        self._nav_kwargs: dict[str, Any] = {}
        if wait_until is not None:
            self._nav_kwargs["wait_until"] = wait_until
        if timeout is not None:
            self._nav_kwargs["timeout"] = timeout

    @property
    def urls(self) -> tuple[str, ...]:
        """Return the immutable tuple of configured URLs."""
        return tuple(self._urls)

    def description(self) -> str:
        """Return the configured sequence description."""
        return self._description

    def advance(self, page: Page, current_index: int = -1) -> None:
        """Navigate to the next URL in the list.

        Args:
            page: Playwright synchronous ``Page`` to navigate.
            current_index: Index of the previous URL, or ``-1`` before the first.

        Raises:
            StopIteration: When all URLs have been visited.
            RecoverableTargetError: On Playwright timeout when
                ``retry_on_timeout=True``.
        """
        next_index = current_index + 1
        if next_index < 0 or next_index >= len(self._urls):
            raise StopIteration
        try:
            page.goto(self._urls[next_index], **self._nav_kwargs)
        except PlaywrightTimeoutError as exc:
            if self._retry_on_timeout:
                raise RecoverableTargetError(f"Navigation timed out: {exc}") from exc
            raise

    def reload(self, page: Page, current_index: int = 0) -> None:
        """Reload the current page during a retry attempt.

        Args:
            page: Playwright synchronous ``Page`` to reload.
            current_index: Zero-based index of the current target.

        Raises:
            RecoverableTargetError: On Playwright timeout when
                ``retry_on_timeout=True``.
        """
        try:
            page.reload(**self._nav_kwargs)
        except PlaywrightTimeoutError as exc:
            if self._retry_on_timeout:
                raise RecoverableTargetError(f"Reload timed out: {exc}") from exc
            raise

    def check(self, page: Page) -> None:
        """Run ``check_fn(page)`` if one was provided."""
        if self._check_fn is not None:
            self._check_fn(page)

    def estimate_remaining(self, page: Page, current_index: int = -1) -> int:
        """Return the exact number of URLs remaining after ``current_index``."""
        return max(0, len(self._urls) - (current_index + 1))

    def delay_seconds(self) -> float:
        """Return the configured inter-target delay in seconds."""
        return self._delay


class CallbackPageScraper:
    """Adapter wrapping a plain callable ``(page: Page) -> None`` as a :class:`PageScraper`.

    Args:
        fn: Callable invoked with the active Playwright ``Page`` for each target.
    """

    def __init__(self, fn: Callable[[Page], None]) -> None:
        self._fn = fn

    def scrape(self, page: Page) -> None:
        """Invoke the wrapped callable on ``page``."""
        self._fn(page)
