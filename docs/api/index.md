# API Reference

All primary public symbols are re-exported directly from the top-level `chicago` package (installed via `chicago-scraper`).

## Engine Entry Point

```{eval-rst}
.. autofunction:: chicago.chicago_scrape
```

## Core Protocols & Configuration

```{eval-rst}
.. autoclass:: chicago.ChicagoTriple

.. autoclass:: chicago.TargetSequence
   :members:

.. autoclass:: chicago.PageScraper
   :members:
```

## Built-in Helpers

```{eval-rst}
.. autoclass:: chicago.UrlListTargetSequence
   :members:

.. autoclass:: chicago.CallbackPageScraper
   :members:

.. autodata:: chicago.helpers.WaitUntilState
```

## Result & Status Types

```{eval-rst}
.. autoclass:: chicago.ScrapeSummary
   :members:

.. autoclass:: chicago.SequenceResult
   :members:

.. autoclass:: chicago.SequenceStatus
   :members:
   :undoc-members:

.. autoclass:: chicago.SkippedTarget
   :members:
```

## Exceptions

```{eval-rst}
.. autoexception:: chicago.ChicagoScraperException
   :members:

.. autoexception:: chicago.RequireHumanIntervention
   :members:

.. autoexception:: chicago.RecoverableTargetError
   :members:

.. autoexception:: chicago.SkipTarget
   :members:

.. autoexception:: chicago.UnrecoverableTargetError
   :members:
```

## Defaults & Constants

```{eval-rst}
.. autodata:: chicago.types.DEFAULT_TARGET_DELAY

.. autodata:: chicago.types.DEFAULT_SEQUENCE_DELAY
```
