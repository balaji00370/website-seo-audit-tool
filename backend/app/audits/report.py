"""Builds the PDF report: a plain HTML page printed by Chromium.

Everything that came from the audited website is HTML-escaped, and the page is
rendered with JavaScript off and all network requests blocked.
"""

from html import escape

from playwright.sync_api import sync_playwright

from app.audits.registry import RULES
from app.models import Audit, Issue, Project
from app.schemas import Comparison

ORDER = {"critical": 0, "warning": 1, "notice": 2}
CSS = """
body { font: 11px/1.5 system-ui, "Segoe UI", sans-serif; color: #191919; }
h1 { font-size: 22px; margin: 0; } h2 { font-size: 14px; margin: 22px 0 8px; }
.muted { color: #666; } .score { font-size: 54px; font-weight: 700; line-height: 1.1; }
table { width: 100%; border-collapse: collapse; } th, td { text-align: left; padding: 4px 8px 4px 0;
  border-bottom: 1px solid #ddd; vertical-align: top; } td.n, th.n { text-align: right; }
.rule { break-inside: avoid; margin-bottom: 12px; } .rule h3 { font-size: 12px; margin: 0; }
ul { margin: 4px 0 0; padding-left: 16px; word-break: break-all; }
"""


def band(score: int) -> str:
    return "Good" if score >= 90 else "Needs work" if score >= 50 else "Poor"


def build_html(project: Project, audit: Audit, issues: list[tuple[Issue, str | None]],
               comparison: Comparison | None) -> str:
    groups: dict[str, list[tuple[Issue, str | None]]] = {}
    for issue, url in issues:
        groups.setdefault(issue.rule_id, []).append((issue, url))
    ordered = sorted(groups.items(), key=lambda g: (min(ORDER[i.severity] for i, _ in g[1]), -len(g[1])))

    parts = [
        f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>",
        f"<h1>SEO audit: {escape(project.name)}</h1>",
        f"<p class='muted'>{escape(project.root_url)} · {escape(audit.device)} · "
        f"{audit.finished_at:%d %B %Y} · {audit.pages_crawled} pages</p>",
        f"<div class='score'>{audit.score}<span class='muted' style='font-size:18px'>/100</span></div>",
        f"<p><b>{band(audit.score)}</b></p><h2>Score by category</h2><table>",
    ]
    parts += [f"<tr><td>{escape(k.title())}</td><td class='n'>{v}</td></tr>"
              for k, v in (audit.category_scores or {}).items()]
    parts.append("</table>")

    if comparison:
        change = f"{comparison.score_change:+d}"
        parts.append(
            f"<h2>Since the previous audit ({comparison.base.finished_at:%d %B %Y})</h2>"
            f"<p>Score {comparison.base.score} → {comparison.current.score} ({change}). "
            f"{len(comparison.fixed)} issue(s) fixed, {len(comparison.new)} new, "
            f"{comparison.unchanged} unchanged.</p>")

    parts.append("<h2>Issues and how to fix them</h2>")
    if not ordered:
        parts.append("<p>No issues found.</p>")
    for rule_id, items in ordered:
        rule = RULES.get(rule_id)
        severity = min((i.severity for i, _ in items), key=ORDER.get)
        urls = [url for _, url in items if url]
        where = f"{len(urls)} page(s)" if urls else "whole site"
        parts.append(
            f"<div class='rule'><h3>[{severity.upper()}] {escape(rule.title if rule else rule_id)} "
            f"<span class='muted'>({where})</span></h3><div>{escape(rule.fix if rule else '')}</div>")
        if urls:
            shown = "".join(f"<li>{escape(u)}</li>" for u in urls[:10])
            more = f"<li>… and {len(urls) - 10} more</li>" if len(urls) > 10 else ""
            parts.append(f"<ul>{shown}{more}</ul>")
        parts.append("</div>")
    parts.append("</body></html>")
    return "".join(parts)


def render_pdf(html: str) -> bytes:
    """Blocking; call through asyncio.to_thread (works with any server event loop)."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(java_script_enabled=False)
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_content(html)
            return page.pdf(format="A4", print_background=True,
                            margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
        finally:
            browser.close()
