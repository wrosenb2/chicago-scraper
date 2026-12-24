# Error Recovery & Incremental CSV/JSONL

Long scraping sessions should write extracted records to disk as they arrive so nothing is lost if the operator quits early (`Q`) or an unrecoverable error occurs.

This example combines:

1. A **stateful `PageScraper`** that appends each record to a JSONL file and flushes immediately.
2. **Explicit exception signaling** for all three non-fatal conditions:
   - **Rate limit / HTTP 429 banner** → {exc}`~chicago_scraper.RecoverableTargetError` (triggers backoff + reload).
   - **404 / removed item** → {exc}`~chicago_scraper.SkipTarget` (skips immediately without burning retries).
   - **CAPTCHA / MFA wall** → {exc}`~chicago_scraper.RequireHumanIntervention` (pauses and rings the bell).

## Full Example

```python
from __future__ import annotations

import json
from pathlib import Path
from typing import TextIO

from playwright.sync_api import Page, sync_playwright

from chicago_scraper import (
    ChicagoTriple,
    RecoverableTargetError,
    RequireHumanIntervention,
    SkipTarget,
    UrlListTargetSequence,
    chicago_scrape,
)


def check_page_health(page: Page) -> None:
    """Classify common anti-bot, rate-limit, and missing-page responses."""
    body_text = page.locator("body").inner_text().lower()

    if "verify you are human" in body_text or "captcha" in body_text:
        raise RequireHumanIntervention(
            "Human verification challenge",
            detail="Complete the verification in the browser window, then press [R].",
        )

    if "too many requests" in body_text or "rate limit" in body_text:
        raise RecoverableTargetError("Rate limit banner displayed (429)")

    if "page not found" in body_text or page.locator(".status-404").count() > 0:
        raise SkipTarget("Listing no longer exists (404)")


class JsonlItemScraper:
    """Stateful PageScraper that writes one JSON object per line and flushes immediately."""

    def __init__(self, output_path: Path) -> None:
        self._output_path = output_path
        self._fp: TextIO | None = None

    def __enter__(self) -> JsonlItemScraper:
        self._output_path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = self._output_path.open("a", encoding="utf-8")
        return self

    def __exit__(self, *_: object) -> None:
        if self._fp is not None:
            self._fp.close()
            self._fp = None

    def scrape(self, page: Page) -> None:
        assert self._fp is not None, "Use JsonlItemScraper as a context manager"

        title_loc = page.locator("h1").first
        if title_loc.count() == 0:
            raise SkipTarget("Missing <h1> title element")

        price_loc = page.locator("[data-testid='price']").first
        if price_loc.count() == 0:
            # Treat missing dynamic price widget as transient; reload and retry.
            raise RecoverableTargetError("Price widget failed to render")

        record = {
            "url": page.url,
            "title": title_loc.inner_text().strip(),
            "price": price_loc.inner_text().strip(),
        }
        self._fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fp.flush()


def main() -> None:
    urls = [
        "https://example.com/items/101",
        "https://example.com/items/102",
        "https://example.com/items/103",
    ]

    output_file = Path("output/items.jsonl")

    with JsonlItemScraper(output_file) as scraper, sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        triple = ChicagoTriple(
            targets=UrlListTargetSequence(
                urls,
                description="Catalog Items",
                delay=2.0,
                check_fn=check_page_health,
                wait_until="domcontentloaded",
                timeout=20_000,
            ),
            scraper=scraper,
            backoff=(10.0, 30.0, 60.0),  # generous backoff for rate limits
        )

        summary = chicago_scrape(page, triple)
        browser.close()

    print(f"Wrote {summary.total_items} records to {output_file}")
    if summary.total_failures:
        print(f"Skipped {summary.total_failures} targets:")
        for skipped in summary.sequences[0].skipped:
            print(f"  - index {skipped.index} ({urls[skipped.index]}): {skipped.reason}")


if __name__ == "__main__":
    main()
```

:::{note}
Opening the output file in append mode (`"a"`) and calling `flush()` after every target ensures previously scraped records are safely persisted even if you press `Q` or hit an unexpected exception halfway through a long run.
:::
