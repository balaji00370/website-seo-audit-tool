"""Extracts the SEO-relevant data from a page's rendered HTML."""

import json
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

from app.crawler.urls import normalize_url

SKIPPED_LINK_PREFIXES = ("mailto:", "tel:", "javascript:", "data:", "sms:", "#")


@dataclass
class PageData:
    title: str | None = None
    meta_description: str | None = None
    meta_robots: str | None = None
    canonical: str | None = None
    h1_texts: list[str] = field(default_factory=list)
    word_count: int = 0
    image_count: int = 0
    images_missing_alt: int = 0
    lang: str | None = None
    has_viewport: bool = False
    og_title: str | None = None
    og_image: str | None = None
    json_ld_blocks: int = 0
    json_ld_invalid: int = 0
    json_ld_missing_type: int = 0
    twitter_card: str | None = None
    insecure_resources: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def is_noindex(self) -> bool:
        return bool(self.meta_robots and "noindex" in self.meta_robots.lower())


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text or None


def _meta(tree: LexborHTMLParser, selector: str) -> str | None:
    node = tree.css_first(selector)
    return _clean(node.attributes.get("content")) if node else None


def _has_type(block) -> bool:
    """A JSON-LD block needs @type on itself, on each list item, or in its @graph."""
    if isinstance(block, list):
        return bool(block) and all(_has_type(item) for item in block)
    if not isinstance(block, dict):
        return False
    return "@type" in block or ("@graph" in block and _has_type(block["@graph"]))


def extract_page_data(html: str, page_url: str) -> PageData:
    tree = LexborHTMLParser(html)
    data = PageData()

    base = tree.css_first("base[href]")
    base_url = urljoin(page_url, base.attributes["href"]) if base and base.attributes.get("href") else page_url

    title = tree.css_first("head title") or tree.css_first("title")
    data.title = _clean(title.text()) if title else None
    data.meta_description = _meta(tree, 'meta[name="description" i]')
    data.meta_robots = _meta(tree, 'meta[name="robots" i]')
    data.og_title = _meta(tree, 'meta[property="og:title"]')
    data.og_image = _meta(tree, 'meta[property="og:image"]')
    data.has_viewport = tree.css_first('meta[name="viewport" i]') is not None

    canonical = tree.css_first('link[rel="canonical" i][href]')
    if canonical:
        data.canonical = urljoin(base_url, canonical.attributes["href"].strip())

    html_node = tree.css_first("html")
    data.lang = _clean(html_node.attributes.get("lang")) if html_node else None

    data.h1_texts = [_clean(h.text()) or "" for h in tree.css("h1")]

    images = tree.css("img")
    data.image_count = len(images)
    data.images_missing_alt = sum(1 for img in images if "alt" not in img.attributes)

    data.twitter_card = _meta(tree, 'meta[name="twitter:card" i]')

    for script in tree.css('script[type="application/ld+json"]'):
        data.json_ld_blocks += 1
        try:
            block = json.loads(script.text())
        except (ValueError, RecursionError):
            data.json_ld_invalid += 1
            continue
        if not _has_type(block):
            data.json_ld_missing_type += 1

    if urlsplit(page_url).scheme == "https":
        for node in tree.css("img[src], script[src], iframe[src], link[rel='stylesheet'][href]"):
            src = node.attributes.get("src") or node.attributes.get("href") or ""
            if src.strip().lower().startswith("http://"):
                data.insecure_resources.append(src.strip())

    seen: set[str] = set()
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if not href or href.lower().startswith(SKIPPED_LINK_PREFIXES):
            continue
        absolute = urljoin(base_url, href)
        if urlsplit(absolute).scheme not in ("http", "https"):
            continue
        normalized = normalize_url(absolute)
        if normalized not in seen:
            seen.add(normalized)
            data.links.append(normalized)

    body = tree.body
    if body is not None:
        for node in body.css("script, style, noscript, template, svg"):
            node.decompose()
        data.word_count = len(body.text(separator=" ").split())

    return data
