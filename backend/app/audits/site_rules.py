"""Checks that compare pages with each other, or apply to the whole site."""

from collections import defaultdict

from app.audits.registry import IssueData
from app.crawler.crawler import CrawlResult
from app.crawler.urls import normalize_url


def _duplicates(result: CrawlResult, field: str, rule_id: str, label: str) -> list[IssueData]:
    groups: dict[str, list[int]] = defaultdict(list)
    for index, page in enumerate(result.pages):
        if page.is_ok and not page.data.is_noindex:
            value = getattr(page.data, field)
            if value:
                groups[value.strip().lower()].append(index)

    issues: list[IssueData] = []
    for indexes in groups.values():
        if len(indexes) < 2:
            continue
        urls = [result.pages[i].final_url for i in indexes]
        for i in indexes:
            others = [u for u in urls if u != result.pages[i].final_url]
            issues.append(IssueData(rule_id, "warning",
                                    f"Same {label} as {len(others)} other page(s)", i,
                                    {"value": getattr(result.pages[i].data, field), "other_pages": others[:20]}))
    return issues


def sitemap_issues(result: CrawlResult) -> list[IssueData]:
    sitemap = result.robots.sitemap
    if not sitemap.found:
        return [IssueData("sitemap_missing", "notice", "No XML sitemap was found", None,
                          {"checked": result.robots.sitemaps or ["/sitemap.xml"]})]
    issues: list[IssueData] = []
    if sitemap.errors:
        issues.append(IssueData("sitemap_invalid", "warning", f"{len(sitemap.errors)} problem(s) reading the sitemap",
                                None, {"links": sitemap.errors[:20]}))

    bad = []
    for url in sitemap.urls:
        check = result.links.get(normalize_url(url))
        if check and (check.is_broken or check.redirect_hops):
            bad.append({"url": url, "status": check.status_code, "error": check.error
                        or ("Redirects" if check.redirect_hops else None)})
    if bad:
        issues.append(IssueData("sitemap_broken_url", "warning",
                                f"{len(bad)} URL(s) in the sitemap are broken or redirect", None,
                                {"links": bad[:20], "count": len(bad)}))

    # Only report missing pages when the whole sitemap was read.
    if sitemap.urls and not sitemap.truncated and not sitemap.errors:
        listed = {normalize_url(u) for u in sitemap.urls}
        for index, page in enumerate(result.pages):
            if page.is_ok and not page.data.is_noindex and page.status_code and page.status_code < 300:
                if normalize_url(page.final_url) not in listed:
                    issues.append(IssueData("page_missing_from_sitemap", "notice",
                                            "This page is not listed in the sitemap", index))
    return issues


def site_issues(result: CrawlResult) -> list[IssueData]:
    issues = _duplicates(result, "title", "title_duplicate", "title")
    issues += _duplicates(result, "meta_description", "meta_description_duplicate", "meta description")
    return issues + sitemap_issues(result)
