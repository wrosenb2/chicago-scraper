# chicago_scraper

Interactive, human-supervised web scraping library built on [Playwright](https://playwright.dev/python/) (sync API) and [Rich](https://rich.readthedocs.io/).

**Documentation:** [https://wrosenb2.github.io/chicago-scraper/](https://wrosenb2.github.io/chicago-scraper/)

## Installation

```bash
uv sync
```

## Quick Start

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
        ["https://example.com"],
        description="Example Pages",
        delay=2.0,  # delay between target pages (default: 2.0s)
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
        delay=5.0,  # delay between sequences (default: 5.0s)
        bell=True,  # terminal BEL alert on human intervention (default: True)
    )
    browser.close()
```

## Keyboard Controls

- **`P`** — Pause collection
- **`R`** — Resume collection (active when paused or after human intervention)
- **`S`** — Skip current target (active during human intervention or while paused on an active target)
- **`Q`** — Exit collection cleanly

When `RequireHumanIntervention` is raised, the TUI displays the bold message and detail panel and emits a terminal BEL (`\a`) alert.

## Development

```bash
uv run ruff check .
uv run ruff format .
uv run mypy
uv run pytest
```

### Building Documentation Locally

```bash
uv sync --group docs
uv run --group docs sphinx-build -b html -W docs docs/_build/html
```
