"""Every SEO rule: its category, normal severity and how to fix it."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RuleInfo:
    id: str
    title: str
    category: str  # meta, content, links, performance, technical
    severity: str  # critical, warning, notice
    fix: str


@dataclass
class IssueData:
    rule_id: str
    severity: str
    message: str
    page_index: int | None = None  # index into CrawlResult.pages; None = whole site
    details: dict = field(default_factory=dict)

    @property
    def category(self) -> str:
        return RULES[self.rule_id].category


_RULES = [
    # Meta
    RuleInfo("title_missing", "Missing title tag", "meta", "critical",
             "Add a unique <title> to the page's <head> that describes its content."),
    RuleInfo("title_too_long", "Title too long", "meta", "warning",
             "Shorten the title to 60 characters or fewer so search results do not cut it off."),
    RuleInfo("title_too_short", "Title too short", "meta", "notice",
             "Use 30–60 characters to describe the page and include its main keyword."),
    RuleInfo("title_duplicate", "Duplicate title", "meta", "warning",
             "Give every page its own title so search engines can tell them apart."),
    RuleInfo("meta_description_missing", "Missing meta description", "meta", "warning",
             'Add <meta name="description" content="..."> summarising the page in 70–160 characters.'),
    RuleInfo("meta_description_length", "Meta description length", "meta", "notice",
             "Keep the description between 70 and 160 characters."),
    RuleInfo("meta_description_duplicate", "Duplicate meta description", "meta", "warning",
             "Write a different description for each page."),
    RuleInfo("og_tags_missing", "Missing Open Graph tags", "meta", "notice",
             "Add og:title and og:image meta tags so links shared on social media show a preview."),
    RuleInfo("twitter_card_missing", "Missing Twitter card", "meta", "notice",
             'Add <meta name="twitter:card" content="summary_large_image"> so shared links show a large preview.'),
    # Content
    RuleInfo("h1_missing", "Missing H1 heading", "content", "warning",
             "Add one <h1> heading that states the page's main topic."),
    RuleInfo("h1_multiple", "Multiple H1 headings", "content", "notice",
             "Use a single <h1> and <h2>–<h6> for sub-sections."),
    RuleInfo("img_alt_missing", "Images without alt text", "content", "warning",
             'Add an alt attribute to every image; use alt="" for purely decorative images.'),
    RuleInfo("thin_content", "Thin content", "content", "notice",
             "Pages with very little text rarely rank. Add useful content or mark the page noindex."),
    # Links and status
    RuleInfo("page_4xx", "Page returns a 4xx error", "links", "critical",
             "Restore the page, or redirect its URL (301) to the closest working page and update links to it."),
    RuleInfo("page_5xx", "Page returns a server error", "links", "critical",
             "Check the server logs; 5xx errors stop search engines from indexing the page."),
    RuleInfo("page_unreachable", "Page could not be loaded", "links", "critical",
             "The page timed out or failed to load. Check that the server responds reliably."),
    RuleInfo("broken_internal_link", "Broken internal links", "links", "critical",
             "Fix or remove links to pages on your site that return errors."),
    RuleInfo("broken_external_link", "Broken external links", "links", "warning",
             "Update or remove links to other sites that no longer work."),
    RuleInfo("redirect_chain", "Redirect chains", "links", "warning",
             "Point links straight at the final URL instead of through several redirects."),
    RuleInfo("redirect_loop", "Redirect loops", "links", "critical",
             "A URL redirects back to itself. Fix the redirect rules on the server."),
    RuleInfo("internal_link_to_redirect", "Internal links to redirects", "links", "notice",
             "Update internal links to point to the final URL, avoiding an extra request."),
    # Technical
    RuleInfo("canonical_missing", "Missing canonical tag", "technical", "notice",
             'Add <link rel="canonical" href="..."> pointing at the preferred URL of the page.'),
    RuleInfo("canonical_broken", "Broken canonical URL", "technical", "warning",
             "The canonical tag points at a URL that does not work. Point it at a page that returns 200."),
    RuleInfo("noindex_page", "Page set to noindex", "technical", "notice",
             "This page asks search engines not to index it. Remove the noindex tag if that is not intended."),
    RuleInfo("not_https", "Page not served over HTTPS", "technical", "critical",
             "Serve the site over HTTPS and redirect HTTP URLs to it."),
    RuleInfo("mixed_content", "Mixed content", "technical", "warning",
             "Load every image, script and stylesheet over https:// on HTTPS pages."),
    RuleInfo("viewport_missing", "Missing viewport tag", "technical", "warning",
             'Add <meta name="viewport" content="width=device-width, initial-scale=1"> for mobile devices.'),
    RuleInfo("lang_missing", "Missing language attribute", "technical", "notice",
             'Add a lang attribute to the <html> tag, for example <html lang="en">.'),
    RuleInfo("sitemap_missing", "No XML sitemap", "technical", "notice",
             "Publish /sitemap.xml listing your pages and reference it in robots.txt."),
    RuleInfo("sitemap_invalid", "Invalid sitemap", "technical", "warning",
             "Fix the sitemap so it is valid XML with a <urlset> or <sitemapindex> root, and every file can be downloaded."),
    RuleInfo("sitemap_broken_url", "Sitemap lists broken or redirected URLs", "technical", "warning",
             "List only URLs that return 200. Remove dead pages and replace redirected URLs with their targets."),
    RuleInfo("page_missing_from_sitemap", "Page not in sitemap", "technical", "notice",
             "Add this indexable page to the XML sitemap."),
    RuleInfo("structured_data_invalid", "Invalid structured data", "technical", "warning",
             "A JSON-LD block is not valid JSON, so search engines ignore it. Fix the syntax."),
    RuleInfo("structured_data_missing_type", "Structured data without @type", "technical", "notice",
             "Give every JSON-LD object an @type, for example Article, Product or Organization."),
    # Performance
    RuleInfo("slow_ttfb", "Slow server response", "performance", "warning",
             "Time to first byte is over 800 ms. Add caching, a CDN or faster hosting."),
    RuleInfo("slow_load", "Slow page load", "performance", "warning",
             "The page takes over 3 seconds to load. Reduce and compress images, scripts and fonts."),
    RuleInfo("heavy_page", "Heavy page", "performance", "warning",
             "The page downloads more than 3 MB. Compress images and remove unused code."),
    RuleInfo("lcp_poor", "Slow Largest Contentful Paint", "performance", "warning",
             "Make the main content appear sooner: optimise the largest image, preload it, cut render-blocking CSS and JS."),
    RuleInfo("cls_poor", "Layout shifts", "performance", "warning",
             "Set width and height on images and embeds, and reserve space for content loaded later."),
    RuleInfo("tbt_poor", "Long main-thread blocking", "performance", "warning",
             "JavaScript blocks the page for too long. Split, defer or remove heavy scripts."),
]

RULES: dict[str, RuleInfo] = {rule.id: rule for rule in _RULES}
