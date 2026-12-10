from dataclasses import dataclass
from urllib.parse import urlsplit

from app.audits.registry import IssueData
from app.audits.rules import page_issues
from app.audits.scoring import compute_scores
from app.audits.site_rules import site_issues
from app.crawler.crawler import CrawlResult


@dataclass
class AuditOutcome:
    issues: list[IssueData]
    score: int
    category_scores: dict[str, int]


def analyze(result: CrawlResult) -> AuditOutcome:
    root_host = urlsplit(result.start_url).hostname or ""
    issues: list[IssueData] = []
    for index, page in enumerate(result.pages):
        issues += page_issues(page, index, result.links, root_host)
    issues += site_issues(result)
    score, categories = compute_scores(issues, len(result.pages))
    return AuditOutcome(issues=issues, score=score, category_scores=categories)
