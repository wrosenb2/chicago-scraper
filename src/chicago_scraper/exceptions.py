from __future__ import annotations


class ChicagoScraperException(Exception):
    """Base exception for control flow and error signaling in ``chicago_scraper``."""


class RequireHumanIntervention(ChicagoScraperException):
    """Pause the engine until an operator resolves a manual browser challenge.

    When raised from ``advance()``, ``reload()``, ``check()``, or ``scrape()``,
    the TUI switches to ``ACTION REQUIRED``, displays ``message`` and optional
    ``detail``, and emits a terminal BEL alert (unless ``bell=False``). The
    operator can press ``R`` to resume (re-running ``check()`` and ``scrape()``
    with a fresh retry budget), ``S`` to skip the target, or ``Q`` to quit.

    Args:
        message: Bold headline displayed to the operator.
        detail: Optional secondary instructions displayed under ``message``.

    Attributes:
        message: Bold headline displayed to the operator.
        detail: Optional secondary instructions displayed under ``message``.
    """

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class RecoverableTargetError(ChicagoScraperException):
    """Indicate a transient target error that should be retried with backoff.

    When raised during ``advance()``, the engine sleeps for the next backoff
    interval and calls ``advance()`` again. When raised during ``reload()``,
    ``check()``, or ``scrape()``, the engine sleeps for the next backoff
    interval and calls ``reload()`` before re-running ``check()`` and
    ``scrape()``. If all backoff entries are exhausted, the target is skipped
    and recorded as a failure.
    """


class SkipTarget(ChicagoScraperException):
    """Indicate a target should be skipped immediately without retrying.

    The target is recorded in :attr:`~chicago_scraper.SequenceResult.skipped`
    and increments :attr:`~chicago_scraper.SequenceResult.failures`.
    """


class UnrecoverableTargetError(ChicagoScraperException):
    """Indicate a fatal error that aborts the entire scraping session.

    The current sequence is marked :attr:`~chicago_scraper.SequenceStatus.ABORTED`,
    the TUI transitions to ``ABORTED``, and the exception propagates out of
    :func:`~chicago_scraper.chicago_scrape`. Any unexpected non-library
    exception raised by user callbacks is wrapped in this exception.
    """
