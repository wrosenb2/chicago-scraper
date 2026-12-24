# Worked Examples

Each example demonstrates a practical scraping pattern you can adapt directly to your own Playwright scripts.

::::{grid} 1 2 2 2
:gutter: 3

:::{grid-item-card} Basic URL List & CAPTCHA Check
:link: basic-url-list
:link-type: doc
Scrape a static list of URLs using `UrlListTargetSequence`, `CallbackPageScraper`, and navigation timeout handling.
:::

:::{grid-item-card} Custom Pagination (`TargetSequence`)
:link: custom-pagination
:link-type: doc
Implement a custom `TargetSequence` that clicks a "Next Page" button with an unknown total page count.
:::

:::{grid-item-card} Multi-Sequence Pipelines & Resuming
:link: multi-sequence-pipeline
:link-type: doc
Run multiple `ChicagoTriple` workloads in one session and inspect `ScrapeSummary` to resume after quitting early.
:::

:::{grid-item-card} Error Recovery & Incremental CSV/JSONL
:link: error-recovery-and-csv
:link-type: doc
Build a stateful `PageScraper` that streams rows to disk while cleanly handling 429 rate limits, 404s, and CAPTCHAs.
:::

::::

```{toctree}
:maxdepth: 2

basic-url-list
custom-pagination
multi-sequence-pipeline
error-recovery-and-csv
```
