"""Checks that run on one page at a time."""

from urllib.parse import urlsplit

from app.audits.registry import IssueData
from app.config import Settings, settings as default_settings
from app.crawler.crawler import PageResult
from app.crawler.link_checker import LinkResult
from app.crawler.urls import is_internal, normalize_url


def _sample(items: list[str], limit: int = 20) -> list[str]:
    return items[:limit]


def check_status(page: PageResult, index: int) -> list[IssueData]:
    if page.status_code and 400 <= page.status_code < 500:
        return [IssueData("page_4xx", "critical", f"Page returns {page.status_code}", index,
                          {"status_code": page.status_code})]
    if page.status_code and page.status_code >= 500:
        return [IssueData("page_5xx", "critical", f"Page returns {page.status_code}", index,
                          {"status_code": page.status_code})]
    if not page.is_ok:
        error = page.error or ""
        if error == "Redirect loop" or error.startswith("More than"):
            return [IssueData("redirect_loop", "critical", f"{error} when opening this URL", index)]
        return [IssueData("page_unreachable", "critical", page.error or "Page could not be loaded", index)]
    return []


def check_meta(page: PageResult, index: int, s: Settings) -> list[IssueData]:
    d = page.data
    issues: list[IssueData] = []

    if not d.title:
        issues.append(IssueData("title_missing", "critical", "The page has no title", index))
    elif len(d.title) > s.title_max_chars:
        issues.append(IssueData("title_too_long", "warning",
                                f"Title is {len(d.title)} characters (over {s.title_max_chars})",
                                index, {"length": len(d.title), "title": d.title}))
    elif len(d.title) < s.title_min_chars:
        issues.append(IssueData("title_too_short", "notice",
                                f"Title is {len(d.title)} characters (under {s.title_min_chars})",
                                index, {"length": len(d.title), "title": d.title}))

    if not d.meta_description:
        issues.append(IssueData("meta_description_missing", "warning", "The page has no meta description", index))
    elif not s.description_min_chars <= len(d.meta_description) <= s.description_max_chars:
        issues.append(IssueData("meta_description_length", "notice",
                                f"Meta description is {len(d.meta_description)} characters "
                                f"(aim for {s.description_min_chars}–{s.description_max_chars})",
                                index, {"length": len(d.meta_description)}))

    if not d.og_title or not d.og_image:
        missing = [n for n, v in (("og:title", d.og_title), ("og:image", d.og_image)) if not v]
        issues.append(IssueData("og_tags_missing", "notice", f"Missing {', '.join(missing)}", index,
                                {"missing": missing}))
    if not d.twitter_card:
        issues.append(IssueData("twitter_card_missing", "notice", "The page has no twitter:card tag", index))
    return issues


def check_content(page: PageResult, index: int, s: Settings) -> list[IssueData]:
    d = page.data
    issues: list[IssueData] = []
    if not d.h1_texts:
        issues.append(IssueData("h1_missing", "warning", "The page has no H1 heading", index))
    elif len(d.h1_texts) > 1:
        issues.append(IssueData("h1_multiple", "notice", f"The page has {len(d.h1_texts)} H1 headings",
                                index, {"h1": d.h1_texts[:10]}))
    if d.images_missing_alt:
        issues.append(IssueData("img_alt_missing", "warning",
                                f"{d.images_missing_alt} of {d.image_count} images have no alt text",
                                index, {"count": d.images_missing_alt}))
    if not d.is_noindex and d.word_count < s.thin_content_words:
        issues.append(IssueData("thin_content", "notice", f"Only {d.word_count} words on the page",
                                index, {"word_count": d.word_count}))
    return issues


def check_technical(page: PageResult, index: int, links: dict[str, LinkResult]) -> list[IssueData]:
    d = page.data
    issues: list[IssueData] = []
    if not d.canonical:
        issues.append(IssueData("canonical_missing", "notice", "The page has no canonical tag", index))
    else:
        result = links.get(normalize_url(d.canonical))
        if result and (result.is_broken or result.status_code != 200):
            status = result.error or result.status_code
            issues.append(IssueData("canonical_broken", "warning", f"Canonical URL returns {status}",
                                    index, {"canonical": d.canonical, "status": status}))
    if d.is_noindex:
        issues.append(IssueData("noindex_page", "notice", "The page has a noindex robots tag", index))
    if urlsplit(page.final_url).scheme == "http":
        issues.append(IssueData("not_https", "critical", "The page is served over plain HTTP", index))
    if d.insecure_resources:
        issues.append(IssueData("mixed_content", "warning",
                                f"{len(d.insecure_resources)} resource(s) load over http://",
                                index, {"resources": _sample(d.insecure_resources)}))
    if not d.has_viewport:
        issues.append(IssueData("viewport_missing", "warning", "The page has no viewport meta tag", index))
    if d.json_ld_invalid:
        issues.append(IssueData("structured_data_invalid", "warning",
                                f"{d.json_ld_invalid} JSON-LD block(s) are not valid JSON", index))
    if d.json_ld_missing_type:
        issues.append(IssueData("structured_data_missing_type", "notice",
                                f"{d.json_ld_missing_type} JSON-LD block(s) have no @type", index))
    if not d.lang:
        issues.append(IssueData("lang_missing", "notice", "The <html> tag has no lang attribute", index))
    return issues


def check_links(page: PageResult, index: int, links: dict[str, LinkResult], root_host: str) -> list[IssueData]:
    broken_internal, broken_external, chains, loops, to_redirect = [], [], [], [], []
    for url in page.data.links:
        result = links.get(url)
        if result is None:
            continue  # not checked (over the link limit)
        internal = is_internal(url, root_host)
        if result.redirect_loop:
            loops.append(url)
        elif result.is_broken:
            entry = {"url": url, "status": result.status_code, "error": result.error}
            (broken_internal if internal else broken_external).append(entry)
        elif result.redirect_hops > 1:
            chains.append({"url": url, "hops": result.redirect_hops, "final_url": result.final_url})
        elif result.redirect_hops == 1 and internal:
            to_redirect.append({"url": url, "final_url": result.final_url})

    issues: list[IssueData] = []
    if broken_internal:
        issues.append(IssueData("broken_internal_link", "critical",
                                f"{len(broken_internal)} broken internal link(s)", index,
                                {"links": broken_internal[:20], "count": len(broken_internal)}))
    if broken_external:
        issues.append(IssueData("broken_external_link", "warning",
                                f"{len(broken_external)} broken external link(s)", index,
                                {"links": broken_external[:20], "count": len(broken_external)}))
    if loops:
        issues.append(IssueData("redirect_loop", "critical", f"{len(loops)} link(s) lead to a redirect loop",
                                index, {"links": _sample(loops), "count": len(loops)}))
    if chains:
        issues.append(IssueData("redirect_chain", "warning", f"{len(chains)} link(s) go through a redirect chain",
                                index, {"links": chains[:20], "count": len(chains)}))
    if to_redirect:
        issues.append(IssueData("internal_link_to_redirect", "notice",
                                f"{len(to_redirect)} internal link(s) point to a redirect",
                                index, {"links": to_redirect[:20], "count": len(to_redirect)}))
    return issues


def _graded(value, warn, critical) -> str | None:
    if value is None or value <= warn:
        return None
    return "critical" if value > critical else "warning"


def check_performance(page: PageResult, index: int, s: Settings) -> list[IssueData]:
    p = page.performance
    if p is None:
        return []
    issues: list[IssueData] = []
    if p.ttfb_ms is not None and p.ttfb_ms > s.slow_ttfb_ms:
        issues.append(IssueData("slow_ttfb", "warning", f"Time to first byte is {p.ttfb_ms} ms", index,
                                {"ttfb_ms": p.ttfb_ms}))
    if p.load_ms is not None and p.load_ms > s.slow_load_ms:
        issues.append(IssueData("slow_load", "warning", f"The page took {p.load_ms / 1000:.1f} s to load", index,
                                {"load_ms": p.load_ms}))
    if p.page_bytes and p.page_bytes > s.heavy_page_bytes:
        issues.append(IssueData("heavy_page", "warning", f"The page downloads {p.page_bytes / 1e6:.1f} MB", index,
                                {"page_bytes": p.page_bytes}))
    if sev := _graded(p.lcp_ms, s.lcp_warn_ms, s.lcp_critical_ms):
        issues.append(IssueData("lcp_poor", sev, f"LCP is {p.lcp_ms / 1000:.1f} s", index, {"lcp_ms": p.lcp_ms}))
    if sev := _graded(p.cls, s.cls_warn, s.cls_critical):
        issues.append(IssueData("cls_poor", sev, f"CLS is {p.cls:.2f}", index, {"cls": p.cls}))
    if sev := _graded(p.tbt_ms, s.tbt_warn_ms, s.tbt_critical_ms):
        issues.append(IssueData("tbt_poor", sev, f"Total blocking time is {p.tbt_ms} ms", index,
                                {"tbt_ms": p.tbt_ms}))
    return issues


def page_issues(page: PageResult, index: int, links: dict[str, LinkResult], root_host: str,
                s: Settings = default_settings) -> list[IssueData]:
    issues = check_status(page, index)
    if not page.is_ok:
        return issues
    return (
        issues
        + check_meta(page, index, s)
        + check_content(page, index, s)
        + check_technical(page, index, links)
        + check_links(page, index, links, root_host)
        + check_performance(page, index, s)
    )
