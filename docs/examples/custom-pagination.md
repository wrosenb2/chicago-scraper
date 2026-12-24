# Custom Pagination (`TargetSequence`)

Not every site exposes a static list of URLs up front. Many search interfaces and dashboards require clicking a **"Next"** button, advancing through cursor-based pagination, or interacting with client-side filters.

Implementing the {class}`~chicago_scraper.TargetSequence` protocol lets you drive arbitrary Playwright navigation while keeping all of `chicago-scraper`'s TUI, retry, and human-intervention machinery.

## Paginated Results Sequence

In this example:

- Target `#0` (`current_index == -1`) opens `start_url`.
- Subsequent targets click `a.next-page` until the link disappears or becomes disabled, at which point `advance()` raises `StopIteration`.
- Because the total number of result pages isn't known ahead of time, `estimate_remaining()` returns `None` (the TUI displays `completed/?` and snaps to 100% once `StopIteration` is raised).
- `check()` pauses for human intervention if the site redirects to a login wall or displays a CAPTCHA.

```python
from __future__ import annotations

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

from chicago_scraper import (
    CallbackPageScraper,
    ChicagoTriple,
    RecoverableTargetError,
    RequireHumanIntervention,
    chicago_scrape,
)


class PaginatedSearchSequence:
    """TargetSequence that clicks through a paginated search listing."""

    def __init__(
        self,
        start_url: str,
        *,
        description: str = "Search Results",
        next_selector: str = "a[rel='next']",
        max_pages: int | None = None,
        delay: float = 2.5,
    ) -> None:
        self._start_url = start_url
        self._description = description
        self._next_selector = next_selector
        self._max_pages = max_pages
        self._delay = delay

    def description(self) -> str:
        return self._description

    def advance(self, page: Page, current_index: int = -1) -> None:
        next_index = current_index + 1
        if self._max_pages is not None and next_index >= self._max_pages:
            raise StopIteration

        try:
            if current_index == -1:
                page.goto(self._start_url, wait_until="domcontentloaded", timeout=20_000)
                return

            next_button = page.locator(self._next_selector).first
            if next_button.count() == 0 or not next_button.is_visible():
                raise StopIteration
            if next_button.is_disabled():
                raise StopIteration

            next_button.click(timeout=10_000)
            page.wait_for_load_state("domcontentloaded", timeout=20_000)
        except PlaywrightTimeoutError as exc:
            raise RecoverableTargetError(f"Pagination navigation timed out: {exc}") from exc

    def reload(self, page: Page, current_index: int = 0) -> None:
        try:
            page.reload(wait_until="domcontentloaded", timeout=20_000)
        except PlaywrightTimeoutError as exc:
            raise RecoverableTargetError(f"Page reload timed out: {exc}") from exc

    def check(self, page: Page) -> None:
        if "/login" in page.url:
            raise RequireHumanIntervention(
                "Session expired — login required",
                detail="Sign in inside the browser window and navigate back to the results, then press [R].",
            )
        if page.locator("iframe[src*='captcha']").count() > 0:
            raise RequireHumanIntervention(
                "CAPTCHA challenge detected",
                detail="Solve the CAPTCHA in the browser window, then press [R] to continue.",
            )

    def estimate_remaining(self, page: Page, current_index: int = -1) -> int | None:
        if self._max_pages is not None:
            return max(0, self._max_pages - (current_index + 1))
        return None

    def delay_seconds(self) -> float:
        return self._delay


def main() -> None:
    listings: list[dict[str, str]] = []

    def extract_cards(page: Page) -> None:
        for card in page.locator(".result-card").all():
            listings.append(
                {
                    "title": card.locator("h2").inner_text().strip(),
                    "href": card.locator("a").get_attribute("href") or "",
                }
            )

    triple = ChicagoTriple(
        targets=PaginatedSearchSequence(
            "https://example.com/search?q=widgets",
            description="Widget Search Pages",
            delay=2.0,
        ),
        scraper=CallbackPageScraper(extract_cards),
        backoff=(5.0, 15.0, 30.0),
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        summary = chicago_scrape(page, triple)
        browser.close()

    print(f"Scraped {len(listings)} listings across {summary.total_items} pages.")


if __name__ == "__main__":
    main()
```

:::{tip}
Because `TargetSequence` is a `@runtime_checkable` `Protocol`, `PaginatedSearchSequence` does not need to inherit from any base class. You can verify conformance in unit tests with `assert isinstance(seq, TargetSequence)`.
:::
