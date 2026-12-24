from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Literal

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from chicago_scraper.exceptions import RecoverableTargetError
from chicago_scraper.types import DEFAULT_TARGET_DELAY

if TYPE_CHECKING:
    from playwright.sync_api import Page


WaitUntilState = Literal["commit", "domcontentloaded", "load", "networkidle"]


class UrlListTargetSequence:
    """Simple TargetSequence backed by a static list of URLs."""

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
        """Return the immutable sequence of URLs."""
        return tuple(self._urls)

    def description(self) -> str:
        return self._description

    def advance(self, page: Page, current_index: int = -1) -> None:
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
        try:
            page.reload(**self._nav_kwargs)
        except PlaywrightTimeoutError as exc:
            if self._retry_on_timeout:
                raise RecoverableTargetError(f"Reload timed out: {exc}") from exc
            raise

    def check(self, page: Page) -> None:
        if self._check_fn is not None:
            self._check_fn(page)

    def estimate_remaining(self, page: Page, current_index: int = -1) -> int:
        return max(0, len(self._urls) - (current_index + 1))

    def delay_seconds(self) -> float:
        return self._delay


class CallbackPageScraper:
    """PageScraper adapter wrapping a plain callable ``(page: Page) -> None``."""

    def __init__(self, fn: Callable[[Page], None]) -> None:
        self._fn = fn

    def scrape(self, page: Page) -> None:
        self._fn(page)
