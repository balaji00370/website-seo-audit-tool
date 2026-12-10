"""Emails the owner when a new audit is worse than the one before."""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.audits.compare import compare_audits, previous_audit
from app.config import settings
from app.db import SessionLocal
from app.models import Audit, Project, User

log = logging.getLogger("alerts")


BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def send_email(to: str, subject: str, body: str) -> None:
    subject = " ".join(subject.split())
    sender = settings.smtp_from or settings.smtp_user
    if settings.brevo_api_key:
        response = httpx.post(
            BREVO_URL,
            headers={"api-key": settings.brevo_api_key},
            json={"sender": {"email": sender}, "to": [{"email": to}], "subject": subject, "textContent": body},
            timeout=30,
        )
        response.raise_for_status()
        return
    if not settings.smtp_host:
        log.warning("No mail server or API key is set; alert not emailed: %s", subject)
        return
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


async def send_alert_if_worse(audit_id: int) -> bool:
    async with SessionLocal() as session:
        audit = await session.get(Audit, audit_id)
        project = await session.get(Project, audit.project_id)
        if not project.alerts_enabled or not project.owner_id:
            return False
        base = await previous_audit(session, audit)
        if base is None:
            return False
        change = await compare_audits(session, base, audit)
        owner = await session.get(User, project.owner_id)

    critical = [i for i in change.new if i.severity == "critical"]
    if -change.score_change < settings.alert_score_drop and not critical:
        return False
    lines = [f"Score: {base.score} -> {audit.score}", f"New critical issues: {len(critical)}", ""]
    lines += [f"- {i.title}: {i.page_url or 'whole site'}" for i in critical[:20]]
    lines += ["", f"{settings.app_url}/audits/{audit.id}/compare"]
    await asyncio.to_thread(send_email, owner.email, f"SEO alert for {project.name}", "\n".join(lines))
    return True
