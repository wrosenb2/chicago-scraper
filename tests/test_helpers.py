from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from chicago_scraper import (
    CallbackPageScraper,
    PageScraper,
    RecoverableTargetError,
    RequireHumanIntervention,
    TargetSequence,
    UrlListTargetSequence,
)
from tests.conftest import FakePage


def test_url_list_target_sequence_protocol_and_navigation() -> None:
    page: Any = FakePage()
    urls = ["https://example.com/1", "https://example.com/2"]
    seq = UrlListTargetSequence(
        urls,
        description="Listings",
        wait_until="domcontentloaded",
        timeout=15000,
    )

    assert isinstance(seq, TargetSequence)
    assert seq.description() == "Listings"
    assert seq.delay_seconds() == 2.0
    assert seq.urls == tuple(urls)
    assert seq.estimate_remaining(page, -1) == 2

    seq.advance(page, -1)
    assert page.url == "https://example.com/1"
    assert page.goto_calls[-1] == (
        "https://example.com/1",
        {"wait_until": "domcontentloaded", "timeout": 15000},
    )
    assert seq.estimate_remaining(page, 0) == 1

    seq.reload(page, 0)
    assert page.reload_calls[-1] == {"wait_until": "domcontentloaded", "timeout": 15000}

    seq.advance(page, 0)
    assert page.url == "https://example.com/2"
    assert seq.estimate_remaining(page, 1) == 0

    with pytest.raises(StopIteration):
        seq.advance(page, 1)


def test_url_list_target_sequence_check_fn() -> None:
    page: Any = FakePage()

    def checker(p: Any) -> None:
        if p.url.endswith("blocked"):
            raise RequireHumanIntervention("Blocked!", detail="Fix it")

    seq = UrlListTargetSequence(["https://example.com/blocked"], check_fn=checker)
    seq.advance(page, -1)

    with pytest.raises(RequireHumanIntervention) as exc_info:
        seq.check(page)
    assert exc_info.value.message == "Blocked!"
    assert exc_info.value.detail == "Fix it"


def test_url_list_target_sequence_custom_and_invalid_delay() -> None:
    seq = UrlListTargetSequence(["https://example.com/1"], delay=0.75)
    assert seq.delay_seconds() == 0.75

    with pytest.raises(ValueError, match="non-negative"):
        UrlListTargetSequence(["https://example.com/1"], delay=-0.1)


def test_url_list_target_sequence_converts_playwright_timeout() -> None:
    class TimeoutPage(FakePage):
        def goto(self, url: str, **kwargs: Any) -> None:
            raise PlaywrightTimeoutError("goto timed out")

        def reload(self, **kwargs: Any) -> None:
            raise PlaywrightTimeoutError("reload timed out")

    page: Any = TimeoutPage()
    seq_retry = UrlListTargetSequence(["https://example.com/1"])
    with pytest.raises(RecoverableTargetError, match="Navigation timed out"):
        seq_retry.advance(page, -1)
    with pytest.raises(RecoverableTargetError, match="Reload timed out"):
        seq_retry.reload(page, 0)

    seq_no_retry = UrlListTargetSequence(["https://example.com/1"], retry_on_timeout=False)
    with pytest.raises(PlaywrightTimeoutError):
        seq_no_retry.advance(page, -1)
    with pytest.raises(PlaywrightTimeoutError):
        seq_no_retry.reload(page, 0)


def test_callback_page_scraper() -> None:
    page: Any = FakePage()
    page.url = "https://example.com/item"
    seen: list[str] = []

    scraper = CallbackPageScraper(lambda p: seen.append(p.url))
    assert isinstance(scraper, PageScraper)

    scraper.scrape(page)
    assert seen == ["https://example.com/item"]
