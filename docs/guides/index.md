# User Guides

These guides explain how `chicago-scraper` works under the hood and how to design reliable, operator-friendly scraping workflows.

::::{grid} 1 2 3 3
:gutter: 3

:::{grid-item-card} Core Concepts
:link: concepts
:link-type: doc
Learn how `TargetSequence`, `PageScraper`, `ChicagoTriple`, and the engine execution loop fit together.
:::

:::{grid-item-card} Error Handling & Retries
:link: error-handling
:link-type: doc
Choose the right exception for transient failures, skipped items, manual interventions, and fatal errors.
:::

:::{grid-item-card} Interactive TUI & Controls
:link: interactive-tui
:link-type: doc
Understand the Rich dashboard panels, keyboard states, terminal BEL alerts, and non-TTY behavior.
:::

::::

```{toctree}
:maxdepth: 2

concepts
error-handling
interactive-tui
```
