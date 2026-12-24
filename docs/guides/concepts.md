# Core Concepts

`chicago-scraper` models every scraping job as a clean separation between **where to go** ({class}`~chicago_scraper.TargetSequence`), **what to extract** ({class}`~chicago_scraper.PageScraper`), and **how to retry** (`backoff`), bundled together in a {class}`~chicago_scraper.ChicagoTriple`.

## The Three Building Blocks

### `TargetSequence`

A {class}`~chicago_scraper.TargetSequence` is a runtime-checkable `Protocol` that acts like a browser-aware cursor over a series of pages. It defines six methods:

| Method | Responsibility |
| --- | --- |
| `description()` | Short label shown on the TUI progress bar and event log. |
| `advance(page, current_index=-1)` | Navigate to the next target, or raise `StopIteration` when finished. |
| `reload(page, current_index=0)` | Reload or re-navigate to the current target during retries. |
| `check(page)` | Inspect the loaded page for CAPTCHAs, login walls, rate limits, or missing items. |
| `estimate_remaining(page, current_index=-1)` | Return the estimated count of targets left, or `None` if unknown. |
| `delay_seconds()` | Return seconds to sleep before the next target (defaults to `2.0`). |

For static lists of URLs, use the built-in {class}`~chicago_scraper.UrlListTargetSequence` helper instead of implementing the protocol from scratch.

### `PageScraper`

A {class}`~chicago_scraper.PageScraper` is a single-method `Protocol`:

```python
class PageScraper(Protocol):
    def scrape(self, page: Page) -> None: ...
```

`scrape()` receives a Playwright `Page` that has already passed `targets.check(page)`. It is responsible for reading data from the DOM and persisting or collecting it (for example, appending to a list, writing a CSV/JSONL row, or inserting into SQLite).

For simple functions or lambdas, wrap them with {class}`~chicago_scraper.CallbackPageScraper`.

### `ChicagoTriple`

A {class}`~chicago_scraper.ChicagoTriple` pairs a `TargetSequence` and a `PageScraper` with a retry `backoff` schedule:

```python
triple = ChicagoTriple(
    targets=my_targets,
    scraper=my_scraper,
    backoff=(5.0, 10.0, 20.0),  # 3 retries: wait 5s, then 10s, then 20s
)
```

Passing `backoff=()` disables retries for that sequence (a `RecoverableTargetError` skips immediately).

## Engine Execution Lifecycle

When you call `chicago_scrape(page, triple_1, triple_2, ..., delay=5.0)`, the engine executes each triple sequentially:

1. **Initialize progress**: Calls `targets.estimate_remaining(page, -1)` to set the initial progress bar total (or `completed/?` if `None`).
2. **Advance**: Calls `targets.advance(page, current_index)` (starting with `current_index = -1`).
   - If `StopIteration` is raised, the sequence finishes with {attr}`~chicago_scraper.SequenceStatus.COMPLETED` and the progress bar snaps to 100%.
   - Otherwise, `current_index` increments (`0`, `1`, `2`, ...).
3. **Check**: Calls `targets.check(page)` to verify the page is ready and free of challenges or error banners.
4. **Scrape**: Calls `scraper.scrape(page)` to extract and record the item.
5. **Update progress**: Increments the recorded count and calls `targets.estimate_remaining(page, current_index)` to refine the progress bar total dynamically.
6. **Inter-target delay**: Before advancing to the next target, sleeps interruptibly for `targets.delay_seconds()` (skipped if `estimate_remaining()` returned `0`).
7. **Inter-sequence delay**: After a sequence completes, if another `ChicagoTriple` follows, sleeps interruptibly for the top-level `delay` argument (default `5.0` seconds).

:::{note}
`chicago_scrape()` never creates or closes your Playwright `Page`, `BrowserContext`, or `Browser`. You stay in complete control of browser launch flags, cookies, authentication profiles, and teardown.
:::

## Indexing Contract

Understanding `current_index` makes writing custom `TargetSequence` classes straightforward:

- **Before the first target**: `current_index` is `-1`.
  - `estimate_remaining(page, -1)` should return the total expected targets (or `None`).
  - `advance(page, -1)` should load target `#0`.
- **On target `#k` (`k >= 0`)**:
  - `reload(page, k)` reloads target `#k`.
  - `estimate_remaining(page, k)` returns how many targets remain *after* `#k`.
  - The next `advance(page, k)` loads target `#(k + 1)` (or raises `StopIteration`).

## Inspecting Results

{func}`~chicago_scraper.chicago_scrape` returns a {class}`~chicago_scraper.ScrapeSummary` containing aggregate counts and a per-sequence list of {class}`~chicago_scraper.SequenceResult` objects:

```python
summary = chicago_scrape(page, triple_a, triple_b)

print(f"Elapsed: {summary.elapsed_seconds:.1f}s")
print(f"Recorded: {summary.total_items}, Failures: {summary.total_failures}")

if summary.stopped_by_user:
    print("Session ended early by operator.")

for seq in summary.sequences:
    print(f"- {seq.description}: {seq.status} (last_index={seq.last_index})")
    for skipped in seq.skipped:
        print(f"    skipped target #{skipped.index}: {skipped.reason}")
```
