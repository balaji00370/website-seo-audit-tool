"""Sitemap validation, structured data, Twitter card and the safety proxy."""

import gzip

import httpx
import pytest

from app.audits.site_rules import sitemap_issues
from app.crawler.crawler import CrawlResult, PageResult
from app.crawler.link_checker import LinkResult
from app.crawler.page_data import PageData, extract_page_data
from app.crawler.proxy import SafeProxy
from app.crawler.sitemap import parse_sitemap
from tests.local_site import start_test_site

NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
URLSET = f"<urlset {NS}><url><loc>https://s.com/a</loc></url></urlset>".encode()


def test_parse_urlset_index_and_gzip():
    assert parse_sitemap(URLSET) == ("urlset", ["https://s.com/a"])
    index = f"<sitemapindex {NS}><sitemap><loc>https://s.com/s1.xml</loc></sitemap></sitemapindex>".encode()
    assert parse_sitemap(index) == ("index", ["https://s.com/s1.xml"])
    assert parse_sitemap(gzip.compress(URLSET)) == ("urlset", ["https://s.com/a"])


@pytest.mark.parametrize("content", [b"<urlset>", b"<html></html>", b'<!DOCTYPE x [<!ENTITY a "b">]><urlset/>'])
def test_parse_rejects_bad_sitemaps(content):
    with pytest.raises(ValueError):
        parse_sitemap(content)


def test_sitemap_rules():
    def page(url):
        return PageResult(url=url, final_url=url, depth=0, status_code=200, data=PageData())

    result = CrawlResult(start_url="https://s.com/", pages=[page("https://s.com/a"), page("https://s.com/new")])
    assert [i.rule_id for i in sitemap_issues(result)] == ["sitemap_missing"]

    result.robots.sitemap.found = True
    result.robots.sitemap.urls = ["https://s.com/a", "https://s.com/dead"]
    result.links = {"https://s.com/dead": LinkResult("https://s.com/dead", 404)}
    found = {(i.rule_id, i.page_index) for i in sitemap_issues(result)}
    assert found == {("sitemap_broken_url", None), ("page_missing_from_sitemap", 1)}

    result.robots.sitemap.errors = ["bad file"]
    assert "page_missing_from_sitemap" not in {i.rule_id for i in sitemap_issues(result)}


def test_structured_data_and_twitter_card():
    blocks = ['{"@type":"Product"}', "{not json", '{"name":"x"}', '{"@graph":[{"@type":"Org"}]}']
    html = "".join(f'<script type="application/ld+json">{b}</script>' for b in blocks)
    data = extract_page_data(f'<head><meta name="twitter:card" content="summary">{html}</head>', "https://s.com/")
    assert (data.json_ld_blocks, data.json_ld_invalid, data.json_ld_missing_type) == (4, 1, 1)
    assert data.twitter_card == "summary"


async def test_proxy_blocks_private_addresses():
    server, url = start_test_site()
    try:
        async with SafeProxy(allow_private=False) as proxy:
            async with httpx.AsyncClient(proxy=proxy.url, trust_env=False) as client:
                assert (await client.get(url)).status_code == 403
            assert await proxy.resolve("localhost", 80) is None
            assert await proxy.resolve("169.254.169.254", 80) is None
        async with SafeProxy(allow_private=True) as proxy:
            async with httpx.AsyncClient(proxy=proxy.url, trust_env=False) as client:
                response = await client.get(url)
                assert response.status_code == 200 and "Home" in response.text
    finally:
        server.shutdown()


async def test_proxy_refuses_rebinding_answer(monkeypatch):
    """A name that resolves to a private address at connection time is refused."""
    import asyncio

    async def fake_getaddrinfo(host, port, **kwargs):
        return [(2, 1, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
    assert await SafeProxy().resolve("public-looking.example", 80) is None
