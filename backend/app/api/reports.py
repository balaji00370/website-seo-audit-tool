import asyncio
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.audits import get_audit_or_404
from app.audits.compare import compare_audits, previous_audit
from app.audits.registry import RULES
from app.audits.report import build_html, render_pdf
from app.db import get_session
from app.models import Issue, Page, Project, User
from app.security import current_user

router = APIRouter(tags=["reports"])
_pdf_slots = asyncio.Semaphore(2)  # each PDF starts a browser


async def _issue_rows(session: AsyncSession, audit_id: int):
    rows = await session.execute(
        select(Issue, Page.final_url)
        .outerjoin(Page, Page.id == Issue.page_id)
        .where(Issue.audit_id == audit_id)
        .order_by(Issue.severity, Issue.rule_id, Issue.id)
    )
    return rows.all()


def _cell(value: str) -> str:
    """Stop spreadsheet programs treating website text as a formula."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@router.get("/audits/{audit_id}/report.csv")
async def issues_csv(audit_id: int, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session)):
    await get_audit_or_404(session, audit_id, user)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["severity", "category", "rule", "page_url", "message", "how_to_fix"])
    for issue, url in await _issue_rows(session, audit_id):
        rule = RULES.get(issue.rule_id)
        writer.writerow([_cell(v) for v in (
            issue.severity, issue.category, rule.title if rule else issue.rule_id,
            url or "(whole site)", issue.message, rule.fix if rule else "")])
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="seo-audit-{audit_id}.csv"'},
    )


@router.get("/audits/{audit_id}/report.pdf")
async def report_pdf(audit_id: int, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session)):
    audit = await get_audit_or_404(session, audit_id, user)
    if audit.status != "completed":
        raise HTTPException(status.HTTP_409_CONFLICT, "The audit has not finished")
    project = await session.get(Project, audit.project_id)
    base = await previous_audit(session, audit)
    comparison = await compare_audits(session, base, audit) if base else None
    html = build_html(project, audit, await _issue_rows(session, audit_id), comparison)
    async with _pdf_slots:
        pdf = await asyncio.to_thread(render_pdf, html)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="seo-audit-{audit_id}.pdf"'})
