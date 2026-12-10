from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.projects import get_project_or_404
from app.audits.compare import compare_audits, previous_audit
from app.audits.registry import RULES
from app.config import settings
from app.db import get_session
from app.models import Audit, Issue, Link, Page, Project, User, utcnow
from app.schemas import (
    AuditCreate,
    AuditDetail,
    AuditSummary,
    Comparison,
    IssueOut,
    LinkOut,
    PageDetail,
    PageOut,
    Paginated,
    RuleGroup,
    RuleOut,
)
from app.security import current_user

router = APIRouter(tags=["audits"])

SEVERITY_RANK = {"critical": 0, "warning": 1, "notice": 2}
PageSize = Query(50, ge=1, le=500)


async def get_audit_or_404(session: AsyncSession, audit_id: int, user: User) -> Audit:
    audit = await session.scalar(
        select(Audit).join(Project, Project.id == Audit.project_id)
        .where(Audit.id == audit_id, Project.owner_id == user.id)
    )
    if audit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit not found")
    return audit


async def paginate(session: AsyncSession, query: Select, page: int, page_size: int) -> tuple[list, int]:
    total = await session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = (await session.execute(query.offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total or 0


# ---- audits ---------------------------------------------------------------

@router.post("/projects/{project_id}/audits", response_model=AuditSummary,
             status_code=status.HTTP_202_ACCEPTED)
async def start_audit(
    user: User = Depends(current_user),
    *,project_id: int, body: AuditCreate, session: AsyncSession = Depends(get_session)):
    await get_project_or_404(session, project_id, user)
    active = await session.scalar(
        select(Audit.id).where(Audit.project_id == project_id, Audit.status.in_(("queued", "running")))
    )
    if active:
        raise HTTPException(status.HTTP_409_CONFLICT, "An audit is already running for this project")
    recent = await session.scalar(
        select(func.count(Audit.id)).join(Project, Project.id == Audit.project_id)
        .where(Project.owner_id == user.id, Audit.created_at > utcnow() - timedelta(hours=1))
    )
    if recent >= settings.max_audits_per_hour:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Audit limit reached. Try again later.")
    audit = Audit(project_id=project_id, device=body.device, max_pages=body.max_pages, max_depth=body.max_depth)
    session.add(audit)
    await session.commit()
    return audit


@router.get("/projects/{project_id}/audits", response_model=list[AuditSummary])
async def list_audits(
    user: User = Depends(current_user),
    *,project_id: int, session: AsyncSession = Depends(get_session)):
    await get_project_or_404(session, project_id, user)
    audits = await session.scalars(
        select(Audit).where(Audit.project_id == project_id).order_by(Audit.created_at.desc())
    )
    return audits.all()


@router.get("/audits/{audit_id}", response_model=AuditDetail)
async def get_audit(
    user: User = Depends(current_user),
    *,audit_id: int, session: AsyncSession = Depends(get_session)):
    audit = await get_audit_or_404(session, audit_id, user)
    project = await session.get(Project, audit.project_id)

    severity_rows = await session.execute(
        select(Issue.severity, func.count()).where(Issue.audit_id == audit_id).group_by(Issue.severity)
    )
    category_rows = await session.execute(
        select(Issue.category, func.count()).where(Issue.audit_id == audit_id).group_by(Issue.category)
    )
    broken = await session.scalar(
        select(func.count(func.distinct(Link.target_url))).where(
            Link.audit_id == audit_id,
            or_(Link.status_code >= 400, Link.status_code.is_(None), Link.error.is_not(None)),
        )
    )
    averages = (await session.execute(
        select(func.avg(Page.load_ms), func.avg(Page.lcp_ms), func.avg(Page.cls), func.avg(Page.tbt_ms))
        .where(Page.audit_id == audit_id)
    )).one()

    def as_int(v):
        return None if v is None else int(round(v))

    return AuditDetail(
        **AuditSummary.model_validate(audit).model_dump(),
        root_url=project.root_url,
        project_name=project.name,
        issue_counts={"critical": 0, "warning": 0, "notice": 0, **dict(severity_rows.all())},
        category_counts=dict(category_rows.all()),
        broken_links=broken or 0,
        avg_load_ms=as_int(averages[0]),
        avg_lcp_ms=as_int(averages[1]),
        avg_cls=None if averages[2] is None else round(float(averages[2]), 3),
        avg_tbt_ms=as_int(averages[3]),
    )


@router.get("/audits/{audit_id}/compare", response_model=Comparison)
async def compare(
    audit_id: int,
    base: int | None = Query(None, description="Older audit; defaults to the previous one"),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    current = await get_audit_or_404(session, audit_id, user)
    older = await get_audit_or_404(session, base, user) if base else await previous_audit(session, current)
    if older is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no earlier audit to compare with")
    if older.project_id != current.project_id or older.status != "completed" or current.status != "completed":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose two completed audits of the same website")
    return await compare_audits(session, older, current)


# ---- pages ----------------------------------------------------------------

@router.get("/audits/{audit_id}/pages", response_model=Paginated[PageOut])
async def list_pages(
    user: User = Depends(current_user),
    *,
    audit_id: int,
    status_filter: Literal["ok", "redirect", "client_error", "server_error", "failed"] | None = Query(
        None, alias="status"),
    has_issues: bool | None = None,
    q: str | None = Query(None, description="Text to find in the URL or title"),
    sort: Literal["url", "status", "load_ms", "issues", "depth"] = "depth",
    page: int = Query(1, ge=1),
    page_size: int = PageSize,
    session: AsyncSession = Depends(get_session),
):
    await get_audit_or_404(session, audit_id, user)
    issue_count = (
        select(Issue.page_id, func.count().label("n")).where(Issue.audit_id == audit_id)
        .group_by(Issue.page_id).subquery()
    )
    count_col = func.coalesce(issue_count.c.n, 0)
    query = (
        select(Page, count_col.label("issue_count"))
        .outerjoin(issue_count, issue_count.c.page_id == Page.id)
        .where(Page.audit_id == audit_id)
    )
    ranges = {
        "ok": and_(Page.status_code >= 200, Page.status_code < 300),
        "redirect": and_(Page.status_code >= 300, Page.status_code < 400),
        "client_error": and_(Page.status_code >= 400, Page.status_code < 500),
        "server_error": Page.status_code >= 500,
        "failed": Page.status_code.is_(None),
    }
    if status_filter:
        query = query.where(ranges[status_filter])
    if has_issues is not None:
        query = query.where(count_col > 0 if has_issues else count_col == 0)
    if q:
        pattern = f"%{q}%"
        query = query.where(or_(Page.final_url.ilike(pattern), Page.title.ilike(pattern)))
    order = {
        "url": Page.final_url, "status": Page.status_code.desc(), "load_ms": Page.load_ms.desc().nulls_last(),
        "issues": count_col.desc(), "depth": Page.depth,
    }[sort]
    query = query.order_by(order, Page.id)

    rows, total = await paginate(session, query, page, page_size)
    items = []
    for row, n in rows:
        item = PageOut.model_validate(row)
        item.issue_count = n
        items.append(item)
    return Paginated[PageOut](items=items, total=total, page=page, page_size=page_size)


@router.get("/audits/{audit_id}/pages/{page_id}", response_model=PageDetail)
async def get_page(
    user: User = Depends(current_user),
    *,audit_id: int, page_id: int, session: AsyncSession = Depends(get_session)):
    await get_audit_or_404(session, audit_id, user)
    row = await session.get(Page, page_id)
    if row is None or row.audit_id != audit_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found")
    issues = (await session.scalars(select(Issue).where(Issue.page_id == page_id))).all()
    issues = sorted(issues, key=lambda i: SEVERITY_RANK[i.severity])
    detail = PageDetail(**PageOut.model_validate(row).model_dump(exclude={"issue_count"}),
                        issue_count=len(issues),
                        issues=[IssueOut.model_validate(i) for i in issues])
    return detail


# ---- issues ---------------------------------------------------------------

@router.get("/audits/{audit_id}/issues", response_model=Paginated[IssueOut])
async def list_issues(
    user: User = Depends(current_user),
    *,
    audit_id: int,
    severity: Literal["critical", "warning", "notice"] | None = None,
    category: Literal["meta", "content", "links", "performance", "technical"] | None = None,
    rule_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = PageSize,
    session: AsyncSession = Depends(get_session),
):
    await get_audit_or_404(session, audit_id, user)
    query = (
        select(Issue, Page.final_url)
        .outerjoin(Page, Page.id == Issue.page_id)
        .where(Issue.audit_id == audit_id)
        .order_by(Issue.id)
    )
    if severity:
        query = query.where(Issue.severity == severity)
    if category:
        query = query.where(Issue.category == category)
    if rule_id:
        query = query.where(Issue.rule_id == rule_id)
    rows, total = await paginate(session, query, page, page_size)
    items = []
    for issue, url in rows:
        item = IssueOut.model_validate(issue)
        item.page_url = url
        items.append(item)
    return Paginated[IssueOut](items=items, total=total, page=page, page_size=page_size)


@router.get("/audits/{audit_id}/issue-groups", response_model=list[RuleGroup])
async def issue_groups(
    user: User = Depends(current_user),
    *,audit_id: int, session: AsyncSession = Depends(get_session)):
    """Issues grouped by rule, worst first: the main list in the dashboard."""
    await get_audit_or_404(session, audit_id, user)
    rows = await session.execute(
        select(Issue.rule_id, Issue.severity, func.count(), func.count(Issue.page_id))
        .where(Issue.audit_id == audit_id).group_by(Issue.rule_id, Issue.severity)
    )
    groups: dict[str, RuleGroup] = {}
    for rule_id, severity, count, with_page in rows.all():
        rule = RULES.get(rule_id)
        if rule is None:
            continue
        group = groups.get(rule_id)
        if group is None:
            groups[rule_id] = RuleGroup(rule_id=rule_id, title=rule.title, category=rule.category,
                                        severity=severity, fix=rule.fix, pages_affected=with_page,
                                        site_wide=with_page < count)
        else:
            group.pages_affected += with_page
            group.site_wide = group.site_wide or with_page < count
            if SEVERITY_RANK[severity] < SEVERITY_RANK[group.severity]:
                group.severity = severity
    return sorted(groups.values(), key=lambda g: (SEVERITY_RANK[g.severity], -g.pages_affected))


# ---- links ----------------------------------------------------------------

@router.get("/audits/{audit_id}/links", response_model=Paginated[LinkOut])
async def list_links(
    user: User = Depends(current_user),
    *,
    audit_id: int,
    broken: bool | None = None,
    internal: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = PageSize,
    session: AsyncSession = Depends(get_session),
):
    await get_audit_or_404(session, audit_id, user)
    query = (
        select(Link, Page.final_url)
        .join(Page, Page.id == Link.source_page_id)
        .where(Link.audit_id == audit_id)
        .order_by(Link.status_code.desc().nulls_first(), Link.id)
    )
    is_broken = or_(Link.status_code >= 400, Link.status_code.is_(None), Link.error.is_not(None))
    if broken is not None:
        query = query.where(is_broken if broken else ~is_broken)
    if internal is not None:
        query = query.where(Link.is_internal == internal)
    rows, total = await paginate(session, query, page, page_size)
    items = []
    for link, source in rows:
        item = LinkOut.model_validate(link)
        item.source_url = source
        items.append(item)
    return Paginated[LinkOut](items=items, total=total, page=page, page_size=page_size)


# ---- rules ----------------------------------------------------------------

@router.get("/rules", response_model=list[RuleOut])
async def list_rules():
    return [RuleOut(**rule.__dict__) for rule in RULES.values()]
