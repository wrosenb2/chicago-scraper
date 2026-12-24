# API Reference

All primary public symbols are re-exported directly from the top-level `chicago_scraper` package.

## Engine Entry Point

```{eval-rst}
.. autofunction:: chicago_scraper.chicago_scrape
```

## Core Protocols & Configuration

```{eval-rst}
.. autoclass:: chicago_scraper.ChicagoTriple

.. autoclass:: chicago_scraper.TargetSequence
   :members:

.. autoclass:: chicago_scraper.PageScraper
   :members:
```

## Built-in Helpers

```{eval-rst}
.. autoclass:: chicago_scraper.UrlListTargetSequence
   :members:

.. autoclass:: chicago_scraper.CallbackPageScraper
   :members:

.. autodata:: chicago_scraper.helpers.WaitUntilState
```

## Result & Status Types

```{eval-rst}
.. autoclass:: chicago_scraper.ScrapeSummary
   :members:

.. autoclass:: chicago_scraper.SequenceResult
   :members:

.. autoclass:: chicago_scraper.SequenceStatus
   :members:
   :undoc-members:

.. autoclass:: chicago_scraper.SkippedTarget
   :members:
```

## Exceptions

```{eval-rst}
.. autoexception:: chicago_scraper.ChicagoScraperException
   :members:

.. autoexception:: chicago_scraper.RequireHumanIntervention
   :members:

.. autoexception:: chicago_scraper.RecoverableTargetError
   :members:

.. autoexception:: chicago_scraper.SkipTarget
   :members:

.. autoexception:: chicago_scraper.UnrecoverableTargetError
   :members:
```

## Defaults & Constants

```{eval-rst}
.. autodata:: chicago_scraper.types.DEFAULT_TARGET_DELAY

.. autodata:: chicago_scraper.types.DEFAULT_SEQUENCE_DELAY
```
