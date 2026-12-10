"""What changed between two audits of the same website."""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audits.registry import RULES
from app.models import Audit, Issue, Page
from app.schemas import AuditSummary, CompareIssue, Comparison


async def previous_audit(session: AsyncSession, audit: Audit) -> Audit | None:
    """The last completed audit before this one, for the same website and device."""
    return await session.scalar(
        select(Audit).where(Audit.project_id == audit.project_id, Audit.device == audit.device,
                            Audit.status == "completed", Audit.id < audit.id)
        .order_by(Audit.id.desc()).limit(1)
    )


async def _issues(session: AsyncSession, audit_id: int) -> dict[tuple[str, str | None], Issue]:
    rows = await session.execute(
        select(Issue, Page.final_url).outerjoin(Page, Page.id == Issue.page_id)
        .where(Issue.audit_id == audit_id).order_by(Issue.id)
    )
    return {(issue.rule_id, url): issue for issue, url in rows.all()}


def _out(key: tuple[str, str | None], issue: Issue) -> CompareIssue:
    rule = RULES.get(issue.rule_id)
    return CompareIssue(rule_id=issue.rule_id, title=rule.title if rule else issue.rule_id,
                        severity=issue.severity, page_url=key[1], message=issue.message)


async def compare_audits(session: AsyncSession, base: Audit, current: Audit) -> Comparison:
    old, new = await _issues(session, base.id), await _issues(session, current.id)
    crawled = set((await session.scalars(select(Page.final_url).where(Page.audit_id == current.id))).all())
    seen_before = set((await session.scalars(select(Page.final_url).where(Page.audit_id == base.id))).all())
    gone = [k for k in old if k not in new]
    fixed = [k for k in gone if k[1] is None or k[1] in crawled]

    rank = {"critical": 0, "warning": 1, "notice": 2}

    def ordered(keys, source) -> list[CompareIssue]:
        items = [_out(k, source[k]) for k in keys]
        return sorted(items, key=lambda i: (rank[i.severity], i.title, i.page_url or ""))

    counts = Counter("unchanged" for k in new if k in old)
    return Comparison(
        base=AuditSummary.model_validate(base), current=AuditSummary.model_validate(current),
        score_change=(current.score or 0) - (base.score or 0),
        new=[i.model_copy(update={"new_page": bool(i.page_url) and i.page_url not in seen_before})
             for i in ordered([k for k in new if k not in old], new)],
        fixed=ordered(fixed, old),
        unchanged=counts["unchanged"], not_rechecked=len(gone) - len(fixed),
    )
