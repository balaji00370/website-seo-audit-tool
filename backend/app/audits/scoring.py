"""Health score. See docs/ARCHITECTURE.md section 7.

penalty(rule) = Σ over affected pages of weight[severity] ÷ pages crawled
score         = max(0, round(100 − Σ penalty(rule)))

A site-wide issue (no page) counts as affecting every page.
"""

from collections import defaultdict

from app.audits.registry import RULES, IssueData

WEIGHTS = {"critical": 10, "warning": 4, "notice": 1}
CATEGORIES = ("meta", "content", "links", "performance", "technical")


def _score(issues: list[IssueData], total_pages: int) -> int:
    if total_pages <= 0:
        return 0
    penalties: dict[str, float] = defaultdict(float)
    for issue in issues:
        weight = WEIGHTS[issue.severity]
        penalties[issue.rule_id] += weight if issue.page_index is None else weight / total_pages
    # A rule can never cost more than its highest weight.
    total = sum(min(p, WEIGHTS["critical"]) for p in penalties.values())
    return max(0, round(100 - total))


def compute_scores(issues: list[IssueData], total_pages: int) -> tuple[int, dict[str, int]]:
    by_category = {
        category: _score([i for i in issues if RULES[i.rule_id].category == category], total_pages)
        for category in CATEGORIES
    }
    return _score(issues, total_pages), by_category
