# Multi-Sequence Pipelines & Resuming

{func}`~chicago_scraper.chicago_scrape` accepts any number of {class}`~chicago_scraper.ChicagoTriple` arguments and executes them in order—rendering a dedicated progress bar for each sequence and sleeping `delay` seconds between sequences.

This is useful when you want to:

- Scrape several categories or domains in one browser session with different pacing or backoff rules.
- Keep a clear per-category breakdown of successes, failures, and skipped targets.
- Detect when an operator pressed **`Q`** (`summary.stopped_by_user`) and print or persist where to resume next time.

## Chaining Multiple Triples

```python
from __future__ import annotations

from playwright.sync_api import Page, sync_playwright

from chicago_scraper import (
    CallbackPageScraper,
    ChicagoTriple,
    SequenceStatus,
    UrlListTargetSequence,
    chicago_scrape,
)


def main() -> None:
    category_a_urls = [
        "https://example.com/books/1",
        "https://example.com/books/2",
        "https://example.com/books/3",
    ]
    category_b_urls = [
        "https://example.com/films/1",
        "https://example.com/films/2",
    ]

    books: list[str] = []
    films: list[str] = []

    books_triple = ChicagoTriple(
        targets=UrlListTargetSequence(
            category_a_urls,
            description="Books",
            delay=1.5,
            wait_until="domcontentloaded",
        ),
        scraper=CallbackPageScraper(lambda page: books.append(page.title())),
        backoff=(3.0, 6.0, 12.0),
    )

    films_triple = ChicagoTriple(
        targets=UrlListTargetSequence(
            category_b_urls,
            description="Films",
            delay=3.0,
            wait_until="domcontentloaded",
        ),
        scraper=CallbackPageScraper(lambda page: films.append(page.title())),
        backoff=(5.0, 15.0),
    )

    with sync_playwright() as p:
        # Use a persistent browser profile so login cookies survive across runs.
        context = p.chromium.launch_persistent_context(
            user_data_dir="./browser-profile",
            headless=False,
        )
        page = context.pages[0] if context.pages else context.new_page()

        summary = chicago_scrape(
            page,
            books_triple,
            films_triple,
            delay=5.0,  # wait 5s between Books and Films
        )
        context.close()

    print(
        f"Done in {summary.elapsed_seconds:.1f}s: "
        f"{summary.total_items} items, {summary.total_failures} failures"
    )

    for seq in summary.sequences:
        print(f"  [{seq.status}] {seq.description}: {seq.items_recorded} ok, {seq.failures} failed")
        if seq.status == SequenceStatus.STOPPED:
            print(f"    -> Resume {seq.description!r} at index {seq.last_index + 1}")
        for skipped in seq.skipped:
            print(f"    -> Skipped #{skipped.index}: {skipped.reason}")


if __name__ == "__main__":
    main()
```

## Resuming After an Early Exit

Notice how `SequenceResult.last_index` tracks the zero-based index of the last target attempted in each sequence (or `-1` if the sequence remained `QUEUED` and never started):

- If a sequence has `status == SequenceStatus.COMPLETED`, you don't need to re-run it.
- If a sequence has `status == SequenceStatus.STOPPED`, slice its URL list starting at `seq.last_index + 1` (or `seq.last_index` if you want to re-attempt an interrupted target).
- If a sequence has `status == SequenceStatus.QUEUED`, none of its URLs were visited yet.
