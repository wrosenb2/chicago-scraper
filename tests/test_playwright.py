from __future__ import annotations

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from chicago_scraper import (
    CallbackPageScraper,
    ChicagoTriple,
    UrlListTargetSequence,
    chicago_scrape,
)


def test_playwright_sync_end_to_end_smoke() -> None:
    urls = [
        "data:text/html,<title>Page One</title><h1>First</h1>",
        "data:text/html,<title>Page Two</title><h1>Second</h1>",
    ]
    titles: list[str] = []

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except PlaywrightError as exc:
            pytest.skip(f"Playwright Chromium browser binary not available: {exc}")

        try:
            context = browser.new_context()
            page = context.new_page()

            summary = chicago_scrape(
                page,
                ChicagoTriple(
                    targets=UrlListTargetSequence(urls, description="Data URLs", delay=0.0),
                    scraper=CallbackPageScraper(lambda pg: titles.append(pg.title())),
                    backoff=[0.1],
                ),
                delay=0.0,
            )

            # Verify caller still owns the page after chicago_scrape returns.
            assert not page.is_closed()
            assert page.title() == "Page Two"
        finally:
            browser.close()

    assert titles == ["Page One", "Page Two"]
    assert summary.total_items == 2
    assert summary.total_failures == 0
    assert summary.stopped_by_user is False
