from app.audits.registry import RULES, IssueData
from app.audits.rules import page_issues
from app.audits.scoring import compute_scores
from app.crawler.crawler import PageResult
from app.crawler.link_checker import LinkResult
from app.crawler.page_data import PageData
from app.crawler.performance import PerformanceData

GOOD = PageData(
    title="A good title that is between thirty and sixty",
    meta_description="x" * 100, canonical="https://site.com/", h1_texts=["Hi"], word_count=500,
    lang="en", has_viewport=True, og_title="t", og_image="i", twitter_card="summary", links=[],
)


def page(data=None, status=200, perf=None, url="https://site.com/", error=None):
    return PageResult(url=url, final_url=url, depth=0, status_code=status, data=data, performance=perf, error=error)


def rule_ids(issues):
    return {i.rule_id for i in issues}


LINKS_OK = {"https://site.com/": LinkResult("https://site.com/", 200, "https://site.com/")}


def test_good_page_has_no_issues():
    assert page_issues(page(GOOD), 0, LINKS_OK, "site.com") == []


def test_meta_problems():
    d = PageData(title="x" * 80, h1_texts=[], word_count=10, links=[])
    ids = rule_ids(page_issues(page(d), 0, {}, "site.com"))
    assert {"title_too_long", "meta_description_missing", "h1_missing", "thin_content",
            "canonical_missing", "viewport_missing", "lang_missing", "og_tags_missing"} <= ids


def test_status_codes():
    assert rule_ids(page_issues(page(None, 404), 0, {}, "site.com")) == {"page_4xx"}
    assert rule_ids(page_issues(page(None, 503), 0, {}, "site.com")) == {"page_5xx"}
    assert rule_ids(page_issues(page(None, 301, error="Redirect loop"), 0, {}, "site.com")) == {"redirect_loop"}
    assert rule_ids(page_issues(page(None, None, error="Timed out"), 0, {}, "site.com")) == {"page_unreachable"}


def test_link_rules():
    d = PageData(**{**GOOD.__dict__, "links": ["https://site.com/gone", "https://ext.com/x",
                                               "https://site.com/old", "https://site.com/chain"]})
    links = {
        **LINKS_OK,
        "https://site.com/gone": LinkResult("https://site.com/gone", 404),
        "https://ext.com/x": LinkResult("https://ext.com/x", None, error="Timed out"),
        "https://site.com/old": LinkResult("https://site.com/old", 200, redirect_hops=1),
        "https://site.com/chain": LinkResult("https://site.com/chain", 200, redirect_hops=3),
    }
    ids = rule_ids(page_issues(page(d), 0, links, "site.com"))
    assert ids == {"broken_internal_link", "broken_external_link", "internal_link_to_redirect", "redirect_chain"}


def test_performance_grading():
    perf = PerformanceData(ttfb_ms=900, load_ms=5000, lcp_ms=4500, cls=0.15, tbt_ms=100, page_bytes=4_000_000)
    issues = {i.rule_id: i.severity for i in page_issues(page(GOOD, perf=perf), 0, LINKS_OK, "site.com")}
    assert issues == {"slow_ttfb": "warning", "slow_load": "warning", "heavy_page": "warning",
                      "lcp_poor": "critical", "cls_poor": "warning"}


def test_every_rule_used_is_registered():
    for rule_id in RULES:
        assert RULES[rule_id].severity in ("critical", "warning", "notice")


def test_score_perfect_and_empty():
    assert compute_scores([], 10)[0] == 100
    assert compute_scores([], 0)[0] == 0


def test_score_weights_by_share_of_pages():
    # Critical rule on half the pages: 10 * 0.5 = 5 points off.
    issues = [IssueData("title_missing", "critical", "", i) for i in range(5)]
    score, cats = compute_scores(issues, 10)
    assert score == 95
    assert cats["meta"] == 95 and cats["links"] == 100


def test_site_wide_issue_counts_as_all_pages():
    assert compute_scores([IssueData("sitemap_missing", "notice", "", None)], 10)[0] == 99


def test_one_rule_cannot_cost_more_than_critical_weight():
    issues = [IssueData("broken_internal_link", "critical", "", None)] * 5
    assert compute_scores(issues, 10)[0] == 90
