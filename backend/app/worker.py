"""Background worker: picks queued audits from the database and runs them.

    python -m app.worker

Several workers can run at once. A worker claims a job with a conditional
UPDATE (status 'queued' -> 'running'); only one worker's update can succeed,
so no job runs twice. This works on PostgreSQL and SQLite alike.
"""

import asyncio
import logging
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import select, update

from app.alerts import send_alert_if_worse
from app.audits.analyze import analyze
from app.config import settings
from app.crawler.crawler import CrawlOptions, CrawlResult, crawl
from app.crawler.url_safety import UnsafeURLError
from app.crawler.urls import is_internal, normalize_url
from app.db import SessionLocal
from app.models import Audit, Issue, Link, Page, Project, utcnow

log = logging.getLogger("worker")


async def claim_next_audit() -> int | None:
    async with SessionLocal() as session:
        candidates = await session.scalars(
            select(Audit.id).where(Audit.status == "queued").order_by(Audit.created_at).limit(5)
        )
        for audit_id in candidates.all():
            claimed = await session.execute(
                update(Audit)
                .where(Audit.id == audit_id, Audit.status == "queued")
                .values(status="running", started_at=utcnow())
            )
            await session.commit()
            if claimed.rowcount == 1:
                return audit_id
    return None


SCHEDULE_INTERVALS = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1)}


async def enqueue_due_audits() -> None:
    """Queue an audit for every website whose schedule is due."""
    async with SessionLocal() as session:
        due = (await session.scalars(
            select(Project).where(Project.schedule.in_(SCHEDULE_INTERVALS), Project.next_run_at <= utcnow())
        )).all()
        for project in due:
            # Moving next_run_at only if it is unchanged means one worker wins.
            claimed = await session.execute(
                update(Project)
                .where(Project.id == project.id, Project.next_run_at == project.next_run_at)
                .values(next_run_at=utcnow() + SCHEDULE_INTERVALS[project.schedule])
                .execution_options(synchronize_session=False)
            )
            active = await session.scalar(
                select(Audit.id).where(Audit.project_id == project.id, Audit.status.in_(("queued", "running")))
            )
            if claimed.rowcount == 1 and not active:
                session.add(Audit(project_id=project.id, device=project.schedule_device,
                                  max_pages=project.schedule_max_pages, max_depth=project.schedule_max_depth))
            await session.commit()


async def fail_stale_audits() -> None:
    """Audits left 'running' far past the time limit belong to a worker that stopped."""
    cutoff = utcnow() - timedelta(seconds=settings.audit_timeout_seconds + 120)
    async with SessionLocal() as session:
        await session.execute(
            update(Audit)
            .where(Audit.status == "running", Audit.started_at < cutoff)
            .values(status="failed", finished_at=utcnow(),
                    error="The worker stopped during this audit. Start a new audit.")
        )
        await session.commit()


async def fail_interrupted_audits() -> None:
    """With the worker inside the API, audits still 'running' at startup were cut off by a restart."""
    async with SessionLocal() as session:
        await session.execute(
            update(Audit).where(Audit.status == "running")
            .values(status="failed", finished_at=utcnow(),
                    error="The server restarted during this audit. Start a new audit.")
        )
        await session.commit()


async def _set_progress(audit_id: int, count: int) -> None:
    async with SessionLocal() as session:
        await session.execute(update(Audit).where(Audit.id == audit_id).values(pages_crawled=count))
        await session.commit()


async def save_results(audit_id: int, result: CrawlResult) -> None:
    outcome = analyze(result)
    root_host = urlsplit(result.start_url).hostname or ""

    async with SessionLocal() as session:
        page_rows: list[Page] = []
        for p in result.pages:
            d, perf = p.data, p.performance
            row = Page(
                audit_id=audit_id, url=p.url, final_url=p.final_url, status_code=p.status_code,
                depth=p.depth, error=p.error,
                title=d.title if d else None,
                meta_description=d.meta_description if d else None,
                canonical=d.canonical if d else None,
                h1=d.h1_texts[0] if d and d.h1_texts else None,
                h1_count=len(d.h1_texts) if d else 0,
                word_count=d.word_count if d else 0,
                image_count=d.image_count if d else 0,
                images_missing_alt=d.images_missing_alt if d else 0,
                is_indexable=bool(d and not d.is_noindex and p.status_code and p.status_code < 300),
                ttfb_ms=perf.ttfb_ms if perf else None,
                load_ms=perf.load_ms if perf else None,
                lcp_ms=perf.lcp_ms if perf else None,
                tbt_ms=perf.tbt_ms if perf else None,
                cls=perf.cls if perf else None,
                page_bytes=perf.page_bytes if perf else None,
                request_count=perf.request_count if perf else None,
            )
            page_rows.append(row)
        session.add_all(page_rows)
        await session.flush()  # assigns page ids

        links: list[Link] = []
        for p, row in zip(result.pages, page_rows):
            if not p.data:
                continue
            for url in p.data.links:
                check = result.links.get(normalize_url(url))
                if check is None:
                    continue
                links.append(Link(
                    audit_id=audit_id, source_page_id=row.id, target_url=url,
                    is_internal=is_internal(url, root_host), status_code=check.status_code,
                    redirect_hops=check.redirect_hops, final_url=check.final_url, error=check.error,
                ))
        session.add_all(links)

        session.add_all([
            Issue(
                audit_id=audit_id,
                page_id=page_rows[i.page_index].id if i.page_index is not None else None,
                rule_id=i.rule_id, category=i.category, severity=i.severity,
                message=i.message, details=i.details or None,
            )
            for i in outcome.issues
        ])

        await session.execute(
            update(Audit).where(Audit.id == audit_id).values(
                status="completed", score=outcome.score, category_scores=outcome.category_scores,
                pages_crawled=len(result.pages), finished_at=utcnow(),
            )
        )
        await session.commit()


class NothingToAudit(Exception):
    """No page loaded successfully, so a score would be meaningless."""


def require_a_loaded_page(result: CrawlResult) -> None:
    if any(p.data and p.status_code and p.status_code < 400 for p in result.pages):
        return
    first = result.pages[0] if result.pages else None
    if first and first.status_code:
        reason = f"it returned HTTP {first.status_code}"
    else:
        reason = (first.error if first else None) or "it could not be loaded, or robots.txt blocks it"
    raise NothingToAudit(
        f"Could not audit {result.start_url}: {reason}. "
        "Check that the address opens in your browser, or add a page that does."[:1000]
    )


async def run_audit(audit_id: int) -> None:
    async with SessionLocal() as session:
        audit = await session.get(Audit, audit_id)
        project = await session.get(Project, audit.project_id)
        options = CrawlOptions(max_pages=audit.max_pages, max_depth=audit.max_depth, device=audit.device)
        root_url = project.root_url

    log.info("Audit %s: crawling %s", audit_id, root_url)
    try:
        result = await asyncio.wait_for(
            crawl(root_url, options, lambda n: _set_progress(audit_id, n)),
            timeout=settings.audit_timeout_seconds,
        )
        require_a_loaded_page(result)
        await save_results(audit_id, result)
        log.info("Audit %s: completed with %s pages", audit_id, len(result.pages))
        try:
            await send_alert_if_worse(audit_id)
        except Exception:  # a mail problem must not mark a finished audit as failed
            log.exception("Audit %s: could not send the alert", audit_id)
    except Exception as exc:
        if isinstance(exc, (UnsafeURLError, NothingToAudit)):
            message = str(exc)
        elif isinstance(exc, TimeoutError):
            message = f"The audit took longer than {settings.audit_timeout_seconds} seconds"
        else:
            log.exception("Audit %s failed", audit_id)
            message = f"Audit failed: {type(exc).__name__}: {exc}"[:1000]
        async with SessionLocal() as session:
            await session.execute(
                update(Audit).where(Audit.id == audit_id)
                .values(status="failed", error=message, finished_at=utcnow())
            )
            await session.commit()


async def run_forever() -> None:
    log.info("Worker started; waiting for audits")
    while True:
        try:
            await fail_stale_audits()
            await enqueue_due_audits()
            audit_id = await claim_next_audit()
            if audit_id is None:
                await asyncio.sleep(settings.worker_poll_seconds)
                continue
            await run_audit(audit_id)
        except Exception:  # for example the database restarting: log it and keep going
            log.exception("Worker error; retrying")
            await asyncio.sleep(10)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    await run_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
