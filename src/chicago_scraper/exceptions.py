from __future__ import annotations


class ChicagoScraperException(Exception):
    """Base exception for control flow and error signaling in chicago_scraper."""


class RequireHumanIntervention(ChicagoScraperException):
    """Indicates that human intervention is required before scraping can continue.

    Attributes:
        message: Bold headline displayed to the operator.
        detail: Optional secondary instructions displayed under ``message``.
    """

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class RecoverableTargetError(ChicagoScraperException):
    """Indicates a transient target error that may be resolved by retrying."""


class SkipTarget(ChicagoScraperException):
    """Indicates a target should be skipped without retrying and counted as a failure."""


class UnrecoverableTargetError(ChicagoScraperException):
    """Indicates a fatal error that aborts the entire scraping session."""
