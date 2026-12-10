from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.crawler.url_safety import HostGuard, UnsafeURLError
from app.db import get_session
from app.models import Audit, Project, User, utcnow
from app.schemas import AuditSummary, ProjectCreate, ProjectOut, ScheduleUpdate
from app.security import current_user

router = APIRouter(prefix="/projects", tags=["projects"])


async def get_project_or_404(session: AsyncSession, project_id: int, user: User) -> Project:
    project = await session.get(Project, project_id)
    if project is None or project.owner_id != user.id:  # do not reveal other users' ids
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return project


async def _latest_audits(session: AsyncSession, project_ids: list[int]) -> dict[int, Audit]:
    if not project_ids:
        return {}
    latest_ids = (
        select(func.max(Audit.id)).where(Audit.project_id.in_(project_ids)).group_by(Audit.project_id)
    )
    audits = await session.scalars(select(Audit).where(Audit.id.in_(latest_ids)))
    return {a.project_id: a for a in audits}


def _project_out(project: Project, latest: Audit | None) -> ProjectOut:
    out = ProjectOut.model_validate(project, from_attributes=True)
    out.latest_audit = AuditSummary.model_validate(latest) if latest else None
    return out


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(body: ProjectCreate, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    try:
        await HostGuard().check(body.root_url)
    except UnsafeURLError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    project = Project(name=body.name.strip(), root_url=body.root_url, owner_id=user.id)
    session.add(project)
    await session.commit()
    return _project_out(project, None)


@router.get("", response_model=list[ProjectOut])
async def list_projects(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    projects = (await session.scalars(
        select(Project).where(Project.owner_id == user.id).order_by(Project.created_at.desc())
    )).all()
    latest = await _latest_audits(session, [p.id for p in projects])
    return [_project_out(p, latest.get(p.id)) for p in projects]


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: int, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)):
    project = await get_project_or_404(session, project_id, user)
    latest = await _latest_audits(session, [project_id])
    return _project_out(project, latest.get(project_id))


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: int, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)):
    project = await get_project_or_404(session, project_id, user)
    await session.delete(project)
    await session.commit()


@router.put("/{project_id}/schedule", response_model=ProjectOut)
async def set_schedule(project_id: int, body: ScheduleUpdate, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)):
    project = await get_project_or_404(session, project_id, user)
    if body.schedule == "off":
        project.next_run_at = None
    elif body.schedule != project.schedule:
        project.next_run_at = utcnow() + timedelta(days=1 if body.schedule == "daily" else 7)
    project.schedule = body.schedule
    project.schedule_device = body.device
    project.schedule_max_pages = body.max_pages
    project.schedule_max_depth = body.max_depth
    project.alerts_enabled = body.alerts_enabled
    await session.commit()
    latest = await _latest_audits(session, [project_id])
    return _project_out(project, latest.get(project_id))