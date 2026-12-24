"""Interactive human-supervised web scraping library built on Playwright and Rich."""

from chicago_scraper.engine import chicago_scrape
from chicago_scraper.exceptions import (
    ChicagoScraperException,
    RecoverableTargetError,
    RequireHumanIntervention,
    SkipTarget,
    UnrecoverableTargetError,
)
from chicago_scraper.helpers import CallbackPageScraper, UrlListTargetSequence
from chicago_scraper.types import (
    ChicagoTriple,
    PageScraper,
    ScrapeSummary,
    SequenceResult,
    SequenceStatus,
    SkippedTarget,
    TargetSequence,
)

__all__ = [
    "CallbackPageScraper",
    "ChicagoScraperException",
    "ChicagoTriple",
    "PageScraper",
    "RecoverableTargetError",
    "RequireHumanIntervention",
    "ScrapeSummary",
    "SequenceResult",
    "SequenceStatus",
    "SkipTarget",
    "SkippedTarget",
    "TargetSequence",
    "UnrecoverableTargetError",
    "UrlListTargetSequence",
    "chicago_scrape",
]
