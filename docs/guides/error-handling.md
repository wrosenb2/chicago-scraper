# Error Handling & Retries

`chicago-scraper` uses a small, explicit exception hierarchy—all inheriting from {exc}`~chicago_scraper.ChicagoScraperException`—so your `TargetSequence` and `PageScraper` can tell the engine exactly how to respond to any page condition.

## Exception Reference

| Exception | Engine Behavior | Counts as Failure? |
| --- | --- | --- |
| {exc}`~chicago_scraper.RecoverableTargetError` | Sleeps for the next `backoff` interval and retries (`advance()` during navigation; `reload()` → `check()` → `scrape()` during processing). Skips target if backoff is exhausted. | Only if retries exhaust |
| {exc}`~chicago_scraper.RequireHumanIntervention` | Switches TUI to `ACTION REQUIRED`, rings terminal bell, and waits for operator (`R` resume, `S` skip, `Q` quit). | Only if operator presses `S` |
| {exc}`~chicago_scraper.SkipTarget` | Immediately skips the current target without retrying and moves to the next target. | Yes (recorded in `skipped`) |
| {exc}`~chicago_scraper.UnrecoverableTargetError` | Marks sequence `ABORTED`, updates TUI to `ABORTED`, and re-raises out of `chicago_scrape()`. | Halts session |
| Any other `Exception` | Wrapped in `UnrecoverableTargetError` (preserving `__cause__`) and aborts the session. | Halts session |

## Retry & Backoff Semantics

Retry behavior depends on **which phase** raised {exc}`~chicago_scraper.RecoverableTargetError`:

### During `advance()`

If `targets.advance(page, current_index)` raises `RecoverableTargetError`:

1. The engine checks whether retry attempts remain (`attempt < len(backoff)`).
2. It logs the failure, sleeps interruptibly for `backoff[attempt]` seconds, and calls `targets.advance(page, current_index)` again.
3. If all `len(backoff)` retries fail, the target is skipped with reason `"Retries exhausted during advance (...)"` and counted as a failure.

:::{tip}
{class}`~chicago_scraper.UrlListTargetSequence` automatically catches Playwright `TimeoutError` during `advance()` and `reload()` and converts it into `RecoverableTargetError` when `retry_on_timeout=True` (the default).
:::

### During `reload()`, `check()`, or `scrape()`

If `check()` or `scrape()` raises `RecoverableTargetError`:

1. The engine sleeps interruptibly for `backoff[attempt]` seconds.
2. It calls `targets.reload(page, current_index)`.
3. It re-runs `targets.check(page)` and `scraper.scrape(page)`.
4. If `reload()` itself raises `RecoverableTargetError`, that consumes the next backoff slot and tries `reload()` again.
5. Once `len(backoff)` retries are exhausted, the target is skipped with reason `"Retries exhausted (...)"`.

## Human Intervention Lifecycle

Raise {exc}`~chicago_scraper.RequireHumanIntervention` with a concise `message` and optional `detail` instructions:

```python
raise RequireHumanIntervention(
    "Login session expired",
    detail="Sign in inside the browser window, wait for the dashboard to load, then press [R].",
)
```

What happens next depends on the operator's keypress:

- **Press `R` (Resume)**:
  - If raised during `advance()`, the engine assumes the operator navigated the browser to the target page and proceeds directly to `check()` → `scrape()`.
  - If raised during `reload()`, `check()`, or `scrape()`, the engine **does not** reload the page (so it won't destroy the CAPTCHA token or login state the operator just completed). Instead, it resets the retry budget (`attempt = 0`) and immediately re-runs `check()` → `scrape()`.
  - If `check()` still sees a challenge, it can raise `RequireHumanIntervention` again.
- **Press `S` (Skip)**: Records a {class}`~chicago_scraper.SkippedTarget` and moves on to the next target.
- **Press `Q` (Quit)**: Marks the sequence `STOPPED` and returns the {class}`~chicago_scraper.ScrapeSummary`.

## Fatal Errors & Unexpected Bugs

`chicago-scraper` intentionally avoids silently swallowing bugs in your scraping code. Any unhandled exception (such as a `KeyError`, `AttributeError`, or Playwright locator failure you did not explicitly catch) is wrapped in {exc}`~chicago_scraper.UnrecoverableTargetError` and aborts the session immediately so you notice broken selectors right away.

If a missing selector simply means an individual listing was deleted, catch it explicitly and raise {exc}`~chicago_scraper.SkipTarget`:

```python
def scrape(self, page: Page) -> None:
    if page.locator(".not-found-banner").is_visible():
        raise SkipTarget("Listing removed (404)")
```
