# Getting Started

This guide walks through installing `chicago-scraper`, running your first human-supervised scrape, and controlling an active session from the terminal.

## Requirements

- **Python 3.12+**
- A Playwright browser binary (such as Chromium)

## Installation

Add `chicago-scraper` to your project with `uv`:

```bash
uv add chicago-scraper
uv run playwright install chromium
```

Or install with `pip`:

```bash
pip install chicago-scraper
playwright install chromium
```

## Quick Start

A typical script creates a Playwright browser window (`headless=False` so you can see and interact with pages), builds one or more {class}`~chicago_scraper.ChicagoTriple` instances, and passes them to {func}`~chicago_scraper.chicago_scrape`:

```python
from playwright.sync_api import Page, sync_playwright

from chicago_scraper import (
    CallbackPageScraper,
    ChicagoTriple,
    RequireHumanIntervention,
    UrlListTargetSequence,
    chicago_scrape,
)


def check_page(page: Page) -> None:
    if "captcha" in page.content().lower():
        raise RequireHumanIntervention(
            "CAPTCHA detected",
            detail="Solve the challenge in the browser window, then press [R].",
        )


results: list[str] = []

triple = ChicagoTriple(
    targets=UrlListTargetSequence(
        urls=[
            "https://example.com",
            "https://www.iana.org/domains/reserved",
        ],
        description="Example Pages",
        delay=2.0,  # wait 2s between targets (default: 2.0s)
        check_fn=check_page,
    ),
    scraper=CallbackPageScraper(lambda page: results.append(page.title())),
    backoff=[5.0, 10.0, 20.0],
)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()

    summary = chicago_scrape(
        page,
        triple,
        delay=5.0,  # wait 5s between sequences (default: 5.0s)
        bell=True,  # emit terminal BEL on intervention (default: True)
    )

    # You still own page, context, and browser after chicago_scrape returns.
    browser.close()

print(f"Recorded {summary.total_items} items ({summary.total_failures} failures)")
print(results)
```

## Interactive Keyboard Controls

While {func}`~chicago_scraper.chicago_scrape` is running in an interactive terminal, single keypresses control the session (no `Enter` key required):

| Key | Action | When Available |
| --- | --- | --- |
| **`P`** | Pause collection after the current step (or immediately during sleeps/backoff) | `RUNNING`, `RETRYING` |
| **`R`** | Resume collection | `PAUSED`, `ACTION REQUIRED` |
| **`S`** | Skip the current target and record it as a failure | `ACTION REQUIRED`, or `PAUSED` while on an active target |
| **`Q`** | Exit cleanly and return a partial {class}`~chicago_scraper.ScrapeSummary` | Always active |

:::{tip}
`Ctrl+C` (`KeyboardInterrupt`) is also handled gracefully—it marks the active sequence as `STOPPED` and returns a `ScrapeSummary` with `stopped_by_user=True` instead of crashing your script.
:::

## Next Steps

- Read [Core Concepts](guides/concepts.md) to understand the execution loop and protocols.
- Read [Error Handling & Retries](guides/error-handling.md) to learn when to raise each exception type.
- Explore the [Worked Examples](examples/index.md) for custom pagination, multi-sequence pipelines, and incremental file output.
