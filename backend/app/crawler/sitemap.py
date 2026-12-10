"""Downloads and validates XML sitemaps."""

import zlib
from dataclasses import dataclass, field
from urllib.parse import urljoin
from xml.etree import ElementTree

import httpx

from app.crawler.url_safety import HostGuard, UnsafeURLError

MAX_FILES = 10
MAX_BYTES = 5_000_000
MAX_URLS = 5000


@dataclass
class SitemapInfo:
    found: bool = False
    urls: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    truncated: bool = False  # true when not every listed URL was read


def parse_sitemap(content: bytes) -> tuple[str, list[str]]:
    """Return ("urlset" | "index", locations). Raises ValueError if invalid."""
    if content[:2] == b"\x1f\x8b":
        try:
            decompressor = zlib.decompressobj(wbits=31)
            content = decompressor.decompress(content, MAX_BYTES)
        except zlib.error as exc:
            raise ValueError("The gzip file is damaged") from exc
        if decompressor.unconsumed_tail:
            raise ValueError("The sitemap is larger than 5 MB")
    if b"<!DOCTYPE" in content.upper():
        raise ValueError("A sitemap must not contain a DOCTYPE")
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise ValueError(f"Not valid XML ({exc})") from exc
    tag = root.tag.rsplit("}", 1)[-1]
    if tag not in ("urlset", "sitemapindex"):
        raise ValueError(f"Root element is <{tag}>, expected <urlset> or <sitemapindex>")
    locations = [
        el.text.strip() for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "loc" and el.text and el.text.strip()
    ]
    return ("index" if tag == "sitemapindex" else "urlset"), locations


async def _download(client: httpx.AsyncClient, guard: HostGuard, url: str) -> bytes | None:
    """Return the file's bytes (None if not there). Redirects are checked hop by hop."""
    for _ in range(5):
        try:
            await guard.check(url)
            async with client.stream("GET", url, follow_redirects=False) as response:
                if response.is_redirect and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                if response.status_code != 200:
                    return None
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise ValueError("The sitemap is larger than 5 MB")
                return bytes(body)
        except (UnsafeURLError, httpx.HTTPError):
            return None
    return None


async def load_sitemaps(client: httpx.AsyncClient, guard: HostGuard, root_url: str,
                        declared: list[str]) -> SitemapInfo:
    info = SitemapInfo()
    queue = list(declared) or [urljoin(root_url, "/sitemap.xml")]
    seen: set[str] = set()
    urls: dict[str, None] = {}
    while queue:
        if len(seen) >= MAX_FILES or len(urls) >= MAX_URLS:
            info.truncated = True
            break
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            content = await _download(client, guard, url)
            if content is None:
                if info.found or declared:
                    info.errors.append(f"{url}: could not be downloaded")
                continue
            # A "not found" HTML page served with status 200 is not a sitemap.
            if content.lstrip()[:15].lower().startswith((b"<!doctype html", b"<html")):
                if info.found or declared:
                    info.errors.append(f"{url}: is an HTML page, not a sitemap")
                continue
            info.found = True
            kind, locations = parse_sitemap(content)
        except ValueError as exc:
            info.found = True
            info.errors.append(f"{url}: {exc}")
            continue
        if kind == "index":
            queue.extend(locations)
        else:
            urls.update(dict.fromkeys(u for u in locations if u.startswith(("http://", "https://"))))
    info.urls = list(urls)[:MAX_URLS]
    return info
