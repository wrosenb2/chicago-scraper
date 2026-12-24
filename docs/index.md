---
template: landing.html
hero_title: chicago-scraper
hero_subtitle: Interactive, human-supervised web scraping built on Playwright and Rich.
hero_primary_url: getting-started
hero_primary_text: Get Started
hero_secondary_url: examples/index.html
hero_secondary_text: Browse Examples
hero_tags: Python 3.12+, Playwright Sync API, Rich Live TUI, Human-in-the-Loop
---

# chicago-scraper

**`chicago-scraper`** is a lightweight Python library for interactive, human-supervised web scraping built on the [Playwright](https://playwright.dev/python/) synchronous API and [Rich](https://rich.readthedocs.io/).

Instead of failing fragile headless jobs when a site presents a CAPTCHA, MFA prompt, or session check, `chicago-scraper` keeps a live terminal dashboard running alongside your browser window—pausing cleanly, alerting you with a terminal bell, and letting you resume, skip, or quit with a single keypress.

## Why chicago-scraper?

::::{grid} 1 2 2 2
:gutter: 3

:::{grid-item-card} Human-in-the-Loop Recovery
Raise `RequireHumanIntervention` whenever a CAPTCHA, login wall, or challenge appears. The TUI displays your instructions, rings the terminal bell, and waits for you to press `R` (resume), `S` (skip), or `Q` (quit).
:::

:::{grid-item-card} Clean Protocol Architecture
Separate navigation (`TargetSequence`) from data extraction (`PageScraper`) and pair them with a retry schedule in a `ChicagoTriple`. Start fast with `UrlListTargetSequence` and `CallbackPageScraper`, or plug in custom pagination.
:::

:::{grid-item-card} Resilient Retry & Backoff
Distinguish transient failures (`RecoverableTargetError`), expected misses (`SkipTarget`), manual challenges (`RequireHumanIntervention`), and fatal bugs (`UnrecoverableTargetError`) with structured `ScrapeSummary` reporting.
:::

:::{grid-item-card} You Own the Browser
Pass any pre-configured Playwright `Page`—with your own persistent profile, cookies, proxies, or stealth settings—and retain full ownership before and after `chicago_scrape()` returns.
:::

::::

## Quick Install

```bash
uv add chicago-scraper
uv run playwright install chromium
```

Or with `pip`:

```bash
pip install chicago-scraper
playwright install chromium
```

## Documentation Map

::::{grid} 1 2 2 2
:gutter: 3

:::{grid-item-card} Getting Started
:link: getting-started
:link-type: doc
Install dependencies, run your first supervised scrape, and learn the interactive keyboard controls.
:::

:::{grid-item-card} User Guides
:link: guides/index
:link-type: doc
Understand the engine lifecycle, exception-driven error handling, and the Rich TUI dashboard.
:::

:::{grid-item-card} Examples
:link: examples/index
:link-type: doc
Copy-pasteable recipes for static URL lists, custom pagination, multi-sequence pipelines, and CSV/JSONL output.
:::

:::{grid-item-card} API Reference
:link: api/index
:link-type: doc
Complete auto-generated reference for `chicago_scrape`, protocols, helpers, result types, and exceptions.
:::

::::

```{toctree}
:maxdepth: 2
:hidden:

getting-started
guides/index
examples/index
api/index
```
