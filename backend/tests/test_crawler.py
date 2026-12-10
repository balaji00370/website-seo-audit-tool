"""End-to-end crawl of the local test site, using a real Chromium browser."""

import pytest

from app.audits.analyze import analyze
from app.crawler.crawler import CrawlOptions, crawl
from app.crawler.url_safety import UnsafeURLError
from tests.local_site import start_test_site


@pytest.fixture
def site():
    server, url = start_test_site()
    yield url
    server.shutdown()


async def test_crawl_finds_known_problems(site):
    result = await crawl(site, CrawlOptions(max_pages=20, max_depth=3, delay_ms=0, allow_private=True))
    pages = {p.final_url.removeprefix(site.rstrip("/")): p for p in result.pages}

    # HTML pages are crawled; the PDF and the redirect into /about are not stored again.
    assert {"/", "/about", "/dup1", "/dup2"} <= set(pages)
    assert pages["/missing"].status_code == 404
    assert pages["/error"].status_code == 500
    assert not any(p.final_url.endswith(".pdf") for p in result.pages)
    assert pages["/"].performance.load_ms is not None

    outcome = analyze(result)
    found = {(i.rule_id, result.pages[i.page_index].final_url.removeprefix(site.rstrip("/"))
              if i.page_index is not None else None) for i in outcome.issues}
    assert ("broken_internal_link", "/") in found
    assert ("redirect_chain", "/") in found
    assert ("redirect_loop", "/") in found
    assert ("page_4xx", "/missing") in found
    assert ("page_5xx", "/error") in found
    assert ("title_duplicate", "/dup1") in found and ("title_duplicate", "/dup2") in found
    assert ("h1_multiple", "/dup1") in found
    assert ("img_alt_missing", "/about") in found
    assert ("sitemap_missing", None) in found
    assert 0 <= outcome.score < 100


async def test_crawl_refuses_localhost_by_default(site):
    with pytest.raises(UnsafeURLError):
        await crawl(site, CrawlOptions(allow_private=False))
