"""Basic example demonstrating interactive scraping with chicago_scraper."""

from __future__ import annotations

from playwright.sync_api import Page, sync_playwright

from chicago_scraper import (
    CallbackPageScraper,
    ChicagoTriple,
    RequireHumanIntervention,
    UrlListTargetSequence,
    chicago_scrape,
)


def check_for_challenges(page: Page) -> None:
    if "captcha" in page.content().lower():
        raise RequireHumanIntervention(
            "CAPTCHA detected!",
            detail="Solve the CAPTCHA in the browser window, then press [R] to continue.",
        )


def main() -> None:
    collected_titles: list[str] = []

    def scrape_title(page: Page) -> None:
        collected_titles.append(page.title())

    targets = UrlListTargetSequence(
        urls=[
            "https://example.com",
            "https://www.iana.org/domains/reserved",
        ],
        description="Example Pages",
        delay=2.0,
        check_fn=check_for_challenges,
    )
    scraper = CallbackPageScraper(scrape_title)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        summary = chicago_scrape(
            page,
            ChicagoTriple(targets=targets, scraper=scraper, backoff=[5.0, 10.0, 20.0]),
            delay=5.0,
        )

        # Caller still owns page/context/browser after chicago_scrape returns.
        browser.close()

    print(f"Scraped {summary.total_items} pages ({summary.total_failures} failures):")
    for title in collected_titles:
        print(f"  - {title}")


if __name__ == "__main__":
    main()
