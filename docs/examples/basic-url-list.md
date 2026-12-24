# Basic URL List & CAPTCHA Check

When you already have a known list of URLs to visit, {class}`~chicago_scraper.UrlListTargetSequence` and {class}`~chicago_scraper.CallbackPageScraper` give you a complete supervised scraper in a few dozen lines.

## Complete Script

This is the runnable script included at `examples/basic_usage.py` in the repository:

```{literalinclude} ../../examples/basic_usage.py
:language: python
:linenos:
```

## Tuning Navigation & Timeouts

{class}`~chicago_scraper.UrlListTargetSequence` forwards optional `wait_until` and `timeout` arguments straight to Playwright's `page.goto()` and `page.reload()`:

```python
targets = UrlListTargetSequence(
    urls=product_urls,
    description="Product Detail Pages",
    delay=1.5,
    check_fn=check_for_challenges,
    wait_until="domcontentloaded",  # "commit" | "domcontentloaded" | "load" | "networkidle"
    timeout=15_000,  # milliseconds
    retry_on_timeout=True,  # convert Playwright TimeoutError -> RecoverableTargetError
)
```

- Setting `wait_until="domcontentloaded"` avoids hanging on slow third-party analytics scripts.
- Leaving `retry_on_timeout=True` (the default) ensures transient slow loads trigger the triple's `backoff` schedule instead of aborting the entire run.
- Setting `retry_on_timeout=False` causes a timeout to raise immediately and abort the session (wrapped in {exc}`~chicago_scraper.UnrecoverableTargetError`).
