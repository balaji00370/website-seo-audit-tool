"""Reads robots.txt, then the sitemaps it names."""

from dataclasses import dataclass, field
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import httpx

from app.crawler.sitemap import SitemapInfo, load_sitemaps
from app.crawler.url_safety import HostGuard, UnsafeURLError


@dataclass
class RobotsInfo:
    parser: RobotFileParser | None = None
    sitemaps: list[str] = field(default_factory=list)  # declared in robots.txt
    sitemap: SitemapInfo = field(default_factory=SitemapInfo)

    def allowed(self, url: str, user_agent: str) -> bool:
        return self.parser is None or self.parser.can_fetch(user_agent, url)


async def _get(client: httpx.AsyncClient, guard: HostGuard, url: str) -> httpx.Response | None:
    """GET a URL, following redirects one hop at a time so each hop is safety-checked."""
    for _ in range(5):
        try:
            await guard.check(url)
            response = await client.get(url, follow_redirects=False)
        except (UnsafeURLError, httpx.HTTPError):
            return None
        if response.is_redirect and response.headers.get("location"):
            url = urljoin(url, response.headers["location"])
            continue
        return response
    return None


async def load_robots(client: httpx.AsyncClient, guard: HostGuard, root_url: str) -> RobotsInfo:
    info = RobotsInfo()
    response = await _get(client, guard, urljoin(root_url, "/robots.txt"))
    if response is not None and response.status_code == 200:
        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        info.parser = parser
        info.sitemaps = parser.site_maps() or []
    # Any other result (404, server error, network error): crawl as if everything is allowed.
    info.sitemap = await load_sitemaps(client, guard, root_url, info.sitemaps)
    return info
